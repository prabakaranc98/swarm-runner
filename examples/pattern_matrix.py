"""Offline factorial design for the real SDK. No provider calls or model credentials required."""
import argparse
from itertools import product
import json
from pathlib import Path

from field_trials import field_plan
from swarm_lab.sdk import preview


def conditions():
    """Change only routing, retention, sharing and the assigned search goals at each size."""
    for base in field_plan().values():
        if not base.get("min_contributors") or base["context_policy"].get("share_trials"):
            continue
        for size, topology, specialize, retain, share in product(
                (5, 6, 7), ("broadcast_board", "ring"), (False, True), (False, True), (False, True)):
            ids = [f"a{i:03d}" for i in range(size)]
            roles = dict(base["agent_goals"])
            extras = ["Find a case in which the leading approach fails.", "Check reproducibility and close evidence gaps."]
            roles.update(zip(ids[5:], extras))
            policy = dict(base["context_policy"], retain_updates=retain, share_trials=share)
            opts = dict(base, topology=topology, context_policy=policy, n_agents=size, concurrency=size,
                        tool_permissions={a:list(base["tool_permissions"]["a000"]) for a in ids},
                        agent_goals=roles if specialize else None)
            # Any integration instruction in the study brief remains constant across arms.
            yield opts


def matrix():
    rows = []
    for cfg in conditions():
        row = dict(study=cfg["experiment"], agents=cfg["n_agents"], topology=cfg["topology"],
                   assigned_goals=bool(cfg["agent_goals"]), retained=cfg["context_policy"]["retain_updates"],
                   early_trials=cfg["context_policy"]["share_trials"], cap=cfg["budget_usd"])
        try:
            estimate = preview(**cfg)["estimate"]
            row.update(valid=True, estimate=estimate["estimated_usd"])
        except ValueError as exc:
            row.update(valid=False, reason=str(exc))
        rows.append(row)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--json", type=Path)
    args = p.parse_args()
    rows = matrix()
    accepted = [r for r in rows if r["valid"]]
    print(f"{len(rows)} configurations, {len(accepted)} valid, {len(rows)-len(accepted)} rejected")
    print("Valid configurations with planning estimate above cap:", sum(r["estimate"]>r["cap"] for r in accepted))
    for reason in sorted({r["reason"] for r in rows if not r["valid"]}):
        print(reason)
    if args.json:
        args.json.write_text(json.dumps(rows, indent=2))
