"""Run a mixed-provider editorial team. Sends no email."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))

from swarm_lab.config import get_settings
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.models import mixed_ten
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.providers.registry import ProviderRegistry


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Incur provider charges")
    parser.add_argument("--provider", choices=("mixed", "openai", "mistral", "both"), default="mixed")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--common-goal-only", action="store_true", help="Remove individual goals")
    args = parser.parse_args()
    path = ENGINE.parent / "docs/evaluations/newsletter-plan.json"
    plans = []
    for config in json.loads(path.read_text()):
        if args.provider == "mixed":
            if config["provider"] != "openai":
                continue
            config["agent_models"] = mixed_ten()
        elif args.provider not in (config["provider"], "both"):
            continue
        grants = config["tool_permissions"]["all"]
        config["tool_permissions"] = {f"a{i:03d}": grants for i in range(config["n_agents"])}
        config["seed"] = args.seed
        if args.common_goal_only:
            del config["agent_goals"]
        resolve_run_config(config)
        plans.append(config)
    print(f"{len(plans)} live studies, estimated ceiling ${sum(p['budget_usd'] for p in plans):.2f}")
    if not args.live:
        return
    manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
    try:
        for payload in plans:
            record = await manager.start(payload)
            print("mixed" if args.provider == "mixed" else payload["provider"], record.id, flush=True)
            await manager._tasks[record.id]
            completed = manager.get(record.id)
            print(completed.status, completed.stop_reason, flush=True)
    finally:
        manager.close()


if __name__ == "__main__":
    asyncio.run(main())
