"""Exercise run-level budget stopping with matched scripted agents in the visible local lab."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.update(OPENAI_API_KEY="", MISTRAL_API_KEY="")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from swarm_lab.config import get_settings
from swarm_lab.harness.manager import RunManager
from swarm_lab.providers.registry import ProviderRegistry


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=32)
    args = parser.parse_args()
    settings = get_settings()
    manager = RunManager(settings.swarm_db_path, ProviderRegistry(settings))
    payload = dict(provider="mock", experiment="public_goods", n_agents=100, seed=7,
                   rounds=args.rounds, incentive="shared", topology="broadcast_board", purpose="experiment",
                   stop_on_consensus=False, history_limit=8, memory_limit=12, max_message_chars=280)
    cases = []
    try:
        for cap in (400_000, 1_000_000, 2_000_000, 4_000_000):
            run = await manager.start({**payload, "budget_tokens": cap})
            print(cap, run.id, file=sys.stderr, flush=True)
            await manager._tasks[run.id]
            record = manager.get(run.id)
            if record.status not in {"completed", "budget_exhausted"} or not record.metrics:
                raise RuntimeError((record.status, record.error))
            metrics = record.metrics
            cases.append(dict(id=record.id, cap=cap, status=record.status, used=record.budget.tokens_used,
                              steps=metrics.rounds_completed, messages=metrics.message_volume,
                              goal=metrics.task_success, outside_largest=metrics.polarization))
    finally:
        manager.close()
    print(json.dumps(dict(config=payload, cases=cases), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
