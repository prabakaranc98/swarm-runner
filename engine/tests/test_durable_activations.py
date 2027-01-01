import asyncio
import json
import select
import subprocess
import sys
from pathlib import Path

import pytest

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.harness.activation_store import (
    ActivationStore,
    MessageDraft,
    OwnershipLost,
    TurnCommit,
    Wait,
)
from swarm_lab.harness.agent_turn import (
    AdmittedReply,
    ContextSnapshot,
    MemoryPort,
    TurnCursor,
    TurnPersistence,
    TurnPorts,
    TurnProfile,
    TurnRequest,
)
from swarm_lab.harness.durable_scheduler import DurableScheduler
from swarm_lab.harness.durable_turn import run_durable_turn
from swarm_lab.harness.swarm_harness import SwarmHarness
from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage, CompletionResult


class Clock:
    now = 10.0

    def __call__(self):
        return self.now


def test_active_turn_cursor_is_invalidated_when_a_reserved_peer_begins(tmp_path):
    store = ActivationStore(tmp_path / "local.sqlite")
    try:
        store.enroll("run", {"a": {}, "b": {}})
        a, b = store.claim_ready("run", limit=2, lease_seconds=20, defer_start=True)
        store.begin(a)
        assert store.seal_active_turn(a, "turn", lambda: {"next_action": 1})
        assert store.active_checkpoint("run", "turn")["owner"]["agent_id"] == "a"
        store.begin(b)
        assert store.active_checkpoint("run", "turn") is None
        assert not store.seal_active_turn(a, "turn", lambda: {"next_action": 1})
        assert not store.seal_active_turn(b, "turn", lambda: {"next_action": 0})
    finally:
        store.close()


@pytest.mark.asyncio
async def test_resumed_durable_turn_commits_an_already_staged_message_once(tmp_path):
    path = tmp_path / "local.sqlite"
    store = ActivationStore(path)
    calls = 0

    async def context():
        return ContextSnapshot([], "workspace")

    async def complete(_call):
        nonlocal calls
        calls += 1
        return AdmittedReply(CompletionResult(
            text='{"action":"say","to":"b","text":"The source is ready"}', provider="mock", model="fixture",
            input_tokens=12, output_tokens=8, latency_ms=1,
        ), "fixture.1", 0)

    async def unexpected(_call):
        pytest.fail("This fixture only stages speech")

    async def observe(_kind, _payload):
        pass

    class Interrupted(RuntimeError):
        pass

    request = TurnRequest("a", 1, "Notify b", 100, TurnProfile(lambda _context: [ChatMessage(role="user", content="Notify b")]))
    memory = MemoryPort(lambda: [], lambda: None, lambda _text: None, lambda _text: None)
    try:
        store.enroll("run", {"a": {}, "b": {}})
        [first] = store.claim_ready("run", limit=1, lease_seconds=20)

        def save(cursor):
            assert store.seal_active_turn(first, "turn", lambda: {"cursor": cursor.model_dump(mode="json")})
            if cursor.next_action == 1:
                raise Interrupted

        ports = TurnPorts(context, memory, complete, unexpected, unexpected, observe, lambda: None,
                          TurnPersistence(save, lambda: store.invalidate_active_turn(first, "turn")))
        with pytest.raises(Interrupted):
            await run_durable_turn(first, request, ports, peers={"b"}, decide=lambda result: TurnCommit({}, result.status))
        raw = store.active_checkpoint("run", "turn")["cursor"]
    finally:
        store.close()

    store = ActivationStore(path)
    try:
        store.requeue_active_turn("run", "turn")
        [reserved] = store.claim_ready("run", limit=1, lease_seconds=20, defer_start=True)
        assert store.active_checkpoint("run", "turn")["cursor"] == raw
        store.requeue_active_turn("run", "turn")
        [recovered] = store.claim_ready("run", limit=1, lease_seconds=20)
        assert recovered.fence > reserved.fence
        ports = TurnPorts(context, memory, complete, unexpected, unexpected, observe, lambda: None,
                          TurnPersistence(lambda _cursor: None, lambda: None, TurnCursor.model_validate(raw)))
        commit = await run_durable_turn(
            recovered, request, ports, peers={"b"}, decide=lambda result: TurnCommit({}, result.status, finished=True),
        )
        assert calls == 1
        assert store.settle(recovered, commit) == "finished"
        [recipient] = store.claim_ready("run", limit=1, lease_seconds=20)
        assert [(msg.sender, msg.text) for msg in recipient.inbox] == [("a", "The source is ready")]
    finally:
        store.close()


