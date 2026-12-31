"""Reconstruct scheduler occupancy and simultaneous HTTP model invocations from persisted traces."""
from collections import Counter, defaultdict
from datetime import datetime
import json
from statistics import median


def measure(db, run):
    row = db.execute("select config_json from runs where id=?", (run,)).fetchone()
    if not row:
        return None
    config = json.loads(row[0])
    slots = config.get("concurrency", 1)
    active, calls = {}, {}
    longest = None
    seconds, call_seconds = Counter(), Counter()
    models, agents = defaultdict(Counter), defaultdict(list)
    waits, closed = [], []
    overlaps = peak_turns = peak_calls = failed_calls = 0
    turns = {}
    previous = start = None
    for stamp, kind, payload in db.execute("""SELECT ts,kind,payload_json FROM traces
            WHERE run_id=? AND kind IN ('agent_turn','model_attempt') ORDER BY seq""", (run,)):
        p = json.loads(payload)
        now = datetime.fromisoformat(stamp)
        if previous:
            dt = (now-previous).total_seconds()
            seconds[len(active)] += dt
            call_seconds[len(calls)] += dt
        start = start or now
        previous = now
        actor = p.get("agent_id")
        if kind == "agent_turn":
            key = p.get("assignment_id", (actor, p.get("phase"), p.get("round")))
            if p["stage"] == "started":
                overlaps += int(actor in active.values())
                active[key] = actor
                peak_turns = max(peak_turns, len(active))
                waits.append(p.get("queue_ms") or 0)
                turn = dict(round=p["round"], phase=p.get("phase","main"), queue_ms=waits[-1],
                            start=round((now-start).total_seconds(), 3))
                agents[actor].append(turn)
                turns[key] = turn
            elif p["stage"] in ("finished", "failed", "cancelled") and key in active:
                del active[key]
                turns.pop(key)["end"] = round((now-start).total_seconds(), 3)
                closed.append(actor)
        else:
            key = actor, p.get("attempt_id"), p.get("invocation")
            # Strict generation dispatch wraps exactly one invocation. Exclude
            # token counting and the outer budget reservation on retrying routes.
            strict = p.get("reservation_kind") == "verified"
            state = p.get("state")
            if state == "transport_started" or (strict and state == "dispatch"):
                calls[key] = dict(agent=actor, model=p.get("model"), round=p.get("round"),
                                  start=stamp, limit=p.get("max_output_tokens"))
                peak_calls = max(peak_calls, len(calls))
            elif state in ("transport_returned", "transport_failed") or (strict and state == "settled"):
                failed_calls += int(state == "transport_failed" or bool(p.get("error")))
                call = calls.pop(key, None)
                if call:
                    elapsed = (now - datetime.fromisoformat(call["start"])).total_seconds()
                    if elapsed >= 0 and (longest is None or elapsed > longest["seconds"]):
                        longest = dict(**call, seconds=round(elapsed, 3))
            if state == "settled" and p.get("reported_model"):
                models[actor][p["reported_model"]] += 1
    total = sum(seconds.values())
    return dict(id=run, slots=slots, schedule=config.get("scheduling","rounds"), peak_turns=peak_turns,
                peak_calls=peak_calls, failed_calls=failed_calls, seconds=round(total, 3),
                occupancy=round(sum(k*v for k,v in seconds.items())/(slots*total), 4) if total and slots else None,
                seconds_by_active_calls={k: round(v, 2) for k,v in call_seconds.items()},
                seconds_by_active_turns={k: round(v, 2) for k,v in seconds.items()},
                max_turn_lead=config.get("max_turn_lead"),
                queue_includes_barrier=bool(config.get("context_policy", {}).get("final_barrier")),
                median_queue_ms=round(median(waits), 2) if waits else None, max_queue_ms=max(waits, default=0),
                same_agent_overlaps=overlaps, turns_completed=len(closed), turns_open=len(active),
                unmatched_transports=len(calls), open_calls=list(calls.values()), longest_call=longest,
                models=models, timeline=agents)
