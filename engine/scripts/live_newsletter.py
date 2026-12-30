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
    parser.add_argument("--concurrency", type=int, choices=range(1,11), help="Override per-team slots")
    parser.add_argument("--staged-review", action="store_true", help="Let authors finish before final peer checks")
    parser.add_argument("--dispute-panel-size", type=int, default=0, help="Independent peers to resolve split final votes")
    parser.add_argument("--repair-rounds", type=int, default=0, help="Reserve existing rounds for objections and rechecks")
    parser.add_argument("--fresh-board", action="store_true", help="Retire shown board items and prompt for durable decisions")
    parser.add_argument("--recall-pages", action="store_true", help="Rank earlier shared passages within the evidence allowance")
    parser.add_argument("--personal-plan", action="store_true", help="Grant each agent a versioned private plan")
    parser.add_argument("--plan", type=Path, help="Editorial goals, limits and grants in JSON")
    parser.add_argument("--file-leads", type=Path, help="JSON object mapping shared paths to public drafting leads")
    parser.add_argument("--focus-work", action="store_true", help="Separate team gaps from individual responsibilities")
    parser.add_argument("--pace-tokens", action="store_true", help="Share remaining tokens across speakers and rounds")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--common-goal-only", action="store_true", help="Remove individual goals")
    args = parser.parse_args()
    path = args.plan or ENGINE.parent / "docs/evaluations/newsletter-plan.json"
    plans = []
    for config in json.loads(path.read_text()):
        if config.get("experiment") != "newsletter":
            parser.error("Use an editorial plan for this runner")
        if args.provider == "mixed":
            if config["provider"] != "openai":
                continue
            config["agent_models"] = mixed_ten()
        elif args.provider not in (config["provider"], "both"):
            continue
        grants = config["tool_permissions"]["all"]
        if args.personal_plan:
            grants = list(dict.fromkeys([*grants, "plan_update"]))
        config["tool_permissions"] = {f"a{i:03d}": grants for i in range(config["n_agents"])}
        config["seed"] = args.seed
        config["staged_review"] = args.staged_review or args.repair_rounds > 0
        config["repair_rounds"] = args.repair_rounds
        config["dispute_panel_size"] = args.dispute_panel_size
        config["context_policy"] = {"pace_tokens": args.pace_tokens, "focus_work": args.focus_work,
                                    "fresh_board": args.fresh_board, "recall_pages": args.recall_pages}
        if args.file_leads:
            config["file_leads"] = json.loads(args.file_leads.read_text(encoding="utf-8"))
        if args.concurrency:
            config["concurrency"] = args.concurrency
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