def test_message_racing_wait_registration_is_delivered_once(tmp_path):
    clock = Clock()
    store = ActivationStore(tmp_path / "local.sqlite", clock=clock)
    try:
        store.enroll("run", {"writer": {}, "reader": {"attempts": 0}})
        reader, writer = store.claim_ready("run", limit=2, lease_seconds=5)
        message = MessageDraft("reader", "findings", "Version 2")
        store.settle(writer, TurnCommit({}, "published", messages=(message,), finished=True))
        assert store.settle(reader, TurnCommit({"attempts": 1}, "waited", wait=Wait(topic="findings"))) == "ready"

        [woken] = store.claim_ready("run", limit=1, lease_seconds=5)
        assert woken.checkpoint == {"attempts": 1}
        assert [item.text for item in woken.inbox] == ["Version 2"]
        assert woken.inbox[0].sender == "writer"
        assert store.settle(woken, TurnCommit({}, "read", consumed_through=woken.inbox[0].sequence,
                                             wait=Wait())) == "waiting"
        assert store.claim_ready("run", limit=2, lease_seconds=5) == []
    finally:
        store.close()


@pytest.mark.parametrize("signal_first", [True, False])
def test_work_signal_wakes_only_matching_waiters_across_connections(tmp_path, signal_first):
    clock = Clock()
    path = tmp_path / "local.sqlite"
    store = ActivationStore(path, clock=clock)
    publisher = ActivationStore(path, clock=clock)
    try:
        store.enroll("run", {"a": {}, "b": {}})
        store.enroll("other", {"a": {}})
        a, b = store.claim_ready("run", limit=2, lease_seconds=10)
        [other] = store.claim_ready("other", limit=1, lease_seconds=10)
        for activation, topic in ((b, "work:2"), (other, "work:1")):
            store.settle(activation, TurnCommit({}, "wait", wait=Wait(topic=topic, signal_after=1, messages=False)))
        assert publisher.signal("run", "work:1", 1) == 0
        if signal_first:
            assert publisher.signal("run", "work:1", 3) == 0
        wait = Wait(topic="work:1", signal_after=1, deadline=20, messages=False)
        assert store.settle(a, TurnCommit({"tick": 1}, "wait", wait=wait)) == ("ready" if signal_first else "waiting")
        if not signal_first:
            assert publisher.signal("run", "work:1", 3) == 1
        assert publisher.signal("run", "work:1", 3) == 0
        assert publisher.signal("run", "work:1", 2) == 0
        [woken] = store.claim_ready("run", limit=2, lease_seconds=10, defer_start=True)
        assert woken.agent_id == "a" and woken.checkpoint == {"tick": 1}
        assert woken.signal_wake is not None and woken.signal_wake.revision == 3
        store.requeue_unstarted("run")
        [reclaimed] = store.claim_ready("run", limit=2, lease_seconds=10)
        assert reclaimed.signal_wake == woken.signal_wake
        store.settle(reclaimed, TurnCommit({}, "finish", finished=True))
        assert store.status("run") == {"finished": 1, "waiting": 1}
        assert store.status("other") == {"waiting": 1}
    finally:
        publisher.close()
        store.close()


