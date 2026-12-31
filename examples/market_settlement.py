"""Live peer attestations. Review verifies message routing, agreement and ledger entries."""
import argparse
import asyncio
from pathlib import Path
from release_trials import market_plan
from scaling import launch
from swarm_lab.sdk import preview


def plan(*, visible=False):
    cfg = dict(market_plan(), budget_usd=1.05, topology="broadcast_board")
    for permissions in cfg["tool_permissions"].values():
        permissions.append("confirm_exchange")
        if visible:
            permissions.append("exchange_status")
    if visible:
        cfg.update(budget_usd=.90,
                   shared_brief="Check exchange_status before finalizing ledger.md. Reconcile the public receipts "
                                "and describe the actual deliveries. Leave time for the shared file.")
    return {"visible" if visible else "receipts": cfg}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--visible", action="store_true")
    args = parser.parse_args()
    configs = plan(visible=args.visible)
    for name, cfg in configs.items():
        print(name, preview(**cfg)["estimate"], "cap", cfg["budget_usd"], flush=True)
    if args.live:
        asyncio.run(launch(configs, Path(".swarm-lab") / ("market-visible" if args.visible else "market-settlement"), 1))
