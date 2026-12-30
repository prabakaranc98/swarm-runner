"""Observed work, separate from intentions. Never return raw prompts or model reasoning."""
from sqlite3 import Connection


def _summary(db: Connection, run: str, count: int):
    people = {f"a{i:03d}": {"id": f"a{i:03d}", "models": {}, "tools": {}, "calls": 0, "tokens": 0,
                            "messages": 0, "shared": 0, "private": 0, "failed": 0, "invalid": 0, "empty": 0} for i in range(count)}
    for who, kind, model, scope, success, n, tokens, invalid, empty in db.execute("""
        SELECT agent_id, kind, CASE WHEN kind='reply' THEN json_extract(payload_json,'$.model')
               WHEN kind='tool_call' THEN json_extract(payload_json,'$.tool') END,
               json_extract(payload_json,'$.scope'), json_extract(payload_json,'$.ok'),
               count(*), sum(json_extract(payload_json,'$.tokens')),
               sum(json_extract(payload_json,'$.parse')='invalid'),
               sum(json_extract(payload_json,'$.provider_text_empty'))
        FROM events WHERE run_id=? AND kind IN ('message','reply','file_write','tool_call')
        GROUP BY 1,2,3,4,5""", (run,)):
        if who not in people:
            continue
        person = people[who]
        if kind == "reply":
            person["calls"] += n
            person["tokens"] += tokens or 0
            person["invalid"] += invalid or 0
            person["empty"] += empty or 0
            person["models"][model or "unreported"] = n
        elif kind == "message":
            person["messages"] += n
        elif kind == "file_write" and scope in ("shared", "private"):
            person[scope] += n
        elif kind == "tool_call":
            tools = person["tools"]
            tools[model] = tools.get(model, 0) + n
            if success == 0:
                person["failed"] += n

    from swarm_lab.harness.communication_audit import communication_audit
    routes = {}
    totals, exposure = communication_audit(db, run, routes=routes)
    for identity in people:
        people[identity].update(exposure.get(identity, {}))

    from swarm_lab.harness.diagnostics import diagnose
    return totals, list(people.values()), routes, diagnose(db, run, totals, routes)


def participation(db: Connection, run: str, count: int, actor: str | None = None, before: int | None = None,
                  *, cached_summary=None):
    totals, people, _, diagnostics = (cached_summary or _summary)(db, run, count)
    # File content is an excerpt of the actual call at that revision, never the latest version.
    # Use trace order across simultaneous workers. Keep the projection and page bounded.
    args = [run, before if before is not None else 2**63 - 1]
    if actor:
        args.append(actor)
    query = """
        WITH log AS (
          SELECT seq,ts,kind,payload_json p,
                 coalesce(json_extract(payload_json,'$.agent_id'),json_extract(payload_json,'$.sender'),
                          json_extract(payload_json,'$.from_agent'),json_extract(payload_json,'$.caller')) who
          FROM traces WHERE run_id=? AND seq<? AND kind IN ('communication','handoff','meeting','tool_call')
        )
        SELECT seq,ts,who,kind,json_extract(p,'$.round') step,json_extract(p,'$.tool') tool,
               json_extract(p,'$.scope') scope,coalesce(json_extract(p,'$.result.verdict'),json_extract(p,'$.result.status')) verdict,json_extract(p,'$.ok') ok,
               coalesce(json_extract(p,'$.args.path'),json_extract(p,'$.result.path')) path,
               json_extract(p,'$.result.author') author,json_extract(p,'$.result.exit_code') code,
               json_extract(p,'$.result.source') source,json_array_length(p,'$.result.hits') hits,
               json_extract(p,'$.result.credits') credits,
               substr(coalesce(json_extract(p,'$.error'),json_extract(p,'$.text'),
                  json_extract(p,'$.args.command'),json_extract(p,'$.args.note'),json_extract(p,'$.args.evidence'),json_extract(p,'$.args.query'),
                  json_extract(p,'$.result.reference.title'),json_extract(p,'$.args.choice'),
                  json_extract(p,'$.args.content'),json_extract(p,'$.args.title'),
                  json_extract(p,'$.args.status'),json_extract(p,'$.to_agent'),''),1,900) excerpt,
               substr(json_extract(p,'$.result.stdout'),1,500) stdout,
               coalesce(json_extract(p,'$.to_agent'),json_extract(p,'$.result.to_agent'),
                        CASE WHEN json_array_length(p,'$.recipients')=1
                             THEN json_extract(p,'$.recipients[0]') END) target,
               json_array_length(p,'$.recipients') recipients,
               json_array_length(p,'$.uses') refs
        FROM log WHERE """ + ("who=?" if actor else """(kind!='tool_call' OR
           (json_extract(p,'$.scope')='shared' AND json_extract(p,'$.tool') IN
            ('fs_write','publish','work_update','cast_vote','peer_check')))""") + " ORDER BY seq DESC LIMIT 51"
    page = [dict(row) for row in db.execute(query, args)]
    return {"diagnostics": diagnostics, "communication": totals, "agents": people, "items": page[:50], "more": len(page) > 50}
