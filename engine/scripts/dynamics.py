"""Fixed-horizon, matched-seed social experiments with no network or persistent run store."""

import asyncio
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from swarm_lab.config import Settings
from swarm_lab.harness.manager import RunManager
from swarm_lab.providers.registry import ProviderRegistry

PAIRS = {
    "public_goods": ("incentive", ("shared", "individual")),
    "competing_incentives": ("topology", ("ring", "broadcast_board")),
    "majority": ("committed_fraction", (0, 0.25)),
}
SEEDS = range(1, 11)
ROUNDS = 6


async def condition(manager, study, n, seed, change):
    config = dict(experiment=study, n_agents=n, provider="mock", seed=seed, rounds=ROUNDS,
                  purpose="experiment", stop_on_consensus=False, concurrency=8, budget_tokens=2000000,
                  history_limit=8, memory_limit=12, max_message_chars=280, **change)
    run = await manager.start(config)
    await manager._tasks[run.id]
    record = manager.get(run.id)
    metrics = record.metrics
    if record.status != "completed" or not metrics or metrics.rounds_completed != ROUNDS:
        raise RuntimeError((config, record.stop_reason, record.error))
    messages = manager.store.list_messages(run.id)
    path = []
    for item in manager.store.snapshots(run.id):
        if item["round"] == 0:
            continue
        counts = Counter(a["stance"] for a in item["agents"])
        path.append(round(1 - max(counts.values()) / n, 4))
    if len(path) != ROUNDS or path[-1] != metrics.polarization:
        raise RuntimeError("Incomplete stance history")
    return dict(seed=seed, goal=metrics.task_success, mean_payoff=metrics.mean_payoff,
                messages=len(messages), deliveries=sum(len(m.recipients) for m in messages),
                outside_largest=path, consensus=metrics.consensus_time,
                withholding=metrics.free_riding if study == "public_goods" else None)


def summarize(rows):
    def avg(values):
        return round(mean(values), 4)

    return dict(goals=sum(row["goal"] for row in rows),
                payoff=avg(row["mean_payoff"] for row in rows),
                messages=avg(row["messages"] for row in rows),
                deliveries=avg(row["deliveries"] for row in rows),
                trajectory=[avg(step) for step in zip(*(row["outside_largest"] for row in rows), strict=True)],
                trials=rows)


async def main():
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key="", mistral_api_key=""))
    groups = []
    with tempfile.TemporaryDirectory(prefix="swarm-dynamics-") as tmp:
        manager = RunManager(Path(tmp) / "runs.sqlite", registry)
        try:
            for n in (8, 20, 100):
                for study, (factor, variants) in PAIRS.items():
                    for value in variants:
                        trials = [await condition(manager, study, n, s, {factor: value}) for s in SEEDS]
                        groups.append(dict(study=study, agents=n, factor=factor, value=value, **summarize(trials)))
                        print(n, study, value, groups[-1]["goals"], file=sys.stderr, flush=True)
        finally:
            manager.close()
    print(json.dumps(dict(provider="mock", rounds=ROUNDS, seeds=list(SEEDS), groups=groups), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
