"""Run the three independent scheduling policies again after a completion change."""
import argparse
import asyncio
from decimal import Decimal
from pathlib import Path

from audit_collective_gain import audit
from collective_gain import pending, schedule
from scaling import launch


def repeat(plan, roots):
    if pending(plan, roots):
        raise ValueError("The initial comparison is incomplete")
    reserved = Decimal(0)
    for root in roots:
        for directory in root.iterdir():
            if directory.is_dir():
                row = audit(directory, "original", plan[directory.name])
                limit = Decimal(str(plan[directory.name]["budget_usd"]))
                cost = Decimal(str(row["cost"]))
                reserved += limit if row["unknown"] else cost
    # The second instance has no uncertain calls in the original measurements.
    selected = {k: v for k, v in plan.items() if v["seed"] == 953 and v["n_agents"] > 1
                and v["scheduling"] == "independent"}
    total = reserved + sum(Decimal(str(v["budget_usd"])) for v in selected.values())
    if total > 15:
        raise ValueError("Combined estimate would exceed campaign allowance")
    return selected, total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--continue-unstarted", action="store_true",
                        help="Exclude every admitted repeat and use a new single-use root.")
    args = parser.parse_args()
    root = Path(".swarm-lab/collective-gain")
    selected, total = repeat(dict(schedule()), [root / "v1", root / "v2"])
    destination = root / "completion"
    if args.continue_unstarted:
        selected = pending(selected, [destination])
        destination = root / "completion-rest"
    print(f"{len(selected)} repeats, combined estimated exposure USD {total}", flush=True)
    if args.live and selected:
        asyncio.run(launch(selected, destination, 3))
