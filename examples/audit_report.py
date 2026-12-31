"""Render a local HTML report from saved SDK runs, with no network or model calls."""
import argparse
from contextlib import closing
from html import escape
import json
from pathlib import Path
import sqlite3

from swarm_lab.sdk import audit_messages


STYLE = """
*{box-sizing:border-box} body{background:#f6f5ef;color:#162e36;margin:auto;padding:38px 18px 80px;
max-width:1030px;font:16px/1.55 system-ui} h1{font:normal clamp(32px,5vw,52px)/1.06 Georgia;margin:12px 0}
h2{margin:24px 0 8px;font-size:19px}small,code{font:13px/1.6 ui-monospace,monospace;overflow-wrap:anywhere}
small{letter-spacing:.05em} header{padding:18px 0 30px;border-top:5px solid #146858}
details{border:1px solid #ccd5d0;border-radius:10px;background:white;margin:12px 0;overflow:hidden}
summary{cursor:pointer;padding:18px;display:grid;grid-template-columns:1fr 1fr auto;gap:12px;align-items:center}
summary:hover,summary:focus-visible{background:#f0f8f3}summary b:before{content:"＋ ";color:#13705c}
details[open] summary b:before{content:"− "} details[open] summary{border-bottom:1px solid #ccd5d0}
section{padding:0 20px 20px;overflow-wrap:anywhere} pre{background:#eef4f3;white-space:pre-wrap;
overflow-wrap:anywhere;padding:18px;border-radius:6px;font:14px/1.55 ui-monospace,monospace}
.ok{color:#146858}.fail{color:#a03d22} li{padding:5px 0}p{max-width:78ch} .facts{color:#456068}
@media(max-width:690px){summary{grid-template-columns:1fr;gap:5px}section{padding:0 12px 12px}}
"""


def passed(db, key):
    row = db.execute("SELECT status,metrics_json FROM runs WHERE id=?", (key,)).fetchone()
    return row[0] == "completed" and json.loads(row[1] or "{}").get("task_success") is True


