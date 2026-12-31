"""Read-only inventory of live history. Aggregate heterogeneous revisions without ranking models."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.communication_audit import communication_audit
from swarm_lab.harness.parallel import measure


def inventory(paths, *, reply_model=None):
    seen = set()
    studies = defaultdict(Counter)
    outcomes = defaultdict(Counter)
    stops, providers, actions, deliveries, peaks = (Counter() for _ in range(5))
    review = Counter()
    for path in paths:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            for key, raw, status, reason, metrics in db.execute(
                    "SELECT id, config_json, status, stop_reason, metrics_json FROM runs WHERE finished_at IS NOT NULL"):
                config = json.loads(raw)
                if config["provider"] == "mock" or key in seen:
                    continue
                seen.add(key)
                outcome = json.loads(metrics or "{}").get("task_success")
                studies[config["experiment"]].update(runs=1, completed=int(status == "completed"),
                    scored=int(outcome is not None), passed=int(outcome is True),
                    completed_passes=int(status == "completed" and outcome is True))
                if reply_model is not None:
                    models = set(db.execute("""SELECT DISTINCT json_extract(payload_json,'$.provider'),
                        json_extract(payload_json,'$.model') FROM events WHERE run_id=? AND kind='reply'""", (key,)))
                    if models == {reply_model}:
                        studies[config["experiment"]].update(
                            model_runs=1, model_hits=int(status == "completed" and outcome is True))
                result = "passed" if outcome is True else "failed" if outcome is False else "unscored"
                outcomes[status][result] += 1
                stops[reason or "unknown"] += 1
                providers[config["provider"]] += 1
                timing = measure(db, key)
                peaks[str(timing["peak_calls"]) if timing["peak_calls"] else "no_overlap_data"] += 1
                deliveries.update(communication_audit(db, key)[0])
                for name, count in db.execute("""SELECT json_extract(payload_json,'$.tool'),count(*) FROM traces
                        WHERE run_id=? AND kind='tool_call' AND json_extract(payload_json,'$.ok')=1 GROUP BY 1""",(key,)):
                    actions[name or "unknown"] += count
                row = db.execute("SELECT payload_json FROM teamwork_artifacts WHERE run_id=?", (key,)).fetchone()
                gate = (json.loads(row[0]).get("acceptance") if row else None)
                if gate:
                    review["recorded"] += 1
                    review["passed"] += int(gate["accepted"])
                    if gate.get("checks") and all(c["state"] == "approved" for c in gate["checks"]):
                        review["approved_but_short"] += int(len(gate["reviewers"]) < gate.get("required_reviewers",0))
    return dict(runs=len(seen), studies=studies, outcomes=outcomes, configured_provider=providers, stops=stops,
                successful_tool_calls=actions, communication=deliveries, review=review, peak_invocations=peaks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    print(json.dumps(inventory(parser.parse_args().archives), indent=2, sort_keys=True))