def test_deadline_wake_preserves_checkpoint_across_interrupted_reservation(tmp_path):
    clock = Clock()
    store = ActivationStore(tmp_path / "local.sqlite", clock=clock)
    try:
        store.enroll("run", {"a": {"tick": 0}})
        [agent] = store.claim_ready("run", limit=1, lease_seconds=10)
        wait = Wait(topic="work:1", signal_after=1, deadline=20, messages=False)
        store.settle(agent, TurnCommit({"tick": 1}, "wait", wait=wait))
        assert store.seal_checkpoint("run", "main", {"tick": 1})
        clock.now = 20
        assert store.signal("run", "work:1", 2) == 0
        [reserved] = store.claim_ready("run", limit=1, lease_seconds=10, defer_start=True)
        assert reserved.signal_wake is not None and reserved.signal_wake.revision is None
        assert store.sealed_checkpoint("run", "main", allow_unstarted=True) == {"tick": 1}
        store.requeue_unstarted("run")
        [recovered] = store.claim_ready("run", limit=1, lease_seconds=10)
        assert recovered.signal_wake == reserved.signal_wake
        store.settle(recovered, TurnCommit({"tick": 2}, "timer"))
        assert store.sealed_checkpoint("run", "main", allow_unstarted=True) is None
    finally:
        store.close()


def test_timer_topic_deduplication_and_run_isolation(tmp_path):
    clock = Clock()
    store = ActivationStore(tmp_path / "local.sqlite", clock=clock)
    try:
        store.enroll("run", {"a": {}, "b": {}}, ready=False)
        store.enroll("other", {"a": {}}, ready=False)
        start = MessageDraft("a", "start", "Start analysis")
        first = store.post("run", "start", start)
        assert store.post("run", "start", start) == first
        with pytest.raises(ValueError, match="different content"):
            store.post("run", "start", MessageDraft("a", "start", "Changed"))
        [agent] = store.claim_ready("run", limit=2, lease_seconds=5)
        assert store.claim_ready("other", limit=1, lease_seconds=5) == []
        store.settle(agent, TurnCommit({}, "waited", consumed_through=first, wait=Wait(topic="result", deadline=20)))
        assert store.next_wakeup("run") == 20

        store.post("run", "unrelated", MessageDraft("a", "notice", "Unrelated data"))
        assert store.claim_ready("run", limit=2, lease_seconds=5) == []
        clock.now = 20
        [elapsed] = store.claim_ready("run", limit=2, lease_seconds=5)
        assert elapsed.agent_id == "a"
        assert [item.text for item in elapsed.inbox] == ["Unrelated data"]
        assert store.history("run")[-2]["detail"] == "timer"
        store.settle(elapsed, TurnCommit({}, "timer only", wait=Wait(deadline=25, messages=False)))
        store.post("run", "result", MessageDraft("a", "result", "42"))
        assert store.claim_ready("run", limit=2, lease_seconds=5) == []
        clock.now = 25
        [elapsed] = store.claim_ready("run", limit=2, lease_seconds=5, inbox_limit=1)
        assert elapsed.more_messages and len(elapsed.inbox) == 1
        with pytest.raises(ValueError, match="outside the claimed inbox"):
            store.settle(elapsed, TurnCommit({}, "bad cursor", consumed_through=999))
        store.settle(elapsed, TurnCommit({}, "first item", consumed_through=elapsed.inbox[-1].sequence, wait=Wait()))
        [remaining] = store.claim_ready("run", limit=2, lease_seconds=5)
        assert [item.text for item in remaining.inbox] == ["42"]
        assert store.status("other") == {"waiting": 1}
    finally:
        store.close()


