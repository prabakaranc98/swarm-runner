"""Read-only diagnostics. Join by recorded identity, never filenames or error wording."""
from collections import Counter, defaultdict
import json
import operator
from math import isfinite

from swarm_lab.harness.repair_audit import RepairAudit
from swarm_lab.harness.prompt_audit import PromptAudit
from swarm_lab.harness.research_audit import ResearchAudit


def diagnose(db, run_id, communication=None, routes=None):
    if communication is None:
        from swarm_lab.harness.communication_audit import communication_audit
        routes = {}
        communication, _ = communication_audit(db, run_id, routes=routes)
    repairs = RepairAudit()
    prompts = PromptAudit()
    research = ResearchAudit()
    issues = {}
    rejected_attempts = set()
    usage = defaultdict(Counter)
    outputs = defaultdict(Counter)
    active_stages = {}
    counts = Counter()
    size_failures = {}
    draft_inputs = {}
    terminal = db.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()
    closed = terminal and terminal[0] in ("completed", "stopped", "failed", "budget_exhausted")

    def record(layer, code, clock, seq, actor, data, level="error", n=1):
        if not n:
            return
        key = (layer, code, level)
        item = issues.setdefault(key, dict(layer=layer, code=code, level=level, count=0, examples=[]))
        item["count"] += n
        if len(item["examples"]) < 3:
            ref = {"clock": clock, "seq": seq, "agent": actor, "round": data.get("round")}
            for field in ("turn_id", "action_id", "attempt_id", "message_id", "model"):
                if data.get(field):
                    ref[field] = data[field]
            item["examples"].append(ref)

    for seq, actor, kind, raw in db.execute("""SELECT seq,agent_id,kind,payload_json FROM events
        WHERE run_id=? AND kind IN ('round_started','round_ended','prompt','reply','agent_turn','message','memory_summary','action','run_finished','run_failed') ORDER BY seq""", (run_id,)):
        p = json.loads(raw)
        repairs.event(kind, actor, p)
        prompts.event(actor, kind, p)
        if kind == "reply":
            research.reply(actor, p)
        if kind == "prompt":
            research.prompt(actor, p, seq)
            counts["drafting_focus_prompts"] += bool(p.get("drafting_focus"))
            if draft := p.get("rejected_draft"):
                draft_inputs[actor, p.get("round"), draft["action_id"]] = seq
            counts["prompts"] += 1
            sizes = [len(m.get("content") or "") for m in p.get("messages", []) if isinstance(m, dict)]
            counts["prompt_chars"] += sum(sizes)
            counts["peak_prompt_chars"] = max(counts["peak_prompt_chars"], sum(sizes))
            if ctx := p.get("context"):
                counts["measured_prompts"] += 1
                for field in ("raw_feedback_chars", "projected_feedback_chars", "stale_results_suppressed"):
                    counts[field] += ctx.get(field, 0)
                if "prompt_clipped" in ctx:
                    counts["pressure_measured"] += 1
                    for field in ("prompt_clipped", "feedback_shortened", "partial_updates", "pressure_shown"):
                        counts[field] += ctx.get(field, 0)
                    if ctx["prompt_clipped"]:
                        record("context", "prompt_clipped", "event", seq, actor, p, "warning")
                elif ctx.get("assembled_chars", 0) > ctx.get("fitted_chars", 0):
                    # Earlier builds could double-count cues appended after fitting.
                    counts["legacy_size_gaps"] += 1
        elif kind == "reply":
            counts["replies"] += 1
            if actor and (p.get("finish_reason") or "").lower() in {"length", "max_tokens"}:
                outputs[actor]["length_stops"] += 1
                outputs[actor]["invalid_at_limit"] += p.get("parse") == "invalid"
            counts["shorthand_actions"] += len(p.get("shorthand") or [])
            if p.get("parse") == "invalid":
                if p.get("attempt_id"):
                    rejected_attempts.add(p["attempt_id"])
                counts["invalid_replies"] += 1
                if type(p.get("tokens")) is int:
                    counts["metered_invalid"] += 1
                    counts["invalid_reply_tokens"] += p["tokens"]
                record("response", p.get("reason") or "invalid", "event", seq, actor, p)
        elif kind == "action" and p.get("ok") is False and isinstance(p.get("tried"), dict):
            interaction = p["tried"].get("action")
            if interaction in ("say", "handoff", "meet"):
                counts["interaction_errors"] += 1
                record("communication", p.get("error_code") or f"{interaction}_rejected", "event", seq, actor, p)
        elif kind == "agent_turn":
            if p.get("stage") == "finished":
                counts["finished_turns"] += 1
                counts["paced_turns"] += p.get("outcome") == "paced"
                if p.get("outcome") in ("failed", "denied", "step_limit"):
                    record("turn", p["outcome"], "event", seq, actor, p,
                           "warning" if p["outcome"] == "step_limit" else "error")
            elif p.get("stage") in ("skipped", "cancelled", "failed"):
                record("scheduler", p["stage"], "event", seq, actor, p, "warning")
        elif kind == "message" and routes and (route := routes.get(p.get("message_id"))):
            if closed and (change := route.get("change")):
                if change["state"] in {"open", "accepted", "blocked", "unchanged", "unverified"}:
                    record("coordination", "unresolved_change", "event", seq, change["owner"], p, "warning")
            for key in ("excerpt_only", "no_later_prompt"):
                record("context", key, "event", seq, actor, p, "warning", route[key])
            missed = route["addressed"] - route["prompt_ids"] - route["no_later_prompt"]
            record("context", "absent_from_later_prompts", "event", seq, actor, p, "warning", missed)
        elif kind == "run_failed" or (kind == "run_finished" and p.get("status") in ("failed", "budget_exhausted")):
            record("outcome", p.get("stop_reason") or p.get("status") or kind, "event", seq, actor, p)

    pending, votes, current = {}, {}, {}
    read_pages = set()
    for seq, kind, raw in db.execute("""SELECT seq,kind,payload_json FROM traces
        WHERE run_id=? AND kind IN ('agent_turn','model_attempt','tool_call','file_write','handoff') ORDER BY seq""", (run_id,)):
        p = json.loads(raw)
        repairs.trace(seq, kind, p)
        prompts.trace(seq, kind, p)
        research.trace(kind, p)
        actor = p.get("agent_id")
        assignment = (p.get("round"), actor)
        if kind == "agent_turn":
            if p.get("stage") == "started":
                active_stages[assignment] = p.get("review_stage") or p.get("phase")
            elif p.get("stage") in ("finished", "failed", "cancelled"):
                active_stages.pop(assignment, None)
            continue
        if kind == "model_attempt":
            key = p.get("attempt_id")
            state = p.get("state")
            if key and state == "dispatch":
                pending[key] = (seq, actor, p)
                counts["dispatches"] += 1
            if state == "settled":
                pending.pop(key, None)
                counts["settled"] += 1
                if isinstance(p.get("input_tokens"), int) and isinstance(p.get("output_tokens"), int):
                    stage = active_stages.get(assignment) or p.get("phase") or "unclassified"
                    row = usage[(p.get("round"), stage)]
                    row["calls"] += 1
                    row["input"] += p["input_tokens"]
                    row["output"] += p["output_tokens"]
                    row["rejected"] += key in rejected_attempts
                    counts["metered"] += 1
                    counts["input_tokens"] += p["input_tokens"]
                    counts["output_tokens"] += p["output_tokens"]
                    counts["peak_input_tokens"] = max(counts["peak_input_tokens"], p["input_tokens"])
                    if actor:
                        outputs[actor]["peak"] = max(outputs[actor]["peak"], p["output_tokens"])
            if state == "denied":
                record("admission", "denied", "trace", seq, actor, p)
        elif kind == "file_write" and p.get("scope") == "shared":
            counts["shared_writes"] += 1
            if p.get("path") and p.get("write_id"):
                current[p["path"]] = p["write_id"]
                if size_failures.pop((actor, p.get("round"), p["path"]), None):
                    counts["size_recoveries"] += 1
            if p.get("bytes") == 0:
                record("workspace", "empty_write", "trace", seq, actor, p, "warning")
        elif kind == "tool_call":
            counts["tool_calls"] += 1
            result = p.get("result")
            result = result if isinstance(result, dict) else {}
            code = p.get("error_code")
            if (code == "output_constraint" and p.get("tool") == "fs_write" and not p.get("ok")
                    and p.get("scope") == "shared" and isinstance(p.get("args"), dict)
                    and isinstance(p["args"].get("path"), str)):
                key = actor, p.get("round"), p["args"]["path"]
                counts["size_rejections"] += 1
                counts["repeated_size_rejections"] += key in size_failures
                counts["rejected_drafts_shown"] += (actor, p.get("round"), p.get("action_id")) in draft_inputs
                size_failures[key] = (seq,p)
            if p.get("outcome_unknown"):
                code = "outcome_unknown"
            elif p.get("permission_denied"):
                code = "permission_denied"
            elif result.get("exit_code"):
                code = "nonzero_exit"
            if p.get("ok") is False or code:
                counts["tool_errors"] += 1
                record("tool", f'{p.get("tool") or "unknown"} · {code or "rejected"}', "trace", seq, actor, p)
            elif (p.get("tool") == "fs_read" and p.get("ok") and actor and p.get("round") is not None
                  and result.get("write_id") and isinstance(p.get("args"), dict)):
                counts["versioned_reads"] += 1
                page = (actor, p["round"], result["write_id"], str(p["args"].get("offset", 0)),
                        str(p["args"].get("limit", 12000)))
                if page in read_pages:
                    counts["repeated_reads"] += 1
                    record("context", "same_page_same_round", "trace", seq, actor, p, "warning")
                read_pages.add(page)
            elif p.get("tool") == "peer_check" and not result.get("panel") and result.get("verdict") in ("changes", "approve") and result.get("write_id") and result.get("path"):
                vote = (result["path"], result["write_id"], actor)
                if vote in votes and votes[vote][0] == result["verdict"]:
                    record("review", "repeated_verdict", "trace", seq, actor, p, "warning")
                votes[vote] = (result["verdict"], seq, p)
    if closed:
        for (actor, _, _), (seq, p) in size_failures.items():
            record("repair", "size_rejection_without_revision", "trace", seq, actor, p)
        for seq, actor, p in pending.values():
            record("provider", "dispatch_without_settlement", "trace", seq, actor, p, "warning")
    cycles, repair_metrics = repairs.report(closed)
    dismissed = {(row["path"], vote["write_id"]) for cycle in cycles for row in cycle["files"]
                 if row.get("panel_state") == "dismissed" for vote in row["panel_votes"]}
    for (path, version, actor), (verdict, seq, p) in votes.items():
        if verdict == "changes" and current.get(path) == version and (path, version) not in dismissed:
            record("review", "current_version_objected", "trace", seq, actor, p, "warning")
    metrics = {k: counts[k] for k in ("replies", "invalid_replies", "finished_turns", "dispatches", "settled",
                                      "shared_writes", "tool_calls", "tool_errors", "versioned_reads", "repeated_reads")}
    metrics["interaction_errors"] = counts["interaction_errors"]
    metrics["legacy_size_gaps"] = counts["legacy_size_gaps"]
    metrics["pressure_measured"] = counts["pressure_measured"]
    for key in ("prompt_clipped", "feedback_shortened", "partial_updates", "pressure_shown"):
        metrics[key] = counts[key] if counts["pressure_measured"] else None
    metrics["drafting_focus_prompts"] = counts["drafting_focus_prompts"]
    metrics.update({name: counts[name] for name in ("size_rejections", "repeated_size_rejections",
                                                     "rejected_drafts_shown", "size_recoveries")})
    metrics["unresolved_size_rejections"] = len(size_failures) if closed else None
    metrics["unsettled_dispatches"] = len(pending) if closed and counts["dispatches"] else None
    metrics["shorthand_actions"] = counts["shorthand_actions"]
    metrics["invalid_reply_tokens"] = (counts["invalid_reply_tokens"] if counts["replies"] and
                                       counts["metered_invalid"] == counts["invalid_replies"] else None)
    for name, numerator, denominator in (("invalid_fraction", "invalid_replies", "replies"),
                                         ("tool_error_fraction", "tool_errors", "tool_calls")):
        metrics[name] = counts[numerator] / counts[denominator] if counts[denominator] else None
    metrics.update({k: counts[k] for k in ("prompts", "peak_prompt_chars", "metered", "measured_prompts", "paced_turns")})
    for key in ("input_tokens", "output_tokens", "peak_input_tokens"):
        metrics[key] = counts[key] if counts["metered"] else None
    for key in ("raw_feedback_chars", "projected_feedback_chars", "stale_results_suppressed"):
        metrics[key] = counts[key] if counts["measured_prompts"] else None
    metrics["mean_input_tokens"] = counts["input_tokens"] / counts["metered"] if counts["metered"] else None
    metrics["mean_prompt_chars"] = counts["prompt_chars"] / counts["prompts"] if counts["prompts"] else None
    prompt_metrics, prompt_audit = prompts.report()
    metrics.update(prompt_metrics)
    metrics.update(communication)
    metrics.update(research.report())
    metrics["full_delivery_fraction"] = ((communication["prompt_ids"] - communication["excerpt_only"])
                                         / communication["tagged_deliveries"] if communication["tagged_deliveries"] else None)
    metrics.update(repair_metrics)
    metrics["recheck_fraction"] = (metrics["rechecked_revisions"] / metrics["repair_writes"]
                                    if metrics["repair_writes"] else None)
    by_stage = [dict(round=tick, stage=stage, **row) for (tick, stage), row in usage.items()]
    return {"metrics": metrics, "prompt_audit": prompt_audit, "repair_cycles": cycles, "usage_by_stage": by_stage,
            "output_by_agent": {actor: dict(values) for actor, values in outputs.items()},
            "findings": sorted(issues.values(), key=lambda x: (x["level"], -x["count"]))}


COMPARISONS = {"<=": operator.le, ">=": operator.ge, "==": operator.eq, "<": operator.lt, ">": operator.gt}


def assess(metrics, rules):
    """Missing evidence is explicitly unscored. Never evaluate user-supplied code."""
    checks = []
    for rule in rules:
        name, op, threshold = rule["metric"], rule["op"], rule["value"]
        if name not in metrics or op not in COMPARISONS or type(threshold) not in (int, float) or not isfinite(threshold):
            raise ValueError("Invalid evaluation rule")
        value = metrics[name]
        state = "unscored" if value is None else "pass" if COMPARISONS[op](value, threshold) else "fail"
        checks.append({"metric": name, "op": op, "value": threshold, "observed": value, "state": state})
    return checks
