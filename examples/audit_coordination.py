"""Offline scheduler and communication summary for explicitly selected indexed campaign directories."""
import argparse
from collections import Counter
import json
from contextlib import closing
from pathlib import Path
import sqlite3

from swarm_lab.harness.campaign import activity
from swarm_lab.harness.parallel import measure


def summarize(folder, paths):
    db_path = folder / "runs.sqlite"
    if db_path.resolve() != db_path:
        raise ValueError("Refusing a linked campaign database")
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        row = activity(db, folder, paths)
        config = json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (row["id"],)).fetchone()[0])
        timing = measure(db, row["id"])
        paced, = db.execute("""SELECT count(*) FROM events WHERE run_id=? AND kind='agent_turn'
            AND json_extract(payload_json,'$.stage')='finished'
            AND json_extract(payload_json,'$.outcome')='paced'""", (row["id"],)).fetchone()
        tokens, = db.execute("""SELECT sum(json_extract(payload_json,'$.tokens')) FROM events
            WHERE run_id=? AND kind='reply'""", (row["id"],)).fetchone()
        skipped, = db.execute("""SELECT count(*) FROM events WHERE run_id=? AND kind='action'
            AND json_extract(payload_json,'$.error_code')='step_limit'""", (row["id"],)).fetchone()
    c = row["coordination"]
    e = row["exploration"]
    totals = {k:row[k] for k in ("study", "status", "goal", "stop", "seconds", "peak", "overlap",
                                 "occupancy", "calls", "cost", "reserved", "pending", "timeline", "failures",
                                 "measured", "repeated")}
    return dict(**totals, cohort=folder.parent.name, case=folder.name, seed=config["seed"],
                planned_turns=config["rounds"], by_round=c["by_round"], final_barrier=row["final_barrier"], replies=row["calls_per_turn"],
                paced=paced, tokens=tokens, tasks=dict(Counter(item["state"] for item in c["tasks"])),
                current_receipts=sum(t.get("current") is True for t in c["tasks"]),
                families=e["families"], settings=e["settings"], settlement=row["settlement"],
                objective=row["objective"], schedule=config["scheduling"], longest=(timing["longest_call"] or {}).get("seconds"),
                shown=c["shown"] if c["tagged"] else None, addressed=c["addressed"], late=c["late"],
                cited=c["cited"] if c["tagged"] else None, skipped=skipped,
                prompt_rows=e["prompt_rows"], peer_rows=e["peer_rows"],
                outputs=[dict(path=f["path"], author=f["author"], size=len(f["text"].encode())) for f in row["files"]])


def audit(root, directories):
    root = root.resolve()
    groups = json.loads((root / "campaign-index.json").read_text())
    rows = []
    for name in dict.fromkeys(directories):
        group, = (g for g in groups if g["directory"] == name)
        for key, paths in sorted(group["runs"].items()):
            folder = root / name / key
            if folder.resolve() != folder or folder.parent.parent != root:
                raise ValueError("Invalid campaign folder")
            rows.append(summarize(folder, paths))
    return dict(coordination=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+")
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab"))
    args = parser.parse_args()
    print(json.dumps(audit(args.root, args.directories), indent=2))
