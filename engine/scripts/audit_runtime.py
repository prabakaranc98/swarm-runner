"""Read-only contracts for finished local action-team runs. No model calls or task-specific answers."""
import argparse
from contextlib import closing
import json
from math import isclose
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.parallel import measure
from swarm_lab.harness.topologies import neighbors_for_agent
from swarm_lab.harness.types import RunConfig


def audit(db, key):
    row = db.execute("""SELECT config_json, budget_json, metrics_json, payload_json, status, stop_reason
        FROM runs LEFT JOIN teamwork_artifacts ON id=run_id WHERE id=? AND finished_at IS NOT NULL""",
        (key,)).fetchone()
    if not row:
        raise ValueError("Expected an existing terminal run")
    config, budget, metrics, obs = [json.loads(x or "{}") for x in row[:4]]
    status, stop = row[4:]
    spec = RunConfig.model_validate(config)
    people = set(obs.get("agent_models", {}))
    errors, unknown = set(), set()
    def check(condition, name):
        if not condition:
            errors.add(name)

    timing = measure(db, key)
    if not people or config.get("provider") == "mock":
        unknown.add("live roster unavailable")
    else:
        check(len(people) == config["n_agents"], "roster size")
    check(timing["peak_turns"] <= timing["slots"] and timing["peak_calls"] <= timing["slots"], "concurrency")
    check(not timing["same_agent_overlaps"], "exclusive agent turns")
    check(not timing["turns_open"] and not timing["unmatched_transports"], "unfinished work")
    turns, attempts, calls, routes, writes = {}, {}, set(), {}, {}
    tokens = settled = 0
    usd = 0.0
    for seq, kind, raw in db.execute("""SELECT seq,kind,payload_json FROM traces WHERE run_id=?
            AND kind IN ('model_attempt','agent_turn','communication','file_write') ORDER BY seq""", (key,)):
        item = json.loads(raw)
        who = item.get("agent_id") or item.get("sender")
        if people:
            check(who in people, "unknown actor")
        if kind == "agent_turn":
            turn = (who, item.get("assignment_id") or (item.get("phase"), item.get("round")))
            stage = item["stage"]
            allowed = {None: {"queued"}, "queued": {"started", "cancelled", "skipped"},
                       "started": {"finished", "cancelled", "failed"}}
            check(stage in allowed.get(turns.get(turn), set()), "turn lifecycle")
            turns[turn] = stage
        elif kind == "model_attempt":
            state = item["state"]
            attempt = who, item.get("attempt_id")
            call = attempt, item.get("invocation")
            if state == "dispatch":
                check(attempt not in attempts, "duplicate dispatch")
                attempts[attempt] = state
            elif state in {"transport_started", "transport_returned", "transport_failed", "settled"}:
                check(attempts.get(attempt) == "dispatch", "attempt lifecycle")
                if state == "transport_started":
                    check(call not in calls, "duplicate transport")
                    calls.add(call)
                elif state == "settled":
                    check(not any(a == attempt for a, _ in calls), "settlement before transport closed")
                    attempts[attempt] = state
                    settled += 1
                    if item.get("usage") != "reported":
                        unknown.add("unreported usage")
                    else:
                        tokens += item["input_tokens"] + item["output_tokens"]
                        usd += item["reported_usd"]
                else:
                    check(call in calls, "unmatched transport result")
                    calls.discard(call)
            else:
                unknown.add("unsupported attempt event")
        elif kind == "communication":
            mid = item.get("message_id")
            recipients = item.get("recipients", [])
            check(mid and mid not in routes, "message identity")
            check(len(recipients) == len(set(recipients)), "duplicate recipient")
            if people:
                check(set(recipients) <= people, "unknown recipient")
            check(set(recipients) <= set(neighbors_for_agent(spec, item["round"], who)), "routing topology")
            routes[mid] = (who, sorted(recipients), item.get("text"))
        elif kind == "file_write" and item["scope"] == "shared":
            writes[item["path"]] = item.get("write_id"), item.get("sha256")
    if not turns or not attempts:
        unknown.add("missing turn or attempt traces")
    check(all(x in {"finished", "cancelled", "failed", "skipped"} for x in turns.values()), "unclosed turn")
    check(not calls and settled == len(attempts), "unsettled calls")
    check(not budget.get("tokens_reserved") and not budget.get("cost_reserved"), "reservation leak")
    if not budget or not metrics or budget.get("unknown_attempts"):
        unknown.add("incomplete accounting")
    elif "unreported usage" not in unknown:
        check(tokens == metrics["tokens"] == budget["tokens_used"], "token accounting")
        check(all(isclose(usd, value, abs_tol=1e-6) for value in (metrics["cost_usd"], budget["cost_usd"])),
              "cost accounting")
    for field, value in (("budget_tokens", budget.get("tokens_used")), ("budget_usd", budget.get("cost_usd"))):
        if config.get(field) and value is not None:
            check(value <= config[field] + 1e-8, field + " exceeded")
    events, final = {}, []
    for kind, actor, raw in db.execute("""SELECT kind,agent_id,payload_json FROM events WHERE run_id=?
                AND kind IN ('message','run_finished','prompt') ORDER BY seq""", (key,)):
        item = json.loads(raw)
        if kind == "prompt":
            for ref in item.get("message_inputs", {}):
                check(ref in events and actor in events[ref][1], "message exposure without prior route")
        elif kind == "message":
            if item.get("kind") == "disagreement" and not item.get("message_id"):
                continue
            mid = item.get("message_id")
            check(mid not in events, "duplicate message event")
            events[mid] = (item.get("sender"), sorted(item.get("recipients", [])), item.get("text"))
        else:
            final.append((item.get("status"), item.get("stop_reason")))
    check(final == [(status, stop)], "terminal event")
    check(events == routes, "route and event mismatch")
    if metrics:
        check(len(events) == metrics.get("message_volume"), "message count")
    for version in obs.get("artifact_versions", []):
        check(version.get("write_id") and writes.get(version["path"]) ==
              (version["write_id"], version.get("sha256")), "stale final artifact")
    review = obs.get("acceptance") or {}
    if review.get("accepted"):
        for gate in review.get("checks", []):
            check(gate.get("write_id") == writes.get(gate["path"], (None,))[0], "stale approval")
    success = metrics.get("task_success")
    if success:
        check(status == "completed" and obs.get("deliverable", {}).get("state") == "present", "false completion")
        for gate, flag in (("acceptance", "accepted"), ("decision", "accepted"),
                           ("contribution_report", "met"), ("objective_result", "passed")):
            if obs.get(gate) is not None:
                check(obs[gate].get(flag) is True, "success despite failed " + gate)
    return dict(id=key, agents=config["n_agents"], schedule=config["scheduling"], turns=len(turns),
                peak_calls=timing["peak_calls"], settled=settled, messages=len(routes),
                versions=len(obs.get("artifact_versions", [])), task_success=success, stop=stop,
                mechanics="fail" if errors else "incomplete" if unknown else "pass",
                violations=sorted(errors), incomplete=sorted(unknown))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        reports = [audit(db, key) for key in dict.fromkeys(args.ids)]
    print(json.dumps(reports, indent=2))
    sys.exit(int(any(r["mechanics"] != "pass" for r in reports)))
