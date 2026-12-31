"""Keep the task and grants fixed. Change when public measurements are visible."""
import argparse
import asyncio
from pathlib import Path
from field_trials import field_plan
from scaling import launch
from swarm_lab.sdk import preview


def plan():
    base = dict(field_plan()["fuel_economy-0"], budget_usd=.81, seed=73)
    return {label: dict(base, context_policy=dict(base["context_policy"], **policy))
            for label, policy in (("immediate", dict(share_trials=True)), ("prior", dict(trial_snapshot="team")))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    configs = plan()
    for key, cfg in configs.items():
        print(key, preview(**cfg)["estimate"], "cap", cfg["budget_usd"], flush=True)
    if args.live:
        asyncio.run(launch(configs, Path(".swarm-lab/exploration-timing"), 1))
