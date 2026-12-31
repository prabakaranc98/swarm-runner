"""Read-only inspection of capability visibility and unmet review requirements."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.communication_audit import communication_audit

TOOLS = ("work_list", "work_update", "plan_update", "memory_write", "handoff_ack", "inbox_read",
         "context_focus", "bash", "python", "cast_vote")


def inspect_run(db, key):
    row = db.execute("""SELECT config_json, stop_reason, payload_json FROM runs
        LEFT JOIN teamwork_artifacts ON run_id=id WHERE id=? AND finished_at IS NOT NULL""", (key,)).fetchone()
    if not row:
        raise ValueError(f"No finished recording for {key}")
    config, stop, artifact = json.loads(row[0]), row[1], json.loads(row[2] or "{}")
    grants = config.get("tool_permissions") or {}
    counts = {name: dict(explicit_grants=sum(name in g for g in grants.values()),
                         prompt_mentions=0, attempts=0, successes=0) for name in TOOLS}
    prompts = 0
    guided = 0
    rechecks = set()
    for kind, raw in db.execute("""SELECT kind,payload_json FROM events
             WHERE run_id=? AND kind IN ('prompt','agent_turn')""", (key,)):
        event = json.loads(raw)
        if kind == "prompt":
            prompts += 1
            text = " ".join(str(m.get("content", "")) for m in event.get("messages", []))
            guided += int(any(m.get("role") == "system" and "How this runtime works" in m.get("content", "")
                              for m in event.get("messages", [])))
            for name in counts:
                counts[name]["prompt_mentions"] += int(name in text)
        elif (event.get("round") == config["rounds"] and event.get("stage") == "started"
              and event.get("review_stage") == "recheck"):
            rechecks.add(event["agent_id"])
    calls = {}
    for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'", (key,)):
        call = json.loads(raw)
        if call.get("ok"):
            args = json.dumps(call.get("args"), sort_keys=True)
            calls.setdefault(call["tool"], []).append(args)
        if call.get("tool") in counts:
            stats = counts[call["tool"]]
            stats["attempts"] += 1
            stats["successes"] += int(bool(call.get("ok")))
    gate = artifact.get("acceptance") or {}
    required = gate.get("required_reviewers")
    reviewers = set(gate.get("reviewers", []))
    gap = None if required is None else max(0, required - len(reviewers))
    checks = gate.get("checks", [])
    deliveries, _ = communication_audit(db, key)
    usage = {tool:dict(successes=len(rows), distinct_inputs=len(set(rows))) for tool, rows in calls.items()}
    return dict(id=key, deliveries=deliveries, successful_inputs=usage, study=config["experiment"], agents=config["n_agents"], stop=stop,
                explicit_rosters=len(grants), prompts=prompts, guide_mentions=guided, tools=counts,
                required_reviewers=required, counted_reviewers=sorted(reviewers),
                final_round_rechecks=sorted(rechecks), missing_reviewers=gap,
                all_files_approved_but_short=bool(gap and checks and all(c["state"] == "approved" for c in checks)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        print(json.dumps([inspect_run(db, key) for key in dict.fromkeys(args.ids)], indent=2))
