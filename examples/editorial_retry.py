"""Exploratory smaller editorial team with one draft round and more token headroom."""
import argparse
import asyncio
from pathlib import Path
from field_trials import field_plan
from scaling import launch
from swarm_lab.sdk import preview


def retry_plan():
    cfg = field_plan()["newsletter"]
    cfg.update(n_agents=5, concurrency=5, rounds=4, budget_usd=1.44, budget_tokens=700000, max_tokens=1700)
    for field in ("agent_goals", "tool_permissions"):
        cfg[field] = {who:v for who,v in cfg[field].items() if int(who[1:]) < 5}
    cfg["shared_brief"] += (
        " Round one is the only draft round. Keep the pitch under 145 words. "
        "Review the current pitch before checking a dependent edition. Verify the matching versions. "
        "Change the pitch only for a material issue because it invalidates dependent reviews.")
    return {"newsletter-retry":cfg}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    plan = retry_plan()
    print(preview(**plan["newsletter-retry"])["estimate"], flush=True)
    if args.live:
        asyncio.run(launch(plan, Path(".swarm-lab/editorial-retry"), 1))