def test_failed_transaction_rolls_back_checkpoint_and_earlier_message(tmp_path):
    store = ActivationStore(tmp_path / "local.sqlite")
    observer = ActivationStore(tmp_path / "local.sqlite")
    try:
        store.enroll("run", {"a": {}, "b": {}}, ready=False)
        store.post("run", "start", MessageDraft("a", "start", "Input"))
        [agent] = store.claim_ready("run", limit=1, lease_seconds=20)
        with pytest.raises(ValueError, match="Unknown recipient"):
            store.settle(agent, TurnCommit({"seen": True}, "publish", finished=True, messages=(
                MessageDraft("b", "result", "Uncommitted"),
                MessageDraft("absent", "result", "Rejected"),
            )))
        assert observer.status("run") == {"running": 1, "waiting": 1}
        assert observer.claim_ready("run", limit=2, lease_seconds=20) == []
        store.settle(agent, TurnCommit({}, "publish", finished=True, messages=(MessageDraft("b", "result", "Committed"),)))
        [reader] = observer.claim_ready("run", limit=1, lease_seconds=20)
        assert [item.text for item in reader.inbox] == ["Committed"]
        with pytest.raises(OwnershipLost):
            store.settle(agent, TurnCommit({}, "duplicate", finished=True))
    finally:
        observer.close()
        store.close()


def test_reconciliation_never_restores_the_old_owners_commit_authority(tmp_path):
    clock = Clock()
    path = tmp_path / "local.sqlite"
    before = ActivationStore(path, clock=clock)
    after = ActivationStore(path, clock=clock)
    try:
        before.enroll("run", {"agent": {"cursor": "initial"}})
        [old] = before.claim_ready("run", limit=1, lease_seconds=5)
        clock.now = 14
        before.renew(old, 5)
        clock.now = 15
        assert after.claim_ready("run", limit=1, lease_seconds=5) == []
        assert after.status("run") == {"running": 1}
        clock.now = 19
        assert after.claim_ready("run", limit=1, lease_seconds=5) == []
        assert after.status("run") == {"interrupted": 1}
        after.reconcile("run", "agent", old.fence, checkpoint={"cursor": "verified"}, finished=False,
                        evidence="Prior execution exited before its effect")
        [current] = after.claim_ready("run", limit=1, lease_seconds=5)
        assert current.fence > old.fence and current.checkpoint == {"cursor": "verified"}
        with pytest.raises(OwnershipLost):
            before.renew(old, 5)
        with pytest.raises(OwnershipLost):
            before.settle(old, TurnCommit({}, "stale", finished=True))
        assert after.settle(current, TurnCommit({}, "verified finish", finished=True)) == "finished"
    finally:
        after.close()
        before.close()


@pytest.mark.asyncio
async def test_scheduler_refills_capacity_without_waking_dormant_agents(tmp_path):
    store = ActivationStore(tmp_path / "local.sqlite")
    slow_started = asyncio.Event()
    fast_advanced = asyncio.Event()
    seen = []

    async def handle(activation):
        seen.append(activation.agent_id)
        if activation.agent_id == "slow":
            slow_started.set()
            await asyncio.wait_for(fast_advanced.wait(), 3)
        elif activation.fence == 1:
            await asyncio.wait_for(slow_started.wait(), 3)
            return TurnCommit({"worked": True}, "ready again")
        else:
            assert activation.checkpoint == {"worked": True}
            fast_advanced.set()
        return TurnCommit({}, "finished", finished=True)

    try:
        store.enroll("run", {f"dormant-{index}": {} for index in range(10_000)}, ready=False)
        store.enroll("run", {"slow": {}, "fast": {}})
        scheduler = DurableScheduler(store, handle, concurrency=2)
        assert await scheduler.drain("run", max_activations=4) == {"ready": 1, "finished": 2}
        assert sorted(seen) == ["fast", "fast", "slow"]
        assert store.status("run") == {"finished": 2, "waiting": 10_000}
    finally:
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("delivery", ["recheck", "host_notification"])
async def test_two_worker_pools_pick_up_a_peers_committed_work(tmp_path, delivery):
    path = tmp_path / "local.sqlite"
    receiver_store = ActivationStore(path)
    sender_store = ActivationStore(path)
    receiver_started = asyncio.Event()
    sender_started = asyncio.Event()
    receiver_parked = asyncio.Event()
    received = []

    class ObservableQueue:
        def __getattr__(self, name):
            return getattr(receiver_store, name)

        def wakeup_delay(self, run_id):
            receiver_parked.set()
            return receiver_store.wakeup_delay(run_id)

    async def receive(activation):
        assert activation.agent_id == "a_receiver"
        if not activation.checkpoint:
            receiver_started.set()
            await sender_started.wait()
            return TurnCommit({"waiting_for": "result"}, "request", wait=Wait(topic="result"))
        assert activation.checkpoint == {"waiting_for": "result"}
        [message] = activation.inbox
        received.append((activation.fence, message.sender, message.text))
        return TurnCommit({"value": message.text}, "read", consumed_through=message.sequence, finished=True)

    async def send(activation):
        assert activation.agent_id == "b_sender"
        sender_started.set()
        await receiver_parked.wait()
        return TurnCommit({}, "publish", finished=True, messages=(MessageDraft("a_receiver", "result", "42"),))

    receiver = DurableScheduler(
        ObservableQueue(), receive, concurrency=1, external_work_interval=.01 if delivery == "recheck" else None,
    )

    def notify(_activation, _commit):
        if delivery == "host_notification":
            receiver.notify("other-run")
            receiver.notify("run")
            receiver.notify("run")

    sender = DurableScheduler(sender_store, send, concurrency=1, on_settled=notify)
    receiver_store.enroll("run", {"a_receiver": {}, "b_sender": {}})
    running = asyncio.create_task(receiver.serve("run", max_activations=2))
    try:
        async with asyncio.timeout(3):
            await receiver_started.wait()
            assert await sender.drain("run", max_activations=1) == {"finished": 1}
            assert await running == {"waiting": 1, "finished": 1}
        assert received == [(2, "b_sender", "42")]
        assert sender_store.status("run") == {"finished": 2}
        assert receiver_store.agent_status("run", "a_receiver")["cursor"] > 0
    finally:
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)
        sender_store.close()
        receiver_store.close()


