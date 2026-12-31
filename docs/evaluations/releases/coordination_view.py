"""Render saved operator summaries. No access to databases, private prompts or file bodies."""
from html import escape
from statistics import median


def timeline(row):
    seconds = max(.01, row["seconds"])
    lines = []
    for actor, turns in sorted(row["timeline"].items()):
        bars = []
        for turn in turns:
            start = turn["start"]
            end = turn.get("end", seconds)
            title = f'Turn {int(turn["round"])} · {start:.1f} to {end:.1f} seconds · {turn["queue_ms"]:.1f} ms queued'
            bars.append(f'<i title="{title}" style="left:{100*start/seconds:.4f}%;width:{100*(end-start)/seconds:.4f}%"></i>')
        lines.append(f'<div class="lane"><code>{escape(actor)}</code><div>{"".join(bars)}</div></div>')
    return "".join(lines)


def case(row):
    status = ("Task passed" if row["goal"] else "Goal unmet") if row["status"] == "completed" else row["status"].replace("_"," ")
    delivery = (f'{row["shown"]} / {row["addressed"]} in full' if row["shown"] is not None
                else f'{row["addressed"]} addressed')
    cited = (f'{row["cited"]} linked to shared writes' if row["cited"] is not None
             else 'Full message receipts unavailable')
    outputs = " · ".join(f'{escape(f["path"])} by {escape(f["author"])} ({f["size"]:,} bytes)' for f in row["outputs"])
    failures = " · ".join(f"{escape(k)} × {int(v)}" for k,v in row["failures"].items()) or "None"
    extra = ""
    if row["measured"]:
        extra = f'<p>{row["measured"]} measurements · {row["repeated"]} repeats · {row["prompt_rows"]} rows shown · {row["peer_rows"]} from peers</p>'
    if "by_round" in row:
        status = "Checks passed" if row["goal"] and row["status"] == "completed" else status
        lines = [f'Turn {int(k)} · {v["late"]} of {v["addressed"]} late' for k,v in row["by_round"].items()]
        extra += "<p>" + " / ".join(lines) + "</p>"
        if row.get("tasks"):
            tasks = row["tasks"]
            extra += (f'<p>{tasks.get("done",0)} completed tasks · {sum(tasks.values()) - tasks.get("done",0)} open or claimed'
                      f' · {row["current_receipts"]} receipts matching displayed versions · {row["paced"]} paced turns</p>')
        if trade := row.get("settlement"):
            extra += (f'<p>{trade["attestations"]} valid attestations · {trade["reciprocal"]} reciprocal pairs'
                      f' · {trade["recorded"]} recorded in the ledger</p>')
        if score := row.get("objective"):
            extra += f'<p>{escape(score["name"])} · {score["value"]} vs {score["baseline"]} baseline</p>'
        if row["measured"]:
            extra += f'<p>{row["settings"]} distinct settings · {row["families"]} families</p>'
    return f"""<details class="run"><summary><span><b>{escape(row["case"])}</b><small>{escape(row["schedule"])} · seed {int(row['seed'])}</small></span>
<span>{escape(status)}<small>{row["seconds"]:.1f} seconds</small></span>
<span>{delivery}<small>{row["late"]} without a later prompt</small></span>
<span>{row["calls"]} calls<small>${row["cost"]:.3f} estimated</small></span></summary>
<section><small>{row["peak"]} peak calls · {row["occupancy"]:.1%} slot use · {row["overlap"]} same-agent overlaps</small>
{timeline(row)}
<p>{cited} · {row["skipped"]} batches stopped at the tool limit</p>{extra}
<p>Tool and reply failures · {failures}</p><p>Saved outputs · {outputs or 'None'}</p></section></details>"""


