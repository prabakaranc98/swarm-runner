"""Hold task permissions constant and toggle recall of addressed messages."""
import argparse
import asyncio
from pathlib import Path

from scaling import launch, options, register
from swarm_lab.sdk import preview


def board_plan(study):
    plan = {}
    for retain in (False, True):
        cfg = options(study, "harbor", 5, True)
        cfg.update(budget_usd=.68, budget_tokens=400000, max_tokens=1800)
        cfg["context_policy"].update(retain_updates=retain, message_chars=2600)
        cfg["shared_brief"] += (
            " Coordinate on the shared task board. Choose which dependencies need tracked work. "
            "Use work_update with operation post, claim or complete and work_list for revisions. "
            "Specialists may publish evidence files for the writer. Complete only with your own shared file. "
            "Only a000 should edit order.json. Share concise verifiable facts, then pass when finished.")
        for tools in cfg["tool_permissions"].values():
            tools.extend(["work_list", "work_update", "memory_write", "memory_read"])
            if "fs_write" not in tools:
                tools.append("fs_write")
        plan[f"board-{int(retain)}"] = cfg
    return plan


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    p.add_argument("--directory", type=Path, default=Path(".swarm-lab/board-trial"))
    args = p.parse_args()
    plan = board_plan(register("harbor"))
    for name, cfg in plan.items():
        print(name, preview(**cfg)["estimate"], flush=True)
    if args.live:
        await launch(plan, args.directory, 2)


if __name__ == "__main__":
    asyncio.run(main())
