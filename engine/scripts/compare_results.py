"""Compare saved live decisions against independent baselines, offline. Never executes a submission."""
import argparse
from collections import Counter
from contextlib import closing
from fractions import Fraction
from html import escape
from itertools import product
import json
from math import ceil
from pathlib import Path
import random
import sqlite3
from statistics import mean, median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.experiments import discovery, mpg
from swarm_lab.harness.parallel import measure


def jobs(split, case):
    rng = random.Random(f"dispatch-v1/{split}/{case}")
    return [(rng.randint(1, 16), rng.randint(1, 9)) for _ in range(10)]


def cost(ordered):
    clock = total = 0
    for duration, weight in ordered:
        clock += duration
        total += weight * clock
    return total


def schedule_metrics(split, priority):
    costs = [cost(sorted(jobs(split, case), key=priority)) for case in range(12)]
    return {"objective": round(mean(costs), 3), "cases": costs}


def linear(pair):
    a, b = pair
    return lambda job: a * job[0] + b * job[1]


def dispatch_references(split):
    # Same stable tie-break as the study. Never select parameters on the held-out jobs.
    grid = product(range(-8, 9), repeat=2)
    pair = min(grid, key=lambda p: (discovery.score(*p, "validation"), p))
    rules = [
        ("Arrival order", linear((0, 0))),
        ("Shortest job first", linear((1, 0))),
        ("Highest weight first", linear((0, -1))),
        (f"289-pair validation search {pair}", linear(pair)),
        ("Exact WSPT", lambda j: Fraction(*j)),
    ]
    return [{"name": name, **schedule_metrics(split, priority)} for name, priority in rules]


def mpg_grid():
    for fs, ridge, radius in product(
        (("weight",), ("weight", "year"), ("horsepower", "weight", "year"), tuple(sorted(mpg.FEATURES))),
        (0.1, 1, 10), (5, 7, 9, 11),
    ):
        yield fs, ridge, radius


def choose_grid():
    return min(mpg_grid(), key=lambda m: (mpg.score(*m, "validation")["objective"], m))


def constant_mpg():
    train = [r["mpg"] for r in mpg.rows("train")]
    center = median(train)
    radius = sorted(abs(y - center) for y in train)[ceil(.9 * len(train)) - 1]
    test = mpg.rows("test")
    errors = [abs(r["mpg"] - center) for r in test]
    yearly = [mean(abs(r["mpg"] - center) for r in test if r["year"] == year)
              for year in sorted({r["year"] for r in test})]
    interval = 2 * radius + 20 * mean(max(0, e - radius) for e in errors)
    return dict(name="Training median", center=center, radius=radius, mae=round(mean(errors), 5),
                coverage=round(mean(e <= radius for e in errors), 5), interval_score=round(interval, 4),
                objective=round(max(yearly) + .1 * interval, 5))


def ridge_result(name, cfg):
    features, ridge, radius = cfg
    return dict(name=name, features=list(features), ridge=ridge, radius=radius,
                validation=mpg.score(*cfg, "validation")["objective"], **mpg.score(*cfg, "test"))