@pytest.mark.asyncio
async def test_sleeping_pool_rechecks_input_committed_in_a_separate_process(tmp_path):
    path = tmp_path / "local.sqlite"
    store = ActivationStore(path)
    parked = asyncio.Event()

    class ObservableQueue:
        def __getattr__(self, name):
            return getattr(store, name)

        def wakeup_delay(self, run_id):
            parked.set()
            return store.wakeup_delay(run_id)

    async def act(activation):
        [message] = activation.inbox
        assert message.text == "committed in the child"
        return TurnCommit({"updated": True}, "read", consumed_through=message.sequence, finished=True)

    caller = """
import sys
from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.activations import MessageDraft

store = ActivationStore(sys.argv[1])
message = MessageDraft("reader", "result", "committed in the child")
assert store.post("run", "event-1", message) == store.post("run", "event-1", message)
store.close()
"""
    store.enroll("run", {"reader": {}}, ready=False)
    scheduler = DurableScheduler(ObservableQueue(), act, concurrency=1, external_work_interval=.015)
    service = asyncio.create_task(scheduler.serve("run", max_activations=1))
    process = None
    try:
        async with asyncio.timeout(5):
            await parked.wait()
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", caller, str(path), cwd=Path(__file__).resolve().parents[1],
            )
            assert await process.wait() == 0
            assert await service == {"finished": 1}
        assert store.agent_status("run", "reader")["checkpoint"] == {"updated": True}
        assert len([row for row in store.history("run") if row["state"] == "running"]) == 1
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)
        store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("wake_kind", ["timer", "signal"])
