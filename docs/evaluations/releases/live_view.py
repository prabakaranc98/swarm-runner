"""Optional panel for the local paired-decision evidence. No live provider access."""
from html import escape


def params(candidate):
    if candidate is None:
        return "Missing"
    return escape(", ".join(f"{k}={', '.join(v) if isinstance(v, list) else v}" for k,v in candidate.items()))


def live_view(data):
    sections = []
    labels = {"decisions": "288 tokens · array", "delivery": "576 tokens · array", "direct": "576 tokens · single action"}
    for name, group in data["conditions"].items():
        trials = group["trials"]
        n = sum(len(row["activity"]) for row in trials)
        pct = group["first"] * 100 / n
        parts = [f"""<details class="condition"><summary><span><b>{labels[name]}</b><small>{group['calls']} calls</small></span>
<span>{group['first']} / {n}<small>First attempt</small><span class="bar"><i style="width:{pct:.1f}%"></i></span></span>
<span>{group['valid']} / {n}<small>Final files</small></span><span>${group['usd']:.4f}<small>Estimated</small></span></summary>
<section>"""]
        for t in trials:
            study = {"dispatch_search":"Scheduling", "fuel_economy":"Auto MPG"}[t["study"]]
            arm = {"runner":"Swarm Runner", "langgraph":"LangGraph"}[t["arm"]]
            objective = t["candidate_objective"]
            calibration = ""
            if "coverage" in t["winner"]:
                calibration = f" · {t['winner']['coverage']:.1%} coverage"
            parts.append(f"""<h3>{study} · {arm}</h3>
<p>Held-out score <b>{objective['value']}</b> vs {objective['baseline']} baseline{calibration}.
Lower is better. Selected {escape(t['selected'])}.</p>
<small>{t['trial_families']} measured families → {t['submitted_families']} submitted ·
{t['output_limits']} replies at cap · {t['closers']} delimiter errors</small>""")
            for item in t["activity"]:
                who = item["actor"]
                status = "First attempt" if who in t["first"] else "Recovered" if who in t["delivered"] else "Missing"
                measured = item["measured"]
                metric = measured.get("training_cost", measured.get("validation_objective"))
                parts.append(f"""<div class="decision"><b>{escape(who)}<small>{status}</small></b>
<div><small>Measured · {metric}</small>{params(measured['params'])}</div>
<div><small>Submitted · {item['attempts']} attempt(s)</small>{params(item['final'])}</div></div>""")
        parts.append("</section></details>")
        sections.append("".join(parts))
    return f"""<h2>Live Sonnet decisions</h2>
<p>{escape(data['model'])} · {sum(g["calls"] for g in data["conditions"].values())} calls ·
${data['estimated_usd']:.4f} estimated. Four five-agent teams, two tasks and two execution loops.
Open a row to compare each agent’s measurement with its submitted file.</p>
{''.join(sections)}
<p>Only the first condition includes measurement calls. The others reuse the same evidence boards.
Array conditions permit one retry. The single-action condition gets one attempt.
These component trials are separate from the historical runs below.</p>"""
