"""Read-only comparison of live review work. Emits counts and run IDs, never draft or prompt text."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.diagnostics import diagnose
from swarm_lab.harness.review_policy import policy_for


def audit(db, run):
    row = db.execute("SELECT config_json,status,stop_reason FROM runs WHERE id=?", (run,)).fetchone()
    if not row:
        raise ValueError("Unknown run")
    config = json.loads(row[0])
    if config["provider"] == "mock" or config.get("panel_source") or row[1] not in ("failed", "completed", "budget_exhausted"):
        raise ValueError("Choose a terminal provider-backed original study")
    plugin = get_teamwork_plugin(config["experiment"])
    policy = policy_for(plugin)
    saved = db.execute("SELECT payload_json FROM teamwork_artifacts WHERE run_id=?", (run,)).fetchone()
    gate = (json.loads(saved[0]).get("acceptance") if saved else None) or {}
    version = gate.get("policy_version")
    compatible_reads = policy.supports_read_audit(plugin.criteria, version)
    presented, prompts, replies = {}, 0, set()
    for actor, kind, raw in db.execute("SELECT agent_id,kind,payload_json FROM events WHERE run_id=? "
                                       "AND kind IN ('prompt','reply') ORDER BY seq", (run,)):
        event = json.loads(raw)
        identity = actor, event.get("turn_id")
        if kind == "reply":
            replies.add(identity)
        elif "shared_pages" in event:
            prompts += 1
            presented[identity] = {(page["path"], page["write_id"], page["ref"]) for page in event["shared_pages"]}

    actions, reads, projected, stages, repeats = Counter(), {}, {}, {}, set()
    for kind, raw in db.execute("SELECT kind,payload_json FROM traces WHERE run_id=? "
                                "AND kind IN ('tool_call','model_attempt','agent_turn') ORDER BY seq", (run,)):
        event = json.loads(raw)
        who, turn = event.get("agent_id"), event.get("turn_id")
        actor = who, event.get("round")
        if kind == "agent_turn" and event["stage"] == "started":
            stages[actor] = event.get("review_stage")
        elif kind == "model_attempt" and event.get("state") == "settled" and (who, turn) in replies:
            for path, write, ref in presented.get((who, turn), ()):
                if (who, path, write, ref) in reads:
                    projected[who, path, write] = turn
        elif kind == "tool_call" and event.get("ok"):
            data = event.get("result") or {}
            if event["tool"] == "fs_read" and event.get("scope") == "shared" and data.get("content") and data.get("write_id"):
                key = who, data["path"], data["write_id"]
                reads.setdefault(key, turn)
                reads[(*key, event["action_id"])] = turn
                if stages.get(actor) == "recheck":
                    args = event.get("args") or {}
                    page = actor, data["write_id"], args.get("offset", 0), args.get("limit", 12000)
                    actions["recheck_reads"] += 1
                    actions["recheck_repeated_pages"] += page in repeats
                    repeats.add(page)
            elif event["tool"] == "peer_check":
                actions["checks"] += 1
                required = [(who, data["path"], data["write_id"])]
                if compatible_reads:
                    required.extend((who, rule.source, data.get("dependency_writes", {}).get(rule.source))
                                    for rule in policy.for_path(data["path"]) if rule.require_read)
                actions["target_first_opened_same_reply"] += reads.get(required[0]) == turn
                actions["target_or_bound_source_first_opened_same_reply"] += any(
                    reads.get((who, path, write)) == turn
                    for path, write in {**data.get("dependency_writes", {}), data["path"]: data["write_id"]}.items())
                if prompts and compatible_reads:
                    actions["missing_prior_display"] += any(key not in projected for key in required)
            elif event["tool"] == "assemble_private":
                actions["private_assemblies"] += 1
    report = diagnose(db, run)
    counts = report["metrics"]
    fields = ("assigned_rechecks", "submitted_rechecks", "reserve_rechecks", "reserve_submissions",
              "correction_assignments", "correction_submissions", "unsubmitted_corrections",
              "reassigned_drafts", "reassigned_submissions",
              "ready_without_verdict", "repair_writes", "rechecked_revisions", "invalid_replies")
    metrics = {field: counts.get(field, 0) for field in fields}
    metrics["recall"] = {key:counts.get(key) for key in ("recall_prompts", "recall_selected", "recall_shown",
                         "recall_chars", "checks_with_recall", "tools_citing_recall")} if counts.get("recall_prompts") else None
    metrics.update({field: actions[field] for field in ("checks", "target_first_opened_same_reply",
                    "target_or_bound_source_first_opened_same_reply", "recheck_reads", "recheck_repeated_pages",
                    "private_assemblies")})
    metrics["missing_prior_display"] = actions["missing_prior_display"] if prompts and compatible_reads else None
    if not prompts:
        metrics["ready_without_verdict"] = None
    return dict(id=run, study=config["experiment"], policy=version, status=row[1], stop=row[2],
                files={item["path"]: item["state"] for item in gate.get("checks", ())}, **metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        print(json.dumps([audit(db, run) for run in args.runs], indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
