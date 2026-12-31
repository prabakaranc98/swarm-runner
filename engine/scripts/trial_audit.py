"""Read-only measurement repeat audit. Exports aggregate counts, never parameters or scores."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
from swarm_lab.harness.project import Trials


def audit(db):
    for run, raw in db.execute("SELECT id,config_json FROM runs ORDER BY id"):
        config = json.loads(raw)
        study = config.get("experiment")
        if config.get("provider") == "mock" or not is_teamwork_experiment(study):
            continue
        rule = getattr(get_teamwork_plugin(study), "contribution_rule", None)
        if not getattr(rule, "trial_projection", None):
            continue
        board = Trials(rule)
        for (event,) in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
            data = json.loads(event)
            board.observe(data["agent_id"], data.get("tool"), data)
        yield {"run": run, "study": study, **board.stats()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, nargs="?", default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    parser.add_argument("--per-run", action="store_true")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        runs = list(audit(db))
    totals = defaultdict(Counter)
    for row in runs:
        group = totals[row["study"]]
        group["runs"] += 1
        group["runs_with_measurements"] += int(bool(row["measured"]))
        group.update({k: v for k, v in row.items() if isinstance(v, int)})
    print(json.dumps(runs if args.per_run else totals, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
