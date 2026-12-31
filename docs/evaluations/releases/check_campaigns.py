"""Compare a quiet local dashboard response on stdin with indexed runs and final shared writes."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys


def require(condition, cause):
    if not condition:
        raise ValueError(cause)


def audit(root, groups):
    root = root.resolve()
    specs = json.loads((root / "campaign-index.json").read_text())
    require(bool(specs), "No campaigns indexed")
    totals = Counter()
    for spec, group in zip(specs, groups, strict=True):
        require(group["name"] == spec["name"], "Campaign mismatch")
        for (name, allowed), row in zip(spec["runs"].items(), group["rows"], strict=True):
            require(row["name"] == name, "Row mismatch")
            path = root / spec["directory"] / name / "runs.sqlite"
            require(path.resolve() == path and root in path.parents, "Invalid study directory")
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("BEGIN")
                (key, status, metrics), = db.execute("SELECT id,status,metrics_json FROM runs")
                require(row["id"] == key, "Run mismatch")
                if status in ("running", "stopping"):
                    require(row["status"] == "interrupted", "Stop active work before this archive check")
                else:
                    require(row["status"] == status, "Terminal state mismatch")
                goal = json.loads(metrics or "{}").get("task_success") if status == "completed" else None
                require(row.get("goal") is goal, "Task flag mismatch")
                final = {}
                for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='file_write' "
                                      "ORDER BY seq", (key,)):
                    event = json.loads(raw)
                    if event.get("scope") == "shared" and event["path"] in allowed:
                        final[event["path"]] = event
                files = {item["path"]: item for item in row["files"]}
                require(len(files) == len(row["files"]) and files.keys() == final.keys(),
                        "Duplicate, missing or extra file. Inspect path, size and access rules.")
                for label, item in files.items():
                    trace = final[label]
                    require(item["author"] == trace["agent_id"] and item["write_id"] == trace["write_id"]
                            and sha256(item["text"].encode()).hexdigest() == trace["sha256"],
                            "File differs from final traced write")
                for job in (row.get("review") or {}).get("items", []):
                    if job["verdict"] == "approve":
                        require(files[job["path"]]["write_id"] == job["write_id"], "Stale approval")
                        totals["approved_versions"] += 1
                totals["rows"] += 1
                totals["files"] += len(files)
                totals["without_files"] += int(not files)
                totals["interrupted"] += int(row["status"] == "interrupted")
    require(totals["rows"] > 0, "No rows to check")
    return dict(totals)


if __name__ == "__main__":
    print(json.dumps(audit(Path(".swarm-lab"), json.load(sys.stdin)), sort_keys=True))
