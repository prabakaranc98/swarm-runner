"""Matched independent teams. Preview one arm by default, use a new directory for each live arm."""
import argparse
import asyncio
from pathlib import Path

from scaling import launch
from scheduler_pair import pair
from swarm_lab.sdk import preview


def plan(arm):
    common = pair()["independent"]
    policy = dict(common["context_policy"])
    if arm == "window":
        policy.update(final_barrier=True, calls_per_turn=4)
    return {f"{arm}-{seed}": dict(common, seed=seed, context_policy=policy)
            for seed in (72, 73, 74)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("control", "window"))
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    configs = plan(args.arm)
    for key, cfg in configs.items():
        print(key, preview(**cfg)["estimate"], "cap", cfg["budget_usd"], flush=True)
    if sum(c["budget_usd"] for c in configs.values()) > 1.921:
        raise ValueError("Combined budget exceeded")
    if args.live:
        asyncio.run(launch(configs, Path(".swarm-lab") / f"closing-{args.arm}", 1))
