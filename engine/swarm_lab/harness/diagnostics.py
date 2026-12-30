"""Read-only diagnostics. Join by recorded identity, never filenames or error wording."""
from collections import Counter
import json
import operator
from math import isfinite


def diagnose(db, run_id, communication=None, routes=None):
    if communication is None:
        from swarm_lab.harness.communication_audit import communication_audit
        routes = {}
        communication, _ = communication_audit(db, run_id, routes=routes)
    issues = {}
    counts = Counter()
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
        WHERE run_id=? AND kind IN ('prompt','reply','agent_turn','message','run_finished') ORDER BY seq""", (run_id,)):
        p = json.loads(raw)
        if kind == "prompt":
            counts["prompts"] += 1
            sizes = [len(m.get("content") or "") for m in p.get("messages", []) if isinstance(m, dict)]
            counts["prompt_chars"] += sum(sizes)
            counts["peak_prompt_chars"] = max(counts["peak_prompt_chars"], sum(sizes))
            if ctx := p.get("context"):
                counts["measured_prompts"] += 1
                for field in ("raw_feedback_chars", "projected_feedback_chars", "stale_results_suppressed"):
                    counts[field] += ctx.get(field, 0)
                if ctx.get("assembled_chars", 0) > ctx.get("fitted_chars", 0):
                    record("context", "prompt_clipped", "event", seq, actor, p, "warning")
        elif kind == "reply":
            counts["replies"] += 1
            if p.get("parse") == "invalid":
                counts["invalid_replies"] += 1
                record("response", p.get("reason") or "invalid", "event", seq, actor, p)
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
            for key in ("excerpt_only", "no_later_prompt"):
                record("context", key, "event", seq, actor, p, "warning", route[key])
            missed = route["addressed"] - route["prompt_ids"] - route["no_later_prompt"]
            record("context", "absent_from_later_prompts", "event", seq, actor, p, "warning", missed)
        elif kind == "run_finished" and p.get("status") in ("failed", "budget_exhausted"):
            record("outcome", p.get("stop_reason") or p["status"], "event", seq, actor, p)

    pending, votes, current = {}, {}, {}
    for seq, kind, raw in db.execute("""SELECT seq,kind,payload_json FROM traces
        WHERE run_id=? AND kind IN ('model_attempt','tool_call','file_write') ORDER BY seq""", (run_id,)):
        p = json.loads(raw)
        actor = p.get("agent_id")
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
                    counts["metered"] += 1
                    counts["input_tokens"] += p["input_tokens"]
                    counts["output_tokens"] += p["output_tokens"]
                    counts["peak_input_tokens"] = max(counts["peak_input_tokens"], p["input_tokens"])
            if state == "denied":
                record("admission", "denied", "trace", seq, actor, p)
        elif kind == "file_write" and p.get("scope") == "shared":
            counts["shared_writes"] += 1
            if p.get("path") and p.get("write_id"):
                current[p["path"]] = p["write_id"]
            if p.get("bytes") == 0:
                record("workspace", "empty_write", "trace", seq, actor, p, "warning")
        elif kind == "tool_call":
            counts["tool_calls"] += 1
            result = p.get("result")
            result = result if isinstance(result, dict) else {}
            code = p.get("error_code")
            if p.get("outcome_unknown"):
                code = "outcome_unknown"
            elif p.get("permission_denied"):
                code = "permission_denied"
            elif result.get("exit_code"):
                code = "nonzero_exit"
            if p.get("ok") is False or code:
                counts["tool_errors"] += 1
                record("tool", f'{p.get("tool") or "unknown"} · {code or "rejected"}', "trace", seq, actor, p)
            elif result.get("verdict") in ("changes", "approve") and result.get("write_id") and result.get("path"):
                vote = (result["path"], result["write_id"], actor)
                if vote in votes and votes[vote][0] == result["verdict"]:
                    record("review", "repeated_verdict", "trace", seq, actor, p, "warning")
                votes[vote] = (result["verdict"], seq, p)
    if closed:
        for seq, actor, p in pending.values():
            record("provider", "dispatch_without_settlement", "trace", seq, actor, p, "warning")
    for (path, version, actor), (verdict, seq, p) in votes.items():
        if verdict == "changes" and current.get(path) == version:
            record("review", "current_version_objected", "trace", seq, actor, p, "warning")
    metrics = {k: counts[k] for k in ("replies", "invalid_replies", "finished_turns", "dispatches", "settled",
                                      "shared_writes", "tool_calls", "tool_errors")}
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
    metrics.update(communication)
    metrics["full_delivery_fraction"] = ((communication["prompt_ids"] - communication["excerpt_only"])
                                         / communication["tagged_deliveries"] if communication["tagged_deliveries"] else None)
    return {"metrics": metrics, "findings": sorted(issues.values(), key=lambda x: (x["level"], -x["count"]))}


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
