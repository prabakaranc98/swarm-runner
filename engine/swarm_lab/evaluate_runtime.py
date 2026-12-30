"""Reproducible synthetic scheduler/transport benchmark. No model or tools.

Run from engine: python -m swarm_lab.evaluate_runtime --output runtime.json
This does not benchmark SQLite, filesystem tools, UI, or model quality.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import platform
import time
import tracemalloc
from collections import Counter
from pathlib import Path
from statistics import median

from swarm_lab.harness.collaboration import LocalMessageBoard
from swarm_lab.harness.scheduler import AgentScheduler, LocalAgentWorker, ScheduleEvent, TurnAssignment
from swarm_lab.harness.types import SwarmMessage


async def run_case(n_agents: int, concurrency: int, ticks: int, scheduling: str) -> dict:
    tracemalloc.start()
    ids = [f"a{index:03}" for index in range(n_agents)]
    recipients = {identity: [ids[(index + 1) % n_agents]] for index, identity in enumerate(ids)}
    stages: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    active: set[str] = set()
    waits = []
    durations = []
    peak = 0
    messages = 0

    def record(_message: SwarmMessage) -> None:
        nonlocal messages
        messages += 1

    board = LocalMessageBoard(ids, run_id="synthetic", history_limit=8, record=record)

    def observe(event: ScheduleEvent) -> None:
        nonlocal peak
        stages[event.stage] += 1
        if event.stage == "started":
            assert event.assignment.agent_id not in active
            active.add(event.assignment.agent_id)
            waits.append(event.queue_ms)
            peak = max(peak, len(active))
        elif event.stage == "finished":
            active.remove(event.assignment.agent_id)
            outcomes[event.outcome] += 1
            durations.append(event.duration_ms)

    async def turn(item: TurnAssignment) -> str:
        await board.publish(SwarmMessage(
            id=f"{item.agent_id}.{item.tick}", run_id="synthetic", round=item.tick,
            sender=item.agent_id, recipients=recipients[item.agent_id], text=f"step {item.tick}",
        ))
        await board.inbox(item.agent_id)
        await asyncio.sleep(0)
        return "synthetic_action"

    workers = [LocalAgentWorker(identity, turn) for identity in ids]
    scheduler = AgentScheduler(workers, concurrency=concurrency, on_event=observe)
    started = time.perf_counter()
    try:
        if scheduling == "independent":
            await scheduler.run_independent(ticks=ticks, should_stop=lambda: False)
        else:
            for tick in range(1, ticks + 1):
                await scheduler.run_round([TurnAssignment(identity, tick) for identity in ids], should_stop=lambda: False)
        elapsed = time.perf_counter() - started
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    mailbox_sizes = [len(await board.inbox(identity)) for identity in ids]
    expected = n_agents * ticks
    assert stages == {"queued": expected, "started": expected, "finished": expected}
    assert messages == expected and peak <= concurrency and not active
    assert all(worker.completed == ticks and worker.status == "idle" for worker in workers)
    assert max(mailbox_sizes) <= 8
    return {
        "agents": n_agents, "concurrency": concurrency, "ticks": ticks, "scheduling": scheduling,
        "elapsed_seconds": round(elapsed, 6), "turns_per_second": round(expected / elapsed, 2),
        "traced_peak_bytes": peak_bytes, "peak_active_turns": peak,
        "messages": messages, "stages": dict(stages), "outcomes": dict(outcomes),
        "max_retained_inbox": max(mailbox_sizes),
        "median_queue_ms": median(waits), "median_turn_ms": median(durations),
    }


async def evaluate(populations: list[int], concurrency: int, ticks: int, repeats: int) -> dict:
    samples = []
    for population in populations:
        for repeat in range(repeats):
            # Alternate condition order to reduce a consistent warm-up bias.
            modes = ("rounds", "independent") if repeat % 2 == 0 else ("independent", "rounds")
            for scheduling in modes:
                samples.append({"repeat": repeat, **await run_case(population, concurrency, ticks, scheduling)})
    return {
        "evidence_class": "synthetic_runtime_benchmark",
        "python": platform.python_version(), "platform": platform.platform(),
        "source_sha256": {
            name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
            for name in ("harness/scheduler.py", "harness/collaboration.py", "evaluate_runtime.py")
        },
        "scope": "In-process scheduler and bounded ring-message delivery. No provider, tools, SQLite, filesystem or browser.",
        "limitations": "Timing includes tracemalloc overhead. Turn counts are not evidence of cooperation, emergence or live-agent quality.",
        "samples": samples,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", type=int, nargs="+", default=[10, 20, 100])
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--ticks", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if any(not 3 <= value <= 100 for value in args.agents) or min(args.concurrency, args.ticks, args.repeats) < 1:
        parser.error("populations must be 3–100 and concurrency, ticks and repeats must be positive")
    result = asyncio.run(evaluate(args.agents, args.concurrency, args.ticks, args.repeats))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: {len(result['samples'])} synthetic cases; report: {args.output}")


if __name__ == "__main__":
    main()
