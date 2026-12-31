"""Compose live action-team capabilities and pass measured results between study stages."""
import argparse
import asyncio
import json
from swarm_lab.workflow import Stage, plan, execute

PACKS = {
    "workspace": ("fs_read", "fs_list", "fs_write", "bash", "python", "claim"),
    "focus": ("memory_read", "memory_write", "context_focus", "plan_update"),
    "delegate": ("work_list", "work_update", "handoff_ack"),
    "deliberate": ("inbox_read",),
    "vote": ("cast_vote",),
    "search": ("audit_strategy", "skill_read"),
}
STUDIES = {"search": ("dispatch_search", "search"), "vote": ("mechanism_vote", "vote")}


def compose(options, packs, *, guide=True):
    """Add named permissions to an explicitly defined roster without changing the study."""
    if set(packs) - PACKS.keys():
        raise ValueError("Unknown capability pack")
    roster = {f"a{i:03d}" for i in range(options["n_agents"])}
    existing = options.get("tool_permissions") or {}
    if set(existing) - roster:
        raise ValueError("Unknown agent")
    grants = {who: sorted(set(existing.get(who, ())).union(*(PACKS[p] for p in packs)))
              for who in sorted(roster)}
    policy = dict(options.get("context_policy") or {}, runtime_guide=guide)
    return dict(options, tool_permissions=grants, context_policy=policy)


def stage(name, n, *, guide=True, weights=None):
    study, pack = STUDIES[name]
    options = dict(experiment=study, purpose="work", n_agents=n, concurrency=n, rounds=2,
                   provider="openai", model="gpt-6-luna", topology="broadcast_board",
                   scheduling="rounds", retry_attempts=1, budget_tokens=450000,
                   max_tokens=1600, budget_usd=.16, seed=71,
                   shared_brief="Choose how to organize the work. If useful, propose work on the shared board, "
                                "divide exploration and compare results. Try a private workspace command to "
                                "check your environment. If earlier notes become distracting, summarize them "
                                "with context_focus. Preserve uncertainties. Do not claim unverified results.")
    if name == "search":
        options.update(starting_weights=weights or [0, 0], context_policy={"evidence_board": True})
    elif weights is not None:
        raise ValueError("This study does not accept inherited weights")
    return compose(options, ("workspace", "focus", "delegate", "deliberate", pack), guide=guide)


def inherit(parents):
    return {"starting_weights": parents["search"].observation["policy_trial"]["weights"]}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=STUDIES)
    parser.add_argument("--agents", type=int, choices=(5, 6, 7), default=5)
    parser.add_argument("--no-guide", action="store_true")
    parser.add_argument("--next-generation", action="store_true")
    parser.add_argument("--live", action="store_true")
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--claude", action="store_true", help="Haiku 4.5")
    models.add_argument("--luna", action="store_true")
    models.add_argument("--sonnet", action="store_true", help="Sonnet 5.6 via Anthropic API")
    args = parser.parse_args()
    if args.next_generation and args.study != "search":
        parser.error("Selection needs a scored search study")
    options = stage(args.study, args.agents, guide=not args.no_guide)
    if not (args.luna or args.claude):
        options.update(provider="anthropic", model="claude-sonnet-5-6", budget_usd=.85)
    if args.claude:
        options.update(provider="anthropic", model="claude-haiku-4-5-20251001", budget_usd=.55)
    stages = {args.study: Stage(options)}
    if args.next_generation:
        stages["successor"] = Stage(dict(options, seed=72), ("search",), inherit)
    budget = options["budget_usd"] * len(stages)
    compiled = plan(stages, budget_usd=budget)
    print(json.dumps({k:v for k,v in compiled.items() if k != "previews"}))
    for key, info in compiled["previews"].items():
        print(key, info["estimate"], info["config"]["tool_permissions"]["a000"], flush=True)
    if args.live:
        results = await execute(stages, budget_usd=budget)
        for key, result in results.items():
            if result is None:
                print(key, "blocked by dependency or provider failure")
                continue
            print(key, result.record.id, result.record.status, result.record.stop_reason, flush=True)
            print(json.dumps({k:result.observation[k] for k in ("policy_trial","decision")
                              if k in result.observation}))


if __name__ == "__main__":
    asyncio.run(main())