def render(db, folder, row):
    key, state, reason, config, usage = row
    cfg = json.loads(config)
    budget = json.loads(usage or "{}")
    report = audit_messages(key, directory=folder)
    totals = report["totals"]
    successful = passed(db, key)
    heading = "Validated" if successful else ("Goal unmet" if state == "completed" else (reason or state).replace("_", " "))
    models = db.execute("""SELECT json_extract(payload_json,'$.model'), count(*) FROM traces
        WHERE run_id=? AND kind='model_attempt' AND json_extract(payload_json,'$.state')='settled'
        GROUP BY 1 ORDER BY 1""", (key,)).fetchall()
    usage_line = ", ".join(f"{model} × {count}" for model, count in models)
    writer = cfg.get("final_writer")
    writer_started = False
    rounds_finished = 0
    events = db.execute("""SELECT seq,kind,agent_id,payload_json FROM events WHERE run_id=?
                           AND kind IN ('message','agent_turn','round_started','round_ended','prompt') ORDER BY seq""", (key,))
    history = []
    checks, shown, opened = {}, set(), set()
    prompts = {}
    for seq, kind, actor, raw in events:
        event = json.loads(raw)
        if kind == "prompt":
            tick = event["round"]
            prompts.setdefault(actor, [0] * cfg["rounds"])
            if 1 <= tick <= cfg["rounds"]:
                prompts[actor][tick - 1] += 1
            if actor in checks:
                if actor not in shown and event.get("project_inputs", {}).get("critique"):
                    shown.add(actor)
                    history.append(f"<li>#{seq} · {escape(actor)} received the check in a prompt</li>")
                for page in event.get("shared_pages", []):
                    job = checks[actor]
                    version = page["write_id"]
                    if page["path"] == job["path"] and (actor, version) not in opened:
                        opened.add((actor, version))
                        stage = "assigned draft" if version == job["write_id"] else "revision"
                        history.append(f"<li>#{seq} · {escape(actor)} saw a page of the {stage}</li>")
        elif kind == "round_started" and "critique_assignments" in event:
            checks = event["critique_assignments"]
            for reader, job in checks.items():
                line = f"#{seq} · {reader} assigned to check {job['path']} by {job['author']}"
                history.append(f"<li>{escape(line)}</li>")
        elif kind == "round_started" and event.get("response_batches"):
            owners = event["response_batches"]["authors"]
            history.append(f"<li>Response round · priority authors · {escape(', '.join(owners)) or 'none pending'}</li>")
        elif kind == "round_ended":
            rounds_finished += 1
            history.append(f"<li><b>Round {event['round']} finished</b></li>")
        elif kind == "agent_turn" and event.get("round") == cfg["rounds"] and event.get("stage") in ("started","finished","failed"):
            if writer and actor == writer and event["stage"] == "started":
                writer_started = True
            history.append(f"<li>#{seq} · {escape(actor)} {escape(event['stage'])}</li>")
        elif kind == "message":
            route = report["messages"].get(event.get("message_id"))
            if not route:
                continue
            line = f"#{seq} · {actor} → {', '.join(event['recipients'])} · shown to {route['prompt_ids']}/{route['addressed']}"
            if route["no_later_prompt"]:
                line += f" · no later prompt for {route['no_later_prompt']}"
            if issue := route.get("change"):
                line += f" · {issue['path']} v{issue['version']} · {issue['state']}"
                if issue.get("first_full_prompt"):
                    line += f" · full prompt {issue['first_full_prompt']}"
                if issue.get("first_full_reply"):
                    line += f" · reply {issue['first_full_reply']}"
                if issue.get("deferred_prompts"):
                    line += f" · deferred reminders {issue['deferred_prompts']}"
            for w in route.get("writes", ()):
                line += f" · cited by {w['author']} in {w['path']} v{w['version']} (trace #{w['trace']})"
            history.append(f"<li>{escape(line)}</li>")
    schedule = "Authors first in final round" if cfg["context_policy"].get("response_round") else "Parallel rounds"
    if cfg["context_policy"].get("peer_critique"):
        schedule = "Project board and independent draft checks"
    if writer:
        schedule = f"Final writer {writer} " + ("started" if writer_started else "never reached")
    conditions = [
        f"{rounds_finished} of {cfg['rounds']} rounds finished",
        "Tracked requests" if cfg["context_policy"].get("track_changes") else "Ordinary messages",
        schedule,
    ]
    activity = "".join(f"<li>{escape(actor)} · {' / '.join(map(str, values))}</li>"
                       for actor, values in sorted(prompts.items()))
    files = []
    for seq, raw in db.execute("""SELECT seq,payload_json FROM traces WHERE run_id=? AND kind='tool_call'
                  AND json_extract(payload_json,'$.tool')='fs_write' AND json_extract(payload_json,'$.ok')=1
                  AND json_extract(payload_json,'$.scope')='shared' ORDER BY seq""", (key,)):
        data = json.loads(raw)
        args = data.get("args") or {}
        if args.get("path") != "order.json":
            continue
        text = args.get("content") or ""
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except (ValueError, TypeError):
            text = str(text)
        files.append(f'<p>{escape(data["agent_id"])} · shared write {len(files)+1} · trace #{seq}</p><pre>{escape(text)}</pre>')
    return f"""<details {'open' if successful and len(files) > 1 else ''}>
<summary><b>{escape(key[:8])} · <span class="{'ok' if successful else 'fail'}">{escape(heading)}</span></b>
<span>{escape(schedule)}<br>{totals['messages']} messages · {len(files)} shared writes</span>
<code>{budget.get('tokens_used', 0):,} tokens · ${budget.get('cost_usd', 0):.5f}</code></summary>
<section><p>{escape(' / '.join(conditions))}</p><p>Settled calls · {escape(usage_line) or 'none recorded'}</p><code>{escape(key)}</code>
<h2>Shared order history</h2>{''.join(files) or '<p>No saved order.</p>'}
<h2>Prompts per agent by round</h2><ul>{activity}</ul>
<h2>Messages and review history</h2><ol>{''.join(history)}</ol></section></details>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab"))
    parser.add_argument("--output", type=Path, default=Path("procurement-audit.html"))
    args = parser.parse_args()
    with closing(sqlite3.connect((args.directory / "runs.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""SELECT id,status,stop_reason,config_json,budget_json FROM runs
             WHERE json_extract(config_json,'$.experiment') IN ('market_order','response_order') AND finished_at IS NOT NULL
             ORDER BY created_at DESC""").fetchall()
        if not rows:
            raise SystemExit("No finished market_order runs in this directory")
        cards = "".join(render(db, args.directory, row) for row in rows)
        validated = sum(passed(db, row[0]) for row in rows)
    cost = sum(json.loads(r[4] or "{}").get("cost_usd", 0) for r in rows)
    args.output.write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Swarm Lab · Procurement audit</title><style>{STYLE}</style></head><body>
<header><small>SWARM LAB / PROCUREMENT</small><h1>Did the team reconcile both updates?</h1>
<p>One writer needs the attendance and freight specialists to place the cheapest order.
For 126 units the correct choice is 16 oak crates at $192 delivered. Ash costs $204 and elm costs $211.</p>
<b>{validated} of {len(rows)} validated · ${cost:.5f} estimated model cost</b></header>
<p class="facts">Expand a run to inspect model-written orders and message receipts. A cited revision shows changed bytes.
The grader checks decision fields and a minimum explanation length. It cannot certify the reasoning.
Private prompts and message text are omitted. A scheduled final writer may never start if the run ends early.</p>
{cards}</body></html>""", encoding="utf-8")
    print(args.output, len(rows), "runs")


if __name__ == "__main__":
    main()