def coordination_view(data):
    rows = data["coordination"]
    if rows and all("by_round" in r for r in rows):
        return closing_view(rows)
    pairs = [row for row in rows if row["study"] == "accessibility_walk"]
    summary = []
    for schedule in sorted({row["schedule"] for row in pairs}):
        arm = [row for row in pairs if row["schedule"] == schedule]
        completed = [r for r in arm if r["status"] == "completed"]
        summary.append(f"""<div><strong>{escape(schedule.capitalize())}</strong>
        <b>{len(completed)} of {len(arm)}</b> finished
        <p>{sum(r["late"] for r in arm)} of {sum(r["addressed"] for r in arm)} deliveries had no later prompt.
        Median time across starts was {median(r["seconds"] for r in arm):.1f} seconds, including budget stops.</p></div>""")
    groups = {}
    for row in rows:
        groups.setdefault(row["study"], []).append(row)
    blocks = []
    for name, runs in groups.items():
        blocks.append(f'<h3>{escape(name.replace("_"," ").capitalize())}</h3>')
        blocks.extend(case(row) for row in sorted(runs, key=lambda r:(r["seed"],r["schedule"])))
    return STYLES + """
<h2>Can teammates still respond?</h2>
<p>Three matched library pairs with five agents each. Both schedules reached five simultaneous model calls. Independent teams can advance while peers are still working. One hit the budget and another had one agent working alone for the final 97 seconds.</p>
<div class="pair">""" + "".join(summary) + """</div>
<p>Open a run to compare agent timelines. Each bar spans one turn, including model and tool time. Message counts refer to individual recipients. A message appearing in a prompt does not prove it changed the decision.</p>
<p>The market retries finished even when a tool batch reached its limit. The task check tests ledger structure. A recorded agreement still needs evidence of fulfillment. Both session selection teams reached the optimal 27 points.</p>""" + "".join(blocks)


STYLES = """<style>.lane{display:grid;grid-template-columns:52px 1fr;align-items:center;margin:5px 0}
.lane div{position:relative;height:17px;background:#edf2ef;border-radius:3px}
.lane i{position:absolute;height:100%;background:#16786b;border-right:1px solid white}
.lane i:nth-child(even){background:#689d9b}.pair{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:18px 0}
.pair div{background:white;padding:16px;border-top:3px solid #15746a}.pair b{display:block;font:34px Georgia;margin-top:8px}
.pair p,.run p{font-size:14px;margin:10px 0}.run b{overflow-wrap:anywhere}
@media(max-width:600px){.pair{grid-template-columns:1fr}}</style>"""


def closing_view(rows):
    panels = []
    groups = {}
    for row in rows:
        groups.setdefault(row["study"], []).append(row)
    for enabled in (False, True):
        arm = [r for r in rows if r["schedule"] == "independent" and r["final_barrier"] == enabled]
        if not arm:
            continue
        title = "Shared final turn" if enabled else "Independent control"
        lines = []
        for last, label in [(False, "Earlier turns"), (True, "Final turn")]:
            deliveries = [d for r in arm for k,d in r["by_round"].items()
                          if (int(k) == r["planned_turns"]) == last]
            late = sum(d["late"] for d in deliveries)
            total = sum(d["addressed"] for d in deliveries)
            lines.append(f'<p>{label} · {late} of {total} late</p>'
                         f'<div class="late"><i style="width:{100*late/max(total,1):.1f}%"></i></div>')
        panels.append(f'<div><strong>{title}</strong><b>{sum(r["status"]=="completed" for r in arm)} of {len(arm)} finished</b>'
                      f'{sum(r["calls"] for r in arm)} calls · ${sum(r["cost"] for r in arm):.2f} estimated'
                      + "".join(lines) + "</div>")
    compare = ""
    if panels:
        compare = """<h2>When did messages arrive too late?</h2>
<p>Amber shows the share of addressed deliveries with no later prompt for that recipient.
The shared final turn also has a reply limit. Both changes were tested together.
A prompt gives the recipient an opportunity to respond. It cannot prove they used the evidence.</p>
<div class="pair">""" + "".join(panels) + "</div>"
    blocks = []
    for name, runs in groups.items():
        blocks.append(f'<h3>{escape(name.replace("_"," ").capitalize())}</h3>')
        blocks.extend(case(row) for row in sorted(runs, key=lambda r:(r["seed"],r["case"])))
    return STYLES + """<style>.late{height:8px;background:#e4ebe8;padding:0!important;border:none!important}
.late i{display:block;background:#bd5824;height:100%}</style>""" + compare + """
<p>Expand each run to see timing, receipts and saved outputs. Timelines start at each run's first event.
Queue time can include waiting for peers. Check the final file and open tasks even when a run passes.</p>""" + "".join(blocks)
