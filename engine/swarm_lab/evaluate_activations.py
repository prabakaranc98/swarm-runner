"""Measure sparse durable activation with scripted, symmetric ring messages."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sqlite3
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.activations import Activation, MessageDraft, TurnCommit, Wait
from swarm_lab.harness.durable_scheduler import DurableScheduler


async def run_case(population: int, active: int, concurrency: int, pools: int = 1) -> dict:
    if not 2 <= active <= population or not 1 <= concurrency <= active:
        raise ValueError("Need at least two active agents and capacity between one and the active count")
    if not 1 <= pools <= concurrency:
        raise ValueError("Need at least one slot per worker pool")
    agent_ids = [f"a{index:06}" for index in range(population)]
    participants = agent_ids[:active]
    target = dict(zip(participants, [*participants[1:], participants[0]], strict=True))
    sender = {recipient: producer for producer, recipient in target.items()}
    inflight = peak = 0

    async def act(activation: Activation) -> TurnCommit:
        nonlocal inflight, peak
        inflight += 1
        peak = max(peak, inflight)
        try:
            await asyncio.sleep(.002)
            if not activation.checkpoint.get("published"):
                start = activation.inbox[0]
                assert start.topic == "start"
                return TurnCommit(
                    {"published": True}, "shared",
                    consumed_through=start.sequence,
                    wait=Wait(topic="ring"),
                    messages=(MessageDraft(target[activation.agent_id], "ring", activation.agent_id),),
                )
            [message] = activation.inbox
            assert message.sender == sender[activation.agent_id] == message.text
            return TurnCommit({"input": message.text}, "received", consumed_through=message.sequence, finished=True)
        finally:
            inflight -= 1

    with tempfile.TemporaryDirectory(prefix="swarm-activation-evaluation-") as root:
        path = Path(root) / "activation.sqlite"
        with ExitStack() as cleanup:
            stores = []
            for _ in range(pools):
                store = ActivationStore(path)
                cleanup.callback(store.close)
                stores.append(store)
            store = stores[0]
            started = time.perf_counter()
            store.enroll("ring", {identity: {} for identity in agent_ids}, ready=False)
            started_turns = time.perf_counter()
            for identity in participants:
                # Every agent starts with the same policy. The host chooses the
                # active subset to keep the workload fixed across populations.
                store.post("ring", identity, MessageDraft(identity, "start", "Begin"))
            if pools == 1:
                scheduler = DurableScheduler(store, act, concurrency=concurrency)
                results = await scheduler.drain("ring", max_activations=2 * active)
                runs = [results]
            else:
                finished = 0
                stop = asyncio.Event()

                def settled(_activation: Activation, commit: TurnCommit) -> None:
                    nonlocal finished
                    if commit.finished:
                        finished += 1
                        if finished == active:
                            stop.set()

                base, spare = divmod(concurrency, pools)
                schedulers = [
                    DurableScheduler(
                        queue, act, concurrency=base + (index < spare), external_work_interval=.01,
                        on_settled=settled, fail_fast=True,
                    )
                    for index, queue in enumerate(stores)
                ]
                async with asyncio.TaskGroup() as group:
                    workers = [
                        group.create_task(scheduler.serve("ring", max_activations=2 * active, stop_event=stop))
                        for scheduler in schedulers
                    ]
                runs = [worker.result() for worker in workers]
                results = Counter()
                for outcomes in runs:
                    results.update(outcomes)
            elapsed = time.perf_counter()
            status = store.status("ring")
            assert results.get("finished") == active
            assert status.get("finished") == active and status.get("waiting", 0) == population - active
            assert peak <= concurrency and inflight == 0
            assert sum(results.values()) == 2 * active
        return {
            "population": population, "active_agents": active, "concurrency": concurrency,
            "pools": pools, "activations_per_pool": [sum(outcomes.values()) for outcomes in runs],
            "peak_in_flight": peak, "activations": sum(results.values()), "status": status,
            "enroll_ms": round((started_turns - started) * 1000, 3),
            "dispatch_ms": round((elapsed - started_turns) * 1000, 3),
            "database_bytes": path.stat().st_size,
        }


async def evaluate(args) -> dict:
    return {
        "workload": "scripted addressed ring with 2 ms simulated turn latency",
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "platform": platform.platform(),
        "cases": [await run_case(agents, args.active, args.concurrency, args.pools) for agents in args.agents],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", type=int, nargs="+", default=[100, 1_000, 10_000])
    parser.add_argument("--active", type=int, default=8)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--pools", type=int, default=1, help="Worker pools sharing the total concurrency and a local database")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(asyncio.run(evaluate(args)), indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
