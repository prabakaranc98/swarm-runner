"""Two live SDK runs with identical instructions and grants. Preview unless explicitly launched."""
import argparse
import asyncio
from pathlib import Path

from delegation import plan
from scaling import launch
from swarm_lab.sdk import preview


def pair():
    # Preserve the original delivery check for comparison with the archived controls.
    common = plan(require_task_receipt=False)["library"]
    # Both sides can read and update tasks. Neither gets the round-only project summary.
    return {mode: dict(common, scheduling=mode, max_tokens=2200, budget_tokens=600000,
                       budget_usd=.64, context_policy=dict(fresh_board=True))
            for mode in ("independent", "rounds")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/scheduler-pair"))
    args = parser.parse_args()
    configs = pair()
    for mode, cfg in configs.items():
        print(mode, preview(**cfg)["estimate"], "cap", cfg["budget_usd"], flush=True)
    if args.live:
        asyncio.run(launch(configs, args.directory, 1))
