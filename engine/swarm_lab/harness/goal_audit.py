"""Count exact brief exposure and observable planning. No claims about comprehension."""
from collections import Counter
import json


def goal_audit(db, run, config, goal):
    first, active, attempted = {}, {}, set()
    prompted = set()
    unlinked = False
    writers, planners, speakers = set(), set(), set()
    first_write = None
    before_write, outcomes = Counter(), Counter()
    shared = config.get("shared_brief")
    goals = config.get("agent_goals") or {}
    saved = {row[0] for row in db.execute("""SELECT json_extract(payload_json,'$.action_id')
        FROM traces WHERE run_id=? AND kind='tool_call' AND json_extract(payload_json,'$.tool')='plan_update'
        AND json_extract(payload_json,'$.ok')=1 AND json_extract(payload_json,'$.result.status')='current'""",
        (run,)) if row[0]}
    for seq, who, kind, raw in db.execute("""SELECT seq,agent_id,kind,payload_json FROM events
            WHERE run_id=? AND kind IN ('prompt','reply','message','file_write','tool_call','agent_turn')
            ORDER BY seq""", (run,)):
        p = json.loads(raw)
        who = who or p.get("agent_id")
        if not who:
            continue
        key = who, p.get("turn_id")
        if kind == "prompt" and key[1]:
            if p.get("pending_contribution"):
                prompted.add(who)
            text = "\n".join(m.get("content", "") for m in p.get("messages", []) if m.get("role") == "system")
            active[key] = {name: expected in text for name, expected in (
                ("common_goal", goal), ("shared_brief", shared), ("individual_goal", goals.get(who))
            ) if expected}
        elif kind == "reply":
            if key in active:
                first.setdefault(who, active.pop(key))
            else:
                unlinked = True
        elif kind == "message":
            speakers.add(who)
            if first_write is None:
                before_write["messages"] += 1
        elif kind == "agent_turn" and p.get("stage") == "finished":
            outcomes[p.get("outcome") or "unknown"] += 1
        elif kind == "tool_call" and p.get("tool") == "plan_update":
            attempted.add(who)
            if p.get("ok") and p.get("action_id") in saved:
                planners.add(who)
                if first_write is None:
                    before_write["plan_updates"] += 1
        elif kind == "file_write" and p.get("scope") == "shared":
            first_write = first_write or seq
            writers.add(who)
    return dict(
        team_size=config.get("n_agents"), agents_with_answered_prompt=None if unlinked else len(first),
        first_answered_system_prompt=None if unlinked else {name: dict(expected=sum(name in row for row in first.values()),
                                                exact=sum(bool(row.get(name)) for row in first.values()))
                                      for name in ("common_goal", "shared_brief", "individual_goal")},
        agents_with_plan_attempt=len(attempted), agents_with_plan_saved=len(planners),
        speakers=len(speakers), shared_writers=len(writers), turn_outcomes=dict(outcomes),
        agents_shown_pending_contribution=len(prompted),
        before_first_shared_write=dict(messages=before_write["messages"], plan_updates=before_write["plan_updates"])
        if first_write else None,
    )