def mpg_references():
    selected = choose_grid()
    return [constant_mpg(), ridge_result("Weight + year", (("weight", "year"), 1, 7)),
            ridge_result("48-model validation search", selected)]


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def activity(db, key, study):
    tool = "audit_strategy" if study == "dispatch_search" else "fit_mpg"
    measured = []
    for raw, in db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'
           AND json_extract(payload_json,'$.tool')=? AND json_extract(payload_json,'$.ok')=1""", (key, tool)):
        args = json.loads(raw)["args"]
        measured.append(discovery.weights(args) if tool == "audit_strategy" else mpg.spec(args))
    messages = db.execute("SELECT count(*) FROM events WHERE run_id=? AND kind='message'", (key,)).fetchone()[0]
    return dict(measurements=len(measured), distinct=len(set(measured)), messages=messages,
                tested=[dict(parameters=p, times=count) for p, count in Counter(measured).most_common()])


def saved_result(db, key):
    record = db.execute("""SELECT status,stop_reason,config_json,budget_json,payload_json FROM runs
        LEFT JOIN teamwork_artifacts ON run_id=id WHERE id=? AND finished_at IS NOT NULL""", (key,)).fetchone()
    verify(record is not None, f"Unknown or unfinished run {key}")
    state, stop, raw, budget, artifact = record
    cfg, money, data = map(json.loads, (raw, budget or "{}", artifact or "{}"))
    study = cfg["experiment"]
    verify(study in ("dispatch_search", "fuel_economy") and cfg["provider"] != "mock", "Expected a live benchmark")
    timing = measure(db, key)
    calls = Counter()
    for by_model in timing["models"].values():
        calls.update(by_model)
    result = dict(id=key, study=study, seed=cfg["seed"], agents=cfg["n_agents"],
                  name=f"{cfg['n_agents']} agents", status=state, stop=stop, seconds=timing["seconds"],
                  peak=timing["peak_calls"], calls=dict(calls), tokens=money.get("tokens_used"),
                  usd=money.get("cost_usd"), objective=None)
    result.update(activity(db, key, study))
    if study == "dispatch_search":
        policies = data.get("policies", [])
        result["submissions"] = len(policies)
        if policies:
            trial = data["policy_trial"]
            split = f"heldout/{cfg['seed']}"
            winner = min(policies, key=lambda p: (discovery.score(*discovery.weights(p), "validation"), p["agent"]))
            pair = discovery.weights(winner)
            scores = schedule_metrics(split, linear(pair))
            verify(trial["agent"] == winner["agent"] and trial["split"] == split and
                   tuple(trial["weights"]) == pair and trial["candidate_cost"] == scores["objective"],
                   f"Dispatch replay mismatch for {key}")
            result.update(agent=winner["agent"], weights=list(pair), **scores)
    else:
        models = data.get("regression_models", [])
        result["submissions"] = len(models)
        if models:
            winner = min(models, key=lambda m: (mpg.score(*mpg.spec(m), "validation")["objective"], m["agent"]))
            scores = ridge_result(result["name"], mpg.spec(winner))
            original = data["regression_test"]
            verify(winner["agent"] == original["agent"] and
                   all(scores[k] == original[k] for k in ("mae", "coverage", "objective", "interval_score")),
                   f"MPG replay mismatch for {key}")
            result.update(agent=winner["agent"], **scores)
    return result


def compare(db, ids, labels=None):
    groups = {}
    for key in dict.fromkeys(ids):
        row = saved_result(db, key)
        if labels and key in labels:
            row["name"] += " · " + labels[key]
        split = f"heldout/{row['seed']}" if row["study"] == "dispatch_search" else "1981–82"
        groups.setdefault((row["study"], split), []).append(row)
    report = []
    for (study, split), rows in groups.items():
        refs = dispatch_references(split) if study == "dispatch_search" else mpg_references()
        for row in rows:
            if row["objective"] is not None:
                row["delta_vs_reference"] = {ref["name"]: round(row["objective"] - ref["objective"], 5)
                                              for ref in refs}
        report.append(dict(study=study, split=split, references=refs, trials=rows))
    return report


def render(report):
    blocks = []
    for group in report:
        dispatch = group["study"] == "dispatch_search"
        rows = group["trials"] + group["references"]
        scale = max(row["objective"] or 0 for row in rows) or 1
        entries = []
        for row in rows:
            is_trial = "id" in row
            outcome = row["objective"]
            label = escape(row["name"])
            width = (outcome or 0) * 100 / scale
            value = f"{outcome:,.3f}" if outcome is not None else "No score"
            if is_trial:
                label += f" · {row['submissions']} submitted"
            facts = []
            if "features" in row:
                facts.append(f"{', '.join(row['features'])} · ridge {row['ridge']} · radius {row['radius']}")
            if "weights" in row:
                facts.append(f"weights {row['weights']}")
            if "mae" in row:
                facts.append(f"MAE {row['mae']:.3f} · coverage {row['coverage']:.1%}")
            if is_trial:
                facts.append(f"{row['status']} / {row['stop']} · {row['seconds']:.1f}s · peak {row['peak']} calls")
                if row["usd"] is not None:
                    facts.append(f"${row['usd']:.5f} estimated")
            more = ""
            if is_trial:
                model_line = ", ".join(f"{k} × {v}" for k,v in row["calls"].items())
                more = (f"<details><summary>Evidence · {escape(row['id'][:8])}</summary>"
                        f"<code>{escape(row['id'])}</code><p>{escape(model_line)}</p>"
                        f"<p>{row['distinct']} distinct inputs in {row['measurements']} measurements"
                        f" · {row['messages']} messages</p>")
                for ref, diff in row.get("delta_vs_reference", {}).items():
                    more += f"<div>{escape(ref)} · {diff:+,.5f}</div>"
                more += "</details>"
            entries.append(f"""<article class="{'trial' if is_trial else 'ref'}">
<div class="row"><b>{label}</b><strong>{value}</strong></div>
<div class="rail"><div style="width:{width:.5f}%"></div></div>
<small>{escape(" · ".join(facts))}</small>{more}</article>""")
        title = "Job scheduling" if dispatch else "Fuel economy"
        metric = ("Mean weighted completion cost on 12 hidden job sets." if dispatch else
                  "Worst yearly MAE plus 10% of the interval score on 60 later cars. Target coverage 90%.")
        blocks.append(f"""<section><h2>{title}</h2><p>{escape(group['split'])} · {metric}</p>
{''.join(entries)}</section>""")
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Swarm Lab · Algorithm comparison</title><style>
*{box-sizing:border-box}body{max-width:1160px;margin:auto;padding:32px 18px;background:#f3f2eb;color:#183630;
font:16px/1.48 system-ui;overflow-wrap:anywhere}header{border-top:5px solid #127862;padding:20px 0 12px}
h1,h2{font:normal clamp(32px,5vw,52px)/1.12 Georgia;margin:14px 0}h2{font-size:29px}
main{display:grid;gap:22px;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))}
section{min-width:0;background:white;border-radius:12px;padding:18px}article{padding:15px 0;border-top:1px solid #ddd}
.row{display:flex;justify-content:space-between;gap:10px}strong{font-variant-numeric:tabular-nums}
.rail{background:#eee;margin:8px 0}.rail div{height:9px;background:#9b662c}.trial .rail div{background:#10765e}
small,details{font-size:14px}summary{cursor:pointer;color:#136c58;padding:6px 0}
code{font-size:12px}</style><body><header><small>SWARM LAB / SAVED RUNS</small>
<h1>Do larger teams find better solutions?</h1><p>Lower scores win. Green bars show validation-selected agent submissions.
Brown bars show reference methods. Open evidence for scored differences against each reference. Negative means better.</p>
<p>Scores measure the submitted method. Delivery and peer review are separate checks.
One run per size cannot establish a scaling trend. The ten-agent run used different roles.</p></header>
<main>""" + "".join(blocks) + "</main></body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--label", nargs=2, action="append", metavar=("RUN_ID", "DESCRIPTION"))
    options = parser.parse_args()
    with closing(sqlite3.connect(options.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        report = compare(db, options.ids, dict(options.label or []))
    if options.html:
        options.html.write_text(render(report), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
