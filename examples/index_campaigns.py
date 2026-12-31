"""Explicitly choose which saved SDK outputs appear on the local dashboard."""
import json
from pathlib import Path


def index(root):
    groups = []
    for directory, name in (("delegation", "Self-organized library guide"),
                            ("board-trial", "Task board · retained updates off (0) and on (1)"),
                            ("editorial-retry", "Newsletter · shorter drafting phase"),
                            ("scaling-comparison", "Procurement · project board off (0) and on (1)"),
                            ("field-trials", "Field tests · trial sharing off (0) and on (1)"),
                            ("scaling", "Interrupted procurement attempts"),
                            ("release-trials", "Library and interrupted scheduling"),
                            ("release-followup", "Coordination and evidence sharing"),
                            ("scheduler-pair", "Independent and synchronized schedules")):
        path = root / directory / "plan.json"
        if not path.is_file():
            continue
        runs = {}
        for key, cfg in json.loads(path.read_text()).items():
            if directory in {"scaling", "release-trials"} and not (path.parent / key / "runs.sqlite").is_file():
                continue
            paths = ["order.json"]
            if cfg["experiment"] == "accessibility_walk":
                paths = ["guide.md"]
            if cfg["experiment"] == "dispatch_search":
                paths = [f"strategies/a{i:03d}.json" for i in range(cfg["n_agents"])]
            if cfg["experiment"] == "fuel_economy":
                paths = ["report.md"] + [f"models/a{i:03d}.json" for i in range(cfg["n_agents"])]
            if cfg["experiment"] == "newsletter":
                paths = list(cfg["file_leads"])
            if cfg["experiment"] == "market_exchange":
                paths = ["ledger.md"]
            if cfg["experiment"] in {"public_goods", "competing_incentives"}:
                paths = []
            runs[key] = paths
        groups.append(dict(name=name, directory=directory, runs=runs, show_board=True))
    return groups


if __name__ == "__main__":
    root = Path(".swarm-lab")
    with (root / "campaign-index.json").open("x") as out:
        json.dump(index(root), out, indent=2)
