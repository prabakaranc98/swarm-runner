"""Compare a single solver, five isolated proposals and a five-agent swarm."""
import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path

from collective_gain import options, register
from scaling import launch
from swarm_lab.sdk import preview

SEEDS = (977, 991)


def config(seed, study, arm):
    count = 5 if arm == "swarm" else 1
    cfg = options(seed, study, count, "rounds")
    doc, = options(seed, study, 1, "rounds")["context_documents"]
    cfg.update(context_documents=[dict(doc, agents=None)], agent_goals={},
               budget_usd=.14 if arm == "candidate" else .70,
               shared_brief="The complete travel matrix is in context_read document input0. "
                            "Choose your strategy. Check the saved answer. Pass when finished.")
    cfg["context_policy"]["calls_per_turn"] = 4
    return cfg


def plan():
    cells = {}
    for seed in SEEDS:
        study = register(seed)
        arms = ["solo", "swarm", *(f"candidate{i}" for i in range(5))]
        for arm in arms if seed == SEEDS[0] else reversed(arms):
            cells[f"{seed}-{arm}"] = config(seed, study, arm.rstrip("0123456789"))
    return cells


def select(raws):
    """Plurality of submitted site arrays. Ties go to the first proposal in slot order."""
    votes = {}
    for slot, raw in enumerate(raws):
        try:
            sites = json.loads(raw)["sites"]
        except (ValueError, TypeError, KeyError, RecursionError):
            continue
        if isinstance(sites, list) and sites and all(type(x) is int for x in sites):
            votes[slot] = tuple(sites)
    counts = Counter(votes.values())
    return max(votes, key=lambda slot: counts[votes[slot]], default=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab/release-repair/selection"))
    args = parser.parse_args()
    cells = plan()
    cents = sum(round(preview(**cfg)["budget_usd"] * 100) for cfg in cells.values())
    print(len(cells), "cells, cap in USD cents", cents, flush=True)
    if args.live and cents <= 420:
        asyncio.run(launch(cells, args.root, 3))