async def test_serving_accepts_host_input_and_wakes_while_peer_is_active(tmp_path, wake_kind):
    clock = Clock()
    store = ActivationStore(tmp_path / "local.sqlite", clock=clock)
    long_started = asyncio.Event()
    reply_finished = asyncio.Event()
    timer_armed = asyncio.Event()

    async def handle(activation):
        if activation.agent_id == "long":
            long_started.set()
            await reply_finished.wait()
        elif activation.fence == 1:
            assert [message.text for message in activation.inbox] == ["Work now"]
            timer_armed.set()
            wait = Wait(deadline=10.01, messages=False) if wake_kind == "timer" else Wait(topic="work:1", signal_after=1, messages=False)
            return TurnCommit({}, "wait pending", consumed_through=activation.inbox[0].sequence, wait=wait)
        else:
            if wake_kind == "signal":
                assert activation.signal_wake is not None and activation.signal_wake.revision == 2
            reply_finished.set()
        return TurnCommit({}, "finished", finished=True)

    store.enroll("run", {"listener": {}}, ready=False)
    store.enroll("run", {"long": {}})
    scheduler = DurableScheduler(store, handle, concurrency=2)
    serving = asyncio.create_task(scheduler.serve("run", max_activations=3))

    async def wait_for_commit():
        while store.status("run").get("waiting", 0) == 0:
            await asyncio.sleep(0)

    try:
        await asyncio.wait_for(long_started.wait(), 2)
        scheduler.post("run", "input", MessageDraft("listener", "start", "Work now"))
        await asyncio.wait_for(timer_armed.wait(), 2)
        await asyncio.wait_for(wait_for_commit(), 2)
        if wake_kind == "timer":
            clock.now = 10.01
        else:
            assert scheduler.signal("run", "work:1", 2) == 1
        assert await asyncio.wait_for(serving, 2) == {"waiting": 1, "finished": 2}
        assert any(row["state"] == "woken" and row["detail"] == wake_kind for row in store.history("run"))
    finally:
        if not serving.done():
            serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)
        store.close()


CHILD = r"""
import sys
import time
from pathlib import Path
from swarm_lab.harness.activation_store import ActivationStore, MessageDraft, TurnCommit

store = ActivationStore(sys.argv[1], clock=lambda: 10.0)
store.enroll("run", {"reader": {}}, ready=False)
store.enroll("run", {"author": {"count": 0}, "external": {"receipt": None}})
author, external = store.claim_ready("run", limit=2, lease_seconds=4)
store.settle(author, TurnCommit(
    {"count": 1}, "published", finished=True,
    messages=(MessageDraft("reader", "result", "Research finding: cost fell"),),
))
Path(sys.argv[2]).write_text("one external effect")
print("ready to kill", flush=True)
time.sleep(45)
"""


