import asyncio
from collections import Counter, defaultdict

import pytest

from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.scheduler import AgentScheduler, LocalAgentWorker, TurnAssignment
from swarm_lab.harness.study_scheduler import IndependentStudyScheduler


@pytest.mark.asyncio
async def test_resume_old_independent_checkpoint_uses_its_original_tick_semantics(tmp_path):
    run = "legacy"
    positions = {"a000": 0, "a001": 0, "a002": 0}
    seen = []
    events = []
    store = ActivationStore(tmp_path / "activations.sqlite")

    async def dispatch(item):
        seen.append((item.agent_id, item.tick))
        return "pass"

    try:
        store.enroll(run, {identity: {"tick": 0} for identity in positions})
        checkpoint = {"version": 1, "positions": positions}
        assert store.seal_checkpoint(run, "main", checkpoint)
        scheduler = IndependentStudyScheduler(
            store, run, concurrency=1, ticks=2, dispatch=dispatch,
            participation={"a000": [1], "a001": [2], "a002": []},
            should_stop=lambda: False, record=events.append,
            on_progress=lambda *_: None, snapshot=lambda current: {"positions": current},
        )
        restored = await scheduler.run(positions, resume_checkpoint=store.sealed_checkpoint(run, "main"))
        assert restored == dict.fromkeys(positions, 2)
        assert seen == [("a000", 1), ("a001", 2)]
        assert Counter(event.stage for event in events) == {"queued": 2, "started": 2, "finished": 2, "skipped": 4}
    finally:
        store.close()


@pytest.mark.asyncio
async def test_fast_agent_advances_without_waiting_for_slow_peers():
    fast_second = asyncio.Event()
    order = []

    async def turn(item):
        if item.agent_id == "slow" and item.tick == 1:
            await asyncio.wait_for(fast_second.wait(), 1)
        order.append((item.agent_id, item.tick))
        if item.agent_id == "fast" and item.tick == 2:
            fast_second.set()
        return "acted"

    scheduler = AgentScheduler([LocalAgentWorker(name, turn) for name in ("slow", "fast")], concurrency=2)
    positions = await scheduler.run_independent(ticks=3, should_stop=lambda: False)
    assert positions == {"slow": 3, "fast": 3}
    assert order.index(("fast", 2)) < order.index(("slow", 1))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["rounds", "independent"])
@pytest.mark.parametrize("population,slots", [(1, 1), (5, 1), (5, 5), (6, 4), (7, 7), (10, 3), (100, 7)])
async def test_concurrency_and_serial_agent_order_hold_at_scale(mode, population, slots):
    active = set()
    peak = 0
    seen = defaultdict(list)
    events = []

    async def turn(item):
        nonlocal peak
        assert item.agent_id not in active
        active.add(item.agent_id)
        peak = max(peak, len(active))
        await asyncio.sleep(0)
        seen[item.agent_id].append(item.tick)
        active.remove(item.agent_id)
        return "pass"

    workers = [LocalAgentWorker(f"a{index}", turn) for index in range(population)]
    scheduler = AgentScheduler(workers, concurrency=slots, on_event=events.append)
    if mode == "independent":
        await scheduler.run_independent(ticks=3, should_stop=lambda: False)
    else:
        for tick in range(1, 4):
            await scheduler.run_round([TurnAssignment(worker.agent_id, tick) for worker in workers], should_stop=lambda: False)
    assert peak == slots
    assert set(seen) == {worker.agent_id for worker in workers}
    assert all(ticks == [1, 2, 3] for ticks in seen.values())
    assert Counter(event.stage for event in events) == dict.fromkeys(("queued","started","finished"), population * 3)
    assert all(event.outcome == "pass" for event in events if event.stage == "finished")


@pytest.mark.asyncio
async def test_failure_joins_active_and_queued_siblings_before_returning():
    started = asyncio.Event()
    never = asyncio.Event()
    settled = []
    events = []

    async def turn(item):
        if item.agent_id == "bad":
            await started.wait()
            raise RuntimeError("fixture failure")
        assert item.agent_id == "waiting", "queued worker should never start"
        started.set()
        try:
            await never.wait()
        finally:
            settled.append(item.agent_id)

    workers = [LocalAgentWorker(name, turn) for name in ("bad", "waiting", "queued")]
    scheduler = AgentScheduler(workers, concurrency=2, on_event=events.append)
    with pytest.raises(RuntimeError, match="fixture failure"):
        await scheduler.run_round([TurnAssignment(worker.agent_id, 1) for worker in workers], should_stop=lambda: False)
    assert settled == ["waiting"]
    assert all(worker.status != "running" for worker in workers)
    terminal = {event.assignment.agent_id for event in events if event.stage in {"cancelled", "skipped"}}
    assert terminal == {"waiting", "queued"}


