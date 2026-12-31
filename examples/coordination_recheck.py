"""Repeat the failed market study and the scheduler pair. Preview by default."""
import argparse
import asyncio
from pathlib import Path

from scheduler_pair import pair
from scaling import launch
from swarm_lab.sdk import preview


def plan():
    import release_trials
    # Build the market configuration without registering unrelated document studies.
    market = release_trials.market_plan()
    schedules = pair()
    rows = {"market-original":market, "market-repeat":dict(market, seed=72)}
    for seed, order in ((73, ("rounds", "independent")), (74, ("independent", "rounds"))):
        for schedule in order:
            rows[f"{schedule}-{seed}"] = dict(schedules[schedule], seed=seed)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/coordination-recheck"))
    args = parser.parse_args()
    configs = plan()
    for key, cfg in configs.items():
        print(key, preview(**cfg)["estimate"], "cap", cfg["budget_usd"], flush=True)
    if sum(c["budget_usd"] for c in configs.values()) > 5.061:
        raise ValueError("Combined budget exceeded")
    if args.live:
        asyncio.run(launch(configs, args.directory, 1))
