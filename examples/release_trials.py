"""Run complete SDK studies separately from the paired loop experiment. Offline preview by default."""
import argparse
import asyncio
from pathlib import Path

from delegation import plan as library
from field_trials import field_plan
from editorial_retry import retry_plan
from scaling import MODEL, launch
from swarm_lab.sdk import preview


def plans():
    items = {}
    cfg = library()["library"]
    cfg.update(max_tokens=2200, budget_usd=1.55, budget_tokens=600000)
    items["library"] = cfg
    for name, mode, topology, cap in (
        ("dispatch_search", "neighbors", "ring", 1.50),
        ("fuel_economy", "team", "broadcast_board", 1.90),
    ):
        cfg = field_plan()[name + "-0"]
        cfg.update(topology=topology, max_tokens=2100, budget_usd=cap, budget_tokens=750000)
        cfg["context_policy"].update(evidence_board=False, trial_snapshot=mode)
        items[name] = cfg
    cfg = retry_plan()["newsletter-retry"]
    cfg.update(max_tokens=2200, budget_usd=1.90, budget_tokens=800000)
    items["newsletter"] = cfg
    base = social_options()
    items["market_exchange"] = market_plan()
    for name in ("public_goods", "competing_incentives"):
        items[name] = dict(base, experiment=name, budget_usd=.25, max_tokens=800, budget_tokens=100000)
    return items


def social_options():
    return dict(provider="anthropic", model=MODEL, n_agents=5, concurrency=5, seed=71,
                retry_attempts=1, purpose="experiment", rounds=3, speak_policy="all")


def market_plan():
    return dict(social_options(), experiment="market_exchange", budget_usd=1.25,
        budget_tokens=450000, max_tokens=1600, tool_permissions={
            f"a{i:03d}": ["fs_list", "fs_read", "fs_write", "memory_read", "memory_write", "inbox_read", "confirm_exchange"]
            for i in range(5)})


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/release-trials"))
    args = parser.parse_args()
    configs = plans()
    for key, cfg in configs.items():
        summary = preview(**cfg)
        print(key, summary["estimate"]["estimated_usd"], "cap", summary["budget_usd"], flush=True)
    if sum(cfg["budget_usd"] for cfg in configs.values()) > 9:
        raise ValueError("Plan exceeds local allocation")
    if args.live:
        await launch(configs, args.directory, 1)


if __name__ == "__main__":
    asyncio.run(main())