@pytest.mark.asyncio
async def test_process_loss_keeps_committed_work_and_holds_an_uncertain_effect(tmp_path):
    database = tmp_path / "local.sqlite"
    marker = tmp_path / "external-result.txt"
    child = subprocess.Popen(
        [sys.executable, "-c", CHILD, str(database), str(marker)],
        cwd=Path(__file__).resolve().parents[1], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True,
    )
    try:
        ready, *_ = select.select([child.stdout], [], [], 10)
        assert ready and child.stdout.readline().strip() == "ready to kill"
        child.kill()
        assert child.wait(timeout=5) < 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        child.stdout.close()
        child.stderr.close()

    clock = Clock()
    clock.now = 20
    store = ActivationStore(database, clock=clock)
    identities = ["author", "reader", "external"]
    config = RunConfig(experiment="capstone_roundup", n_agents=3)
    swarm = SwarmHarness(
        SwarmSpace(tmp_path / "workspace", identities),
        [AgentState(id=identity, role="teammate", private_goal="shared goal", incentive="shared", stance="ready")
         for identity in identities],
        config, CapstonePlugin(),
    )
    seen = []
    try:
        [reader] = store.claim_ready("run", limit=8, lease_seconds=10)
        assert reader.agent_id == "reader" and reader.inbox[0].sender == "author"
        assert store.status("run") == {"finished": 1, "interrupted": 1, "running": 1}
        assert store.agent_status("run", "author")["checkpoint"] == {"count": 1}
        assert store.agent_status("run", "external")["checkpoint"] == {"receipt": None}
        assert marker.read_text() == "one external effect"
        assert store.claim_ready("run", limit=8, lease_seconds=10) == []
        store.reconcile("run", "external", 1, checkpoint={"receipt": "confirmed"}, finished=True,
                        evidence="The observed file is the result of the previous operation")

        agent = swarm.harness("reader")

        async def complete(call):
            assert "research-briefing (1)" in call.messages[0].content
            if call.turn_id.endswith(".1"):
                assert "Research finding: cost fell" in call.messages[-1].content
                assert "[ref:mail:" in call.messages[-1].content
                action = {"action": "tool", "tool": "skill_read", "args": {"name": "research-briefing"}}
            else:
                assert "Distinguish reported findings from forecasts" in call.messages[-1].content
                action = {"action": "say", "to": "author", "text": "Finding received"}
            return AdmittedReply(CompletionResult(
                text=json.dumps(action),
                provider="mock", model="fixture", input_tokens=10, output_tokens=6, latency_ms=0,
            ), None, 0)

        async def context():
            return ContextSnapshot([], "Shared research board")

        async def unexpected(_call):
            pytest.fail("The fixture uses the standard action loop and addressed speech")

        async def tool(call):
            return await agent.run_tool(
                round_index=1, tool=call.action["tool"], args=call.action["args"], live_search=False,
            )

        async def observe(kind, payload):
            seen.append((kind, payload))

        request = TurnRequest("reader", 1, "Use the research", 100, TurnProfile(lambda inputs: [
            ChatMessage(role="user", content="\n".join([*inputs.heard, inputs.last_tool_result or ""])),
        ]))
        ports = TurnPorts(
            context, MemoryPort(lambda: [], lambda: None, lambda _text: None, lambda _text: None),
            complete, tool, unexpected, observe, lambda: None,
        )
        commit = await agent.run_activation(reader, request, ports, peers={"author"}, decide=lambda result: TurnCommit(
            {"read": reader.inbox[0].text}, result.status, consumed_through=reader.inbox[0].sequence, finished=True,
        ))
        assert commit.messages == (MessageDraft("author", "agent", "Finding received"),)
        assert store.settle(reader, commit) == "finished"
        assert store.status("run") == {"finished": 3}
        assert store.agent_status("run", "reader")["cursor"] == reader.inbox[0].sequence
        assert any(row["detail"] == "lease_expired" for row in store.history("run"))
        assert [kind for kind, _ in seen] == ["prompt", "reply", "action"] * 2
    finally:
        swarm.close()
        store.close()


@pytest.mark.parametrize("jump", [386, -386, 8400])
def test_local_clock_ignores_wall_jumps_but_fences_expired_work(tmp_path, jump):
    from swarm_lab.harness.activations import local_study_clock
    from swarm_lab.harness.work_board import WorkBoard, wait_from_outcome
    from swarm_lab.harness.workspace import Workspace

    wall, elapsed = Clock(), Clock()
    wall.now = 1_800_000_000
    clock = local_study_clock(wall=wall, elapsed=elapsed)
    store = ActivationStore(tmp_path / "local.sqlite", clock=clock)
    board = WorkBoard(tmp_path / "work.sqlite", ["writer"], clock=clock)
    try:
        board.update("writer", Workspace(tmp_path / "shared"), {
            "operation": "post", "title": "Rehearsal", "_operation_id": "create"})
        store.enroll("r", {"writer": {}})
        owner, = store.claim_ready("r", limit=1, lease_seconds=30)
        wall.now += jump
        elapsed.now += 1
        store.renew(owner, 30)
        wait = wait_from_outcome({"yield_turn": True, "result": board.prepare_wait(
            {"id": 1, "revision": 1, "timeout_seconds": 5})})
        store.settle(owner, TurnCommit({"tick": 1}, "wait", wait=wait))
        assert store.wakeup_delay("r") == pytest.approx(5)
        elapsed.now += 5
        next_owner, = store.claim_ready("r", limit=1, lease_seconds=30)
        assert next_owner.fence > owner.fence
        with pytest.raises(OwnershipLost):
            store.renew(owner, 30)
        elapsed.now += 31
        with pytest.raises(OwnershipLost):
            store.settle(next_owner, TurnCommit({"tick": 2}, "late"))
    finally:
        board.close()
        store.close()
