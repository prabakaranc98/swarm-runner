"""Offline audit of scheduling studies. Takes run IDs, never starts a model."""
import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from swarm_lab.config import get_settings
from swarm_lab.harness.parallel import measure


def audit(db, run):
    row = db.execute("""select config_json, metrics_json, payload_json from runs
                        join teamwork_artifacts on run_id=id where id=?""", (run,)).fetchone()
    if not row or json.loads(row[0])["experiment"] != "dispatch_search":
        raise ValueError(f"Missing scheduling study results for {run}")
    config, metrics, obs = map(json.loads, row)
    tested, shown = defaultdict(set), defaultdict(set)
    read_refs, writes = {}, {}
    for actor, raw in db.execute("select agent_id,payload_json from events where run_id=? and kind='prompt'", (run,)):
        shown[actor].update(json.loads(raw).get("input_refs", []))
    for seq, kind, raw in db.execute("""select seq,kind,payload_json from traces
            where run_id=? and kind in ('tool_call','file_write') order by seq""", (run,)):
        data = json.loads(raw)
        actor = data["agent_id"]
        result = data.get("result") or {}
        if kind == "file_write":
            writes[data["write_id"]] = (seq, actor, data.get("uses", []))
        elif data.get("ok") and data["tool"] == "audit_strategy":
            tested[actor].add((result["a"], result["b"], seq))
        elif (data.get("ok") and data["tool"] == "fs_read" and result.get("scope") == "shared"
              and result.get("author") and result["author"] != actor and result.get("read_ref") in shown[actor]):
            read_refs[actor, result["read_ref"]] = seq
    verified = readers = cited = 0
    policies = obs["policies"]
    for policy in policies:
        seq, actor, uses = writes[policy["version"]]
        if actor != policy["agent"]:
            raise ValueError("Write author mismatch")
        verified += any((a, b) == (policy["a"], policy["b"]) and t < seq for a, b, t in tested[actor])
        readers += any(who == actor and t < seq for (who, ref), t in read_refs.items())
        cited += any(read_refs.get((actor, ref), seq) < seq for ref in uses)
    occupancy = measure(db, run)
    return dict(id=run, seed=config["seed"], minimum=config.get("min_contributors"),
                policies=len(policies), distinct_parameters=len({(p["a"],p["b"]) for p in policies}),
                tested_before_write=verified, peer_read_before_write=readers, cited_peer_read=cited,
                messages=metrics.get("message_volume"), cost_usd=metrics["cost_usd"],
                heldout=obs["objective_result"]["value"], baseline=obs["objective_result"]["baseline"],
                **{key: occupancy[key] for key in ("peak_calls", "same_agent_overlaps", "seconds")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--db", type=Path, default=Path(get_settings().swarm_db_path))
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for run in args.runs:
            print(json.dumps(audit(db, run)))
