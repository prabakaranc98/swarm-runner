"""Run a fresh panel against the sealed shared files of an earlier review-limit run."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.panel_replay import case_config, validate_source
from swarm_lab.providers.registry import ProviderRegistry


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--size", type=int, default=2)
    parser.add_argument("--tokens", type=int, default=90000)
    parser.add_argument("--usd", type=float, default=0.20)
    parser.add_argument("--live", action="store_true", help="Incur provider charges")
    args = parser.parse_args()
    manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
    try:
        try:
            config = resolve_run_config(case_config(manager.get(args.source), args.size, args.tokens, args.usd))
            validate_source(manager.store, config)
        except ValueError as error:
            parser.error(str(error))
        print(f"Panel of {config.dispute_panel_size} · {config.budget_tokens} tokens · estimated ceiling ${config.budget_usd}")
        if args.live:
            record = await manager.start(config)
            print(record.id, flush=True)
            await manager._tasks[record.id]
            result = manager.get(record.id)
            print(result.status, result.stop_reason)
    finally:
        manager.close()


if __name__ == "__main__":
    asyncio.run(main())