@pytest.mark.asyncio
async def test_parent_cancellation_settles_workers():
    started = asyncio.Event()
    settled = asyncio.Event()

    async def turn(_item):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            settled.set()

    worker = LocalAgentWorker("a", turn)
    scheduler = AgentScheduler([worker], concurrency=1)
    task = asyncio.create_task(scheduler.run_independent(ticks=3, should_stop=lambda: False))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert settled.is_set()
    assert worker.status == "cancelled"


@pytest.mark.asyncio
async def test_stop_is_checked_after_waiting_for_capacity():
    stop = False
    called = []

    async def turn(item):
        nonlocal stop
        called.append(item.agent_id)
        await asyncio.sleep(0)
        stop = True

    workers = [LocalAgentWorker(name, turn) for name in ("a", "b", "c")]
    scheduler = AgentScheduler(workers, concurrency=1)
    await scheduler.run_round([TurnAssignment(worker.agent_id, 1) for worker in workers], should_stop=lambda: stop)
    assert called == ["a"]


@pytest.mark.asyncio
async def test_scheduler_rejects_duplicate_or_wrong_agent_identity():
    async def turn(_item):
        return "pass"

    worker = LocalAgentWorker("a", turn)
    scheduler = AgentScheduler([worker], concurrency=1)
    with pytest.raises(ValueError):
        await worker.run(TurnAssignment("other", 1))
    with pytest.raises(ValueError):
        await scheduler.run_round([TurnAssignment("a", 1), TurnAssignment("a", 1)], should_stop=lambda: False)


@pytest.mark.asyncio
@pytest.mark.parametrize("barrier", [True, False])
async def test_final_barrier_keeps_earlier_turns_independent(tmp_path, barrier):
    store = ActivationStore(tmp_path / "activations.sqlite")
    finished = []
    ready = asyncio.Event()
    names = ("fast", "slow", "other")

    async def dispatch(item):
        if item.agent_id == "slow" and item.tick == 1:
            await ready.wait()
        if item.agent_id == "fast" and item.tick == (2 if barrier else 3):
            ready.set()
        if item.tick == 3 and barrier:
            assert all((name, 2) in finished for name in names)
        finished.append((item.agent_id, item.tick))
        return "acted"

    try:
        scheduler = IndependentStudyScheduler(
            store, "study", concurrency=2, ticks=3, dispatch=dispatch, final_barrier=barrier,
            participation={name: [1, 2, 3] for name in names},
            should_stop=lambda: False, record=lambda _: None,
            on_progress=lambda *_: None, snapshot=lambda current: {"positions": current},
        )
        positions = await asyncio.wait_for(scheduler.run(dict.fromkeys(names, 0)), 3)
        assert positions == dict.fromkeys(names, 3)
        assert len(finished) == len(set(finished)) == 9
        assert finished.index(("fast", 2)) < finished.index(("slow", 1))
    finally:
        store.close()


@pytest.mark.asyncio
async def test_barrier_restores_from_positions_and_preserves_board_wake(tmp_path):
    from swarm_lab.harness.activations import TurnCommit, Wait
    store = ActivationStore(tmp_path / "queue.sqlite")
    run = "museum"
    seen = []
    try:
        store.enroll(run, {"editor": {"tick": 1}, "artist": {"tick": 1}})
        first, = store.claim_ready(run, limit=1, lease_seconds=10)
        store.settle(first, TurnCommit({"tick": 2}, "wait_requested",
                                      wait=Wait(topic="work:9", signal_after=4, messages=False)))
        store.signal(run, "work:9", 5)
        positions = {"artist": 2, "editor": 1}
        assert store.seal_checkpoint(run, "main", {"positions": positions, "sparse_participation": True})

        async def dispatch(item):
            seen.append((item.agent_id, item.tick))
            if item.agent_id == "artist":
                assert item.context["work_wake"]["revision"] == 5
            return "acted"

        scheduler = IndependentStudyScheduler(
            store, run, concurrency=1, ticks=3, dispatch=dispatch, final_barrier=True,
            participation={name: [1, 2, 3] for name in positions},
            should_stop=lambda: False, record=lambda _: None,
            on_progress=lambda *_: None, snapshot=lambda current: {"positions": current},
        )
        await asyncio.wait_for(scheduler.run(positions, resume_checkpoint=store.sealed_checkpoint(run, "main")), 3)
        assert seen == [("editor", 2), ("artist", 3), ("editor", 3)]
    finally:
        store.close()
