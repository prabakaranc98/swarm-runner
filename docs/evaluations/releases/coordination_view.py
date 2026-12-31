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
    return f"""<details class="run"><summary><span><b>{escape(row["case"])}</b><small>{escape(row["schedule"])} · seed {int(row['seed'])}</small></span>
<span>{escape(status)}<small>{row["seconds"]:.1f} seconds</small></span>
<span>{delivery}<small>{row["late"]} without a later prompt</small></span>
<span>{row["calls"]} calls<small>${row["cost"]:.3f} estimated</small></span></summary>
<section><small>{row["peak"]} peak calls · {row["occupancy"]:.1%} slot use · {row["overlap"]} same-agent overlaps</small>
{timeline(row)}
<p>{cited} · {row["skipped"]} batches stopped at the tool limit</p>{extra}
<p>Failed tools · {failures}</p><p>Saved outputs · {outputs or 'None'}</p></section></details>"""


def coordination_view(data):
    rows = data["coordination"]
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
    return """<style>.lane{display:grid;grid-template-columns:52px 1fr;align-items:center;margin:5px 0}
.lane div{position:relative;height:17px;background:#edf2ef;border-radius:3px}
.lane i{position:absolute;height:100%;background:#16786b;border-right:1px solid white}
.lane i:nth-child(even){background:#689d9b}.pair{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:18px 0}
.pair div{background:white;padding:16px;border-top:3px solid #15746a}.pair b{display:block;font:34px Georgia;margin-top:8px}
.pair p,.run p{font-size:14px;margin:10px 0}.run b{overflow-wrap:anywhere}
@media(max-width:600px){.pair{grid-template-columns:1fr}}</style>
<h2>Can teammates still respond?</h2>
<p>Three matched library pairs with five agents each. Both schedules reached five simultaneous model calls. Independent teams can advance while peers are still working. One hit the budget and another had one agent working alone for the final 97 seconds.</p>
<div class="pair">""" + "".join(summary) + """</div>
<p>Open a run to compare agent timelines. Each bar spans one turn, including model and tool time. Message counts refer to individual recipients. A message appearing in a prompt does not prove it changed the decision.</p>
<p>The market retries finished even when a tool batch reached its limit. The task check tests ledger structure. A recorded agreement still needs evidence of fulfillment. Both session selection teams reached the optimal 27 points.</p>""" + "".join(blocks)
