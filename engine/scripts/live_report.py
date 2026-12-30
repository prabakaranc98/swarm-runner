"""Read-only local campaign export. No provider calls, raw content or private profiles."""
import argparse
from datetime import datetime
import json
import sqlite3
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.communication_audit import communication_audit, message_flags
from swarm_lab.harness.prompt_audit import PromptAudit
from swarm_lab.harness.parallel import measure


def summarize(db, row):
    ident = row["id"]
    config = json.loads(row["config_json"])
    budget = json.loads(row["budget_json"] or "{}")
    metrics = json.loads(row["metrics_json"] or "{}")
    artifact = db.execute("SELECT payload_json FROM teamwork_artifacts WHERE run_id=?", (ident,)).fetchone()
    team = json.loads(artifact[0]) if artifact else {}
    behavior = team.get("behavior", {})
    models, actions, failed, sources, writes = (Counter() for _ in range(5))
    largest_output, truncated, length_stops = Counter(), Counter(), Counter()
    checks, invalid, empty_native, credits, prompts = 0, 0, 0, 0, 0
    empty_shared_writes = 0
    evidence = []
    audit = PromptAudit() if any("plan_update" in tools for tools in (config.get("tool_permissions") or {}).values()) else None
    for seq, kind, raw in db.execute("SELECT seq,kind,payload_json FROM traces WHERE run_id=? AND kind IN "
                                "('tool_call','model_attempt','file_write') ORDER BY seq", (ident,)):
        p = json.loads(raw)
        if audit and p.get("tool") == "plan_update":
            audit.trace(seq, kind, p)
        if config["experiment"] == "capstone_roundup" and (kind == "file_write" or p.get("tool") in
                ("source_reference", "web_search", "firecrawl_search", "peer_check")):
            from types import SimpleNamespace
            evidence.append(SimpleNamespace(kind=kind, payload=p, seq=len(evidence)))
        if kind == "model_attempt" and p.get("state") == "settled":
            models[p.get("reported_model") or "unreported"] += 1
            if p.get("agent_id") and p.get("output_tokens") is not None:
                actor = p["agent_id"]
                largest_output[actor] = max(largest_output[actor], p["output_tokens"])
        if kind == "file_write" and p.get("scope") == "shared" and p.get("tool") in ("fs_write", "publish"):
            writes[p["agent_id"]] += 1
            empty_shared_writes += int(p.get("bytes") == 0)
        if kind == "tool_call":
            name = p["tool"]
            actions[name] += 1
            result = p.get("result") or {}
            if not p.get("ok") or result.get("exit_code", 0):
                failed[name] += 1
            elif name in ("firecrawl_search", "web_search"):
                sources[result.get("source") or "unknown"] += 1
                credits += result.get("credits") or 0
            elif name == "peer_check":
                checks += 1

    replies = Counter()
    for actor, kind, raw in db.execute("SELECT agent_id,kind,payload_json FROM events WHERE run_id=? AND kind IN ('reply','prompt')",
                                (ident,)):
        p = json.loads(raw)
        if kind == "prompt":
            prompts += 1
            if audit and "plan_input" in p:
                audit.event(actor, kind, p)
        else:
            replies[p.get("model") or "unreported"] += 1
            if p.get("reason") == "truncated":
                truncated[actor] += 1
            if (p.get("finish_reason") or "").lower() in {"length", "max_tokens"}:
                length_stops[actor] += 1
            invalid += int(p.get("parse") == "invalid")
            empty_native += int(p.get("finish_reason") == "tool_calls" and bool(p.get("provider_text_empty")))
    flags = message_flags(db, ident) if team else {}
    start, end = row["started_at"], row["finished_at"]
    trial = team.get("policy_trial")
    roundup = None
    if evidence:
        from swarm_lab.experiments.capstone.evidence import coverage
        roundup = coverage(team.get("artifact_markdown") or "", team.get("artifact_identity") or {}, evidence)
    extra = {}
    if audit:
        extra["plans"] = audit.report()[1]["plans"]
    parallel = measure(db, ident)
    if parallel["peak_turns"] or parallel["peak_calls"]:
        extra["parallel"] = {k: parallel[k] for k in (
            "peak_turns", "peak_calls", "occupancy", "same_agent_overlaps", "turns_completed",
            "turns_open", "failed_calls", "unmatched_transports", "longest_call")}
    return {
        **extra,
        "focus_work": config.get("context_policy", {}).get("focus_work", False),
        "fresh_board": config.get("context_policy", {}).get("fresh_board", False),
        "recall_pages": config.get("context_policy", {}).get("recall_pages", False),
        "public_leads": len(config.get("file_leads", {})),
        "panel_source": config.get("panel_source"), "panel_size": config.get("dispute_panel_size", 0),
        "steps": config.get("rounds"), "concurrency": config.get("concurrency"), "seed": config.get("seed"),
        "seconds": round((datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds(), 2) if start and end else None,
        "decision": team.get("decision"), "policy_trial": trial,
        "flagged_messages": len(flags),
        "flag_reasons": dict(Counter(flag.split(" for ")[0].split(":")[0] for issues in flags.values() for flag in issues)),
        "empty_shared_writes": empty_shared_writes, "roundup_review": roundup,
        "improved": trial["candidate_cost"] < trial["baseline_cost"] if trial else None,
        "id": ident, "study": config["experiment"], "n": config["n_agents"], "schedule": config["scheduling"],
        "max_tokens": config.get("max_tokens"), "agent_max_tokens": config.get("agent_max_tokens", {}),
        "largest_output_by_agent": dict(largest_output), "truncated_by_agent": dict(truncated),
        "provider_length_stops_by_agent": dict(length_stops),
        "topology": config["topology"], "goals": len(config.get("agent_goals") or {}),
        "status": row["status"], "stop": row["stop_reason"], "study_check": metrics.get("task_success"),
        "peer_accepted": (team.get("acceptance") or {}).get("accepted"),
        "messages": metrics.get("message_volume"), "polarization": metrics.get("polarization") if not team else None,
        "communication": communication_audit(db, ident)[0] if team else None,
        "attempts": dict(models), "prompts": prompts, "replies": dict(replies),
        "invalid": invalid, "empty_native": empty_native, "writes_by_agent": dict(writes),
        "behavior": {k: behavior[k] for k in ("linked_writes", "peer_reads", "expired_claims") if k in behavior},
        "tools": dict(actions), "failed_tools": dict(failed), "checks": checks, "search_sources": dict(sources),
        "tokens": budget.get("tokens_used", 0), "estimated_usd": budget.get("cost_usd", 0),
        "unknown_usd": budget.get("cost_unknown", 0), "firecrawl_credits": credits,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    parser.add_argument("--since-run", required=True)
    parser.add_argument("--through-run", required=True)
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    with db:
        rows = db.execute("""SELECT * FROM runs WHERE created_at BETWEEN
               (SELECT created_at FROM runs WHERE id=?) AND (SELECT created_at FROM runs WHERE id=?)
               AND json_extract(config_json,'$.provider')!='mock' ORDER BY created_at""",
                          (args.since_run, args.through_run)).fetchall()
        if not rows:
            parser.error("Empty interval or invalid IDs")
        runs = [summarize(db, row) for row in rows]
    db.close()
    totals = {k: round(sum(r[k] for r in runs), 8) for k in ("tokens", "estimated_usd", "unknown_usd", "firecrawl_credits")}
    print(json.dumps({"scope": "Engine only. Direct API probes excluded. Historical checks vary by run.",
                      "totals": totals, "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
