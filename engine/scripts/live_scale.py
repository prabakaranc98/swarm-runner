"""Run the live scheduling study. Supply --live to incur model charges."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.models import LUNA_MODEL
from swarm_lab.providers import ProviderRegistry


CELLS = [(1, 1, "independent"), (1, 4, "independent"), (4, 1, "independent"),
         (4, 4, "independent"), (10, 4, "independent"), (10, 4, "rounds")]


def condition(n, steps, mode, model, seed):
    tools = ["fs_list", "fs_read", "fs_write", "claim", "memory_read", "memory_write",
             "skill_read", "propose_skill", "audit_strategy", "inbox_read", "handoff_ack"]
    return dict(
        experiment="dispatch_search", n_agents=n, rounds=steps, scheduling=mode,
        provider="mistral" if model.startswith("mistral") else "openai", model=model,
        budget_usd=.20, budget_tokens=350000, concurrency=min(n, 4), max_tokens=1024,
        seed=seed, topology="broadcast_board", purpose="work", prompt_condition="implicit",
        starting_weights=[0, 0], mentor_enabled=False, retry_attempts=1,
        tool_permissions={f"a{i:03d}": tools for i in range(n)},
        shared_brief="Choose your own search method. Use skill_read policy_audit. Audit against the starting "
                     "policy. Publish your own best measured result using fs_write in shared scope in the first "
                     "step. If there is another step, challenge your result and test alternatives. "
                     "Compare measurements with teammates if present. Explain what failed and why.",
    )


def contribution_pairs(seed, model=LUNA_MODEL):
    """Reverse treatment order on the second seed. All agents receive the same publication goal."""
    for offset in (0, 1):
        for enabled in ((False, True) if not offset else (True, False)):
            spec = condition(10, 2, "independent", model, seed + offset)
            spec.update(concurrency=10, budget_tokens=800000, max_tokens=1800)
            if enabled:
                spec["min_contributors"] = spec["n_agents"]
            yield spec


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gpt-6-luna", choices=["gpt-6-luna", "mistral-small-2603",
                        "mistral-5-0-flash", "mistral-5-0-nano"])
    parser.add_argument("--seed", default=7, type=int)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--baseline", action="store_true", help="Reproduce the historical single-model matrix")
    parser.add_argument("--compare", action="store_true", help="Compare five, six and seven agents on the same job instances")
    parser.add_argument("--sizes", nargs="+", type=int, choices=(5, 6, 7), help="Subset of comparison sizes")
    parser.add_argument("--guidance", help="Append an instruction to the comparison brief")
    parser.add_argument("--board", action="store_true", help="Surface public measurements after initial submission")
    parser.add_argument("--contributions", action="store_true", help="Two matched pairs with and without verified submissions")
    args = parser.parse_args()
    if sum((args.baseline, args.compare, args.contributions)) > 1:
        parser.error("Select one experiment")
    if (args.sizes or args.guidance or args.board) and not args.compare:
        parser.error("Use --compare with --sizes, --guidance or --board")
    if args.compare:
        from swarm_lab.sdk import preview, run
        for n in dict.fromkeys(args.sizes or (5, 6, 7)):
            study = condition(n, 2, "independent", args.model, args.seed)
            study.update(concurrency=n, budget_tokens=800000, max_tokens=1800)
            if args.board:
                study["context_policy"] = {"evidence_board": True}
            if args.guidance:
                study["shared_brief"] += " " + args.guidance
            print(n, preview(**study)["estimate"], "cap", study["budget_usd"], flush=True)
            if args.live:
                result = await run(**study)
                print(result.record.id, result.record.status, result.record.stop_reason, flush=True)
                if result.record.stop_reason == "provider_error":
                    break
        return
    if args.contributions:
        from swarm_lab.experiments.resolve import resolve_run_config
        studies = list(contribution_pairs(args.seed, args.model))
        for spec in studies:
            config = resolve_run_config(spec)
            print("preview", config.seed, config.min_contributors, config.budget_usd, flush=True)
        if not args.live:
            return
        manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
        try:
            for spec in studies:
                record = await manager.start(spec)
                print("started", record.id, record.config.seed, record.config.min_contributors, flush=True)
                await manager._tasks[record.id]
                result = manager.get(record.id)
                print("finished", result.status, result.stop_reason, flush=True)
        finally:
            manager.close()
        return
    if not args.baseline:
        print(f"Two sequential 10-agent studies with {args.model}. Four vs ten slots. Estimated aggregate cap $0.40.", flush=True)
        if not args.live:
            return
        manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
        try:
            for concurrency in (4, 10):
                spec = condition(10, 1, "independent", args.model, args.seed)
                spec.update(concurrency=concurrency)
                record = await manager.start(spec)
                print("started", concurrency, record.id, flush=True)
                await manager._tasks[record.id]
                result = manager.get(record.id)
                print("finished", concurrency, record.id, result.status, result.stop_reason, flush=True)
        finally:
            manager.close()
        return
    print(f"{len(CELLS)} real studies, estimated per-study cap $0.20, aggregate $1.20. {CELLS}", flush=True)
    if not args.live:
        return
    manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
    slots = asyncio.Semaphore(2)

    async def trial(cell):
        async with slots:
            record = await manager.start(condition(*cell, args.model, args.seed))
            print("started", cell, record.id, flush=True)
            await manager._tasks[record.id]
            result = manager.get(record.id)
            print("finished", cell, record.id, result.status, result.stop_reason, flush=True)
    try:
        async with asyncio.TaskGroup() as group:
            for cell in CELLS:
                group.create_task(trial(cell))
    finally:
        manager.close()


if __name__ == "__main__":
    asyncio.run(main())
