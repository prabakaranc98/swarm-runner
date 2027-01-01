"""Compare solo and distributed optimization under a common provider spending cap."""

import argparse
import asyncio
import json
from itertools import permutations
from pathlib import Path
from random import Random

from scaling import MODEL, launch
from swarm_lab.sdk import preview, register_document

SEEDS = (941, 953)
POLICIES = ("free", "window", "barrier", "rounds")
CAP = 0.57
WIDTH = 7
OUTPUT = "dispatch.json"
TOOLS = ["context_read", "plan_update", "work_list", "work_update", "inbox_read",
         "memory_read", "memory_write", "fs_read", "fs_list", "fs_write", "python"]


def matrix(seed):
    rng = Random(seed)
    return [[rng.randint(2, 29) for _ in range(WIDTH)] for _ in range(WIDTH)]


def rank(rows, sites):
    times = [row[site] for row, site in zip(rows, sites, strict=True)]
    return max(times), sum(times)


def references(rows):
    available = list(range(len(rows)))
    greedy = []
    for row in rows:
        site = min(available, key=row.__getitem__)
        available.remove(site)
        greedy.append(site)
    return min(rank(rows, p) for p in permutations(range(len(rows)))), rank(rows, greedy)


def assess(rows, raw):
    if not raw:
        return "missing"
    try:
        doc = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return "invalid"
    if not isinstance(doc, dict):
        return "invalid"
    ranks = []
    for key, prefix in (("sites", ""), ("alternative", "other_")):
        sites = doc.get(key)
        if not (isinstance(sites, list) and all(type(i) is int for i in sites)
                and sorted(sites) == list(range(len(rows)))):
            return "invalid_" + key
        ranks.append(rank(rows, sites))
        for name, value in zip(("worst", "total"), ranks[-1]):
            actual = doc.get(prefix + name)
            if type(actual) is not int or actual != value:
                return "incorrect_" + prefix + name
    if ranks[0] != references(rows)[0]:
        return "suboptimal"
    if ranks[1] <= ranks[0]:
        return "alternative_not_worse"
    if not isinstance(doc.get("reason"), str) or not doc["reason"].strip():
        return "missing_reason"
    return "pass"


def register(seed):
    rows = matrix(seed)

    def check(raw):
        if assess(rows, raw) != "pass":
            return "Verify both assignments, all totals, optimality, tie breaking and explanation."

    return register_document(
        f"dispatch_{seed}", output=OUTPUT, check=check, stop_when_valid=True,
        goal=f"Assign {WIDTH} crews to {WIDTH} sites, one crew per site. Minimize the largest travel "
             "time, then minimize total travel time. Publish shared dispatch.json containing sites "
             "(optimal site IDs in crew order), worst and total (integer minutes), alternative "
             "(a strictly worse feasible assignment), other_worst and other_total (its integer "
             "minutes), and reason (explain the tradeoff). Crew and site IDs start at 0.",
    )


def options(seed, study, n, policy):
    actors = [f"a{i:03d}" for i in range(n)]
    rows = matrix(seed)
    documents = []
    for i, actor in enumerate(actors):
        content = "\n".join(f"Crew {j} minutes by site: {rows[j]}" for j in range(i, len(rows), n))
        documents.append(dict(id=f"input{i}", title="Travel times", agents=[actor], content=content))
    return dict(
        experiment=study, provider="anthropic", model=MODEL, purpose="work",
        n_agents=n, concurrency=n, seed=seed, rounds=4, speak_policy="all",
        topology="broadcast_board", scheduling="rounds" if policy == "rounds" else "independent",
        max_turn_lead=2 if policy == "window" else None, retry_attempts=1,
        budget_usd=CAP, budget_tokens=450000, max_tokens=1600,
        shared_brief="All travel times are in private input documents distributed across participants. "
                     "Decide how to work. Verify the actual saved version. Cite message IDs in uses "
                     "when relying on others' evidence. Pass when finished.",
        context_policy=dict(track_changes=True, fresh_board=True, final_barrier=policy == "barrier",
                            retain_results=dict(python="stdout", context_read="content"),
                            message_chars=3000, calls_per_turn=18 if n == 1 else 3),
        context_documents=documents,
        agent_goals={actor: f"Your context_read document ID is input{i}." for i, actor in enumerate(actors)},
        tool_permissions={actor: TOOLS.copy() for actor in actors},
    )


def schedule():
    for index, seed in enumerate(SEEDS):
        study = register(seed)
        yield f"{seed}-1-solo", options(seed, study, 1, "solo")
        sizes = (5, 6, 7)
        for n in (reversed(sizes) if index else sizes):
            policies = POLICIES[n % 4:] + POLICIES[:n % 4]
            for policy in (reversed(policies) if index else policies):
                yield f"{seed}-{n}-{policy}", options(seed, study, n, policy)


def pending(plan, prior_roots):
    """Never retry an admitted trial, including failed or unmetered work."""
    seen = set()
    for root in prior_roots:
        saved = json.loads((root / "plan.json").read_text())
        if saved != {k: v for k, v in plan.items() if k not in seen}:
            raise ValueError("Prior campaign plan differs or is out of order")
        admitted = {p.name for p in root.iterdir() if p.is_dir()}
        if not admitted <= saved.keys():
            raise ValueError("Unknown run directory")
        seen.update(admitted)
    return {k: v for k, v in plan.items() if k not in seen}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/collective-gain/v1"))
    parser.add_argument("--prior", type=Path, action="append", default=[],
                        help="Stopped campaign root to exclude. Supply every prior root in order.")
    args = parser.parse_args()
    plan = dict(schedule())
    for cfg in plan.values():
        preview(**cfg)
    cap = sum(round(cfg["budget_usd"] * 100) for cfg in plan.values())
    print(f"{len(plan)} trials, combined estimated ceiling USD {cap / 100:.2f}", flush=True)
    for seed in SEEDS:
        print(seed, "exact and greedy", references(matrix(seed)), flush=True)
    remaining = pending(plan, args.prior)
    print(len(remaining), "unstarted, prior admissions charged at their full cap for planning", flush=True)
    if args.live and remaining:
        if cap > 1500:
            raise SystemExit("Plan exceeds campaign cap")
        asyncio.run(launch(remaining, args.directory, 3))
