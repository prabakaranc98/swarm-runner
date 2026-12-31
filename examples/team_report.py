"""Render recorded teamwork metadata locally. No model text, prompt strings or dependencies."""

from html import escape


def outcome(row):
    goal = {True: "passed", False: "missed", None: "ungraded"}[row["success"]]
    return f"{escape(row['status'])} · {goal}"


def artifact(row):
    file = escape(row["path"])
    if not row["latest"]:
        return f"<li><b>{file}</b> · No versioned shared write recorded</li>"
    latest = row["latest"]
    citations = []
    for ref in latest["inputs"]:
        if "tool" in ref:
            source = ref.get("source")
            origin = (
                f" of {escape(source['path'])} by {escape(source['author'])} (write #{source['trace']})"
                if source
                else ""
            )
            citations.append(f"{escape(ref['tool'])} #{ref['trace']}" + origin)
        else:
            reads = ", ".join(f"{escape(r['tool'])} #{r['trace']}" for r in ref["cited_reads"])
            citations.append(
                f"{escape(ref['sender'])} via {escape(ref['channel'])}" + (f" ({reads})" if reads else "")
            )
    match = {
        True: "matched archived version",
        False: "different archived version",
        None: "no archived version check",
    }
    return (
        f"<li><b>{file}</b> · {escape(latest['author'])} in round {latest['round']} · "
        f"{row['writes']} writes · {len(row['peer_readers'])} peer readers · "
        f"{match[row['matches_recorded_version']]} · "
        f"{'task receipt' if row['completed_task'] else 'no matching task receipt'}"
        f"<br>Latest write cites {', '.join(citations) or 'no linked inputs'}</li>"
    )


def agent(identity, p):
    grant = p.get("plan_granted")
    plan = str(p.get("plans_saved", 0)) if grant else "—" if grant is False else "?"
    tools = " · ".join(f"{escape(k)} × {v}" for k, v in sorted(p["tool_calls"].items()))
    return f"""<tr><th>{escape(identity)}</th><td>{p.get("prompts_with_peer_input", 0)} / {p["prompts"]}</td>
    <td>{plan}</td><td>{p.get("task_updates", 0)}</td><td>{p.get("messages", 0)}</td>
    <td>{p.get("output_writes", 0)}</td><td>{p.get("failed_tools", 0)}</td><td>{tools or "—"}</td></tr>"""


def panel(row):
    roles = row["agents"]
    exposure = (row["goals"]["first_answered_system_prompt"] or {}).get("common_goal", {})
    goal = f"{exposure['exact']}/{exposure['expected']}" if exposure.get("expected") else "unavailable"
    files = row["outputs"]
    return f"""<details><summary><b>{escape(row["case"])}</b>
    <span>{outcome(row)}</span> · {sum(bool(f["writes"]) for f in files)}/{len(files)} outputs written</summary>
    <section><p>Exact goal in first answered system prompt · {goal} &nbsp; / &nbsp; {len(roles)} agents</p>
    <div><table><thead><tr><th>Agent</th><th>Peer prompts</th><th>Plans</th><th>Task edits</th>
    <th>Posts</th><th>Writes</th><th>Tool errors</th><th>Tool calls</th></tr></thead>
    <tbody>{"".join(agent(who, p) for who, p in sorted(roles.items()))}</tbody></table></div>
    <ul>{"".join(artifact(f) for f in files)}</ul></section></details>"""


def render(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row["study"], []).append(row)
    agents = [p for r in rows for p in r["agents"].values()]
    outputs = [f for r in rows for f in r["outputs"]]
    cards = [
        ("Runs", len(rows)),
        ("Agent slots", len(agents)),
        ("Posts", sum(p.get("messages", 0) for p in agents)),
        ("Outputs written", f"{sum(bool(f['writes']) for f in outputs)}/{len(outputs)}"),
        ("Rewritten", sum(f["writes"] > 1 for f in outputs)),
    ]
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Teamwork audit</title>
    <style>body{background:#f4f5f0;color:#143638;max-width:1120px;margin:auto;padding:3%;font:16px/1.55 system-ui}
    h1{font:clamp(30px,5vw,52px) Georgia;margin:0}h2{font-size:21px;margin:24px 0 8px}
    header{background:#103b3b;color:#fcfff9;padding:3%;border-radius:14px}p{max-width:90ch}
    article{display:flex;gap:18px;flex-wrap:wrap}article div{flex:1;min-width:100px;font-size:14px}
    strong{font-size:30px;display:block;color:#b1edcc}details{background:white;border:1px solid #d2dfd7;
    border-radius:10px;margin:7px 0}summary{padding:13px;cursor:pointer}summary b{display:inline-block;width:31%}
    summary span{color:#275782}section{padding:0 2%}section div{overflow:auto}table{width:100%;
    border-collapse:collapse;font-size:14px;text-align:left}td,th{padding:6px;border-top:1px solid #dce7df}
    th{white-space:nowrap}td:last-child{min-width:200px;color:#365b55}li{margin:10px 0;font-size:14px}
    @media(max-width:680px){summary b{width:90%}}</style><header>
    <h1>From shared goals to delivered work</h1>
    <p>Expand a run to see what each agent received, which tools it called and what reached the latest output.</p>
    <article>"""
        + "".join(f"<div><strong>{value}</strong>{key}</div>" for key, value in cards)
        + """</article></header>
    <p>Peer prompts count prompts with at least one identified peer message, including excerpts. Plans count saved private plans. A dash means no explicit grant and a question mark means unknown. Writes cover listed targets only.</p>
    <p>Run status and the original task grade are separate. Reading a version does not prove a review. A citation records declared use. Task receipts are optional in some studies.</p>"""
        + "".join(
            f"<h2>{escape(study.replace('_', ' ').capitalize())}</h2>" + "".join(panel(r) for r in cases)
            for study, cases in grouped.items()
        )
        + "</html>"
    )
