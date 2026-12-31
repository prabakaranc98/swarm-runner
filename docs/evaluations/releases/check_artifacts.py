"""Check local artifact availability separately from the historical task flags."""
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))
from scripts.check_manifest import example_plans
from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
from swarm_lab.harness.outputs import collect_outputs


def audit(paths):
    list(example_plans())  # Register the trusted SDK examples once, without launching them.
    seen = set()
    rows = defaultdict(Counter)
    for path in paths:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            for key, status, config, metrics in db.execute(
                    "SELECT id,status,config_json,metrics_json FROM runs WHERE finished_at IS NOT NULL"):
                cfg = json.loads(config)
                if key in seen or cfg["provider"] == "mock":
                    continue
                seen.add(key)
                name = cfg["experiment"]
                row = rows[name]
                row["runs"] += 1
                hit = status == "completed" and json.loads(metrics or "{}").get("task_success") is True
                row["hits"] += int(hit)
                if not is_teamwork_experiment(name):
                    row["no_team_plugin"] += 1
                    continue
                saved = db.execute("SELECT payload_json FROM teamwork_artifacts WHERE run_id=?", (key,)).fetchone()
                plugin = get_teamwork_plugin(name)
                view = collect_outputs(path.parent / "workspaces", key, plugin, json.loads(saved[0]) if saved else {})
                files = view["files"]
                readable = [f for f in files if "text" in f]
                row["readable_files"] += len(readable)
                row["runs_with_files"] += int(bool(readable))
                row["hits_with_files"] += int(hit and bool(readable))
                row["omitted"] += view["omitted"]
                row["missing_or_unavailable"] += len(files) - len(readable)
                row["version_accepted"] += int(view["accepted"])
                row["hits_version_accepted"] += int(hit and view["accepted"])
    return rows


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("Supply the same archives as the checklist")
    print(json.dumps(audit([Path(p) for p in sys.argv[1:]]), indent=2, sort_keys=True))
