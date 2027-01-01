"""Build a self-contained, read-only view of a checklist and the same archives."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Swarm evaluation record</title>
<style>
*{box-sizing:border-box}body{background:#f7f7f1;color:#18332f;margin:auto;max-width:1160px;padding:32px 24px 74px;font:16px/1.5 system-ui}
header{border-top:5px solid #155952;padding-top:16px}small,.meta{font:13px/1.6 ui-monospace,monospace;color:#415e59}
h1,h2{font:normal clamp(32px,4vw,48px)/1.1 Georgia,serif;letter-spacing:-.025em;margin:16px 0}
h2{font-size:30px;margin-top:40px}p{max-width:82ch;margin:10px 0 20px}strong{color:#134e48}
.stats{display:grid;grid-template-columns:repeat(4,1fr);border-block:1px solid #bccbc5;margin-top:28px;padding:18px 0;gap:14px}
.stats b{display:block;font:normal 32px Georgia;color:#134e48}form{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:18px 0}
label{display:grid;font-size:14px;gap:6px}select,input{border:1px solid #92aaa1;border-radius:5px;padding:9px;background:white;color:inherit;font:inherit}
output{padding:8px 0;font-size:14px;margin-left:auto}details{background:#fff;border-bottom:1px solid #d8e1dc}
details[open]{box-shadow:inset 3px 0 #155952}summary{cursor:pointer;padding:15px 16px;list-style:none;display:grid;align-items:center;gap:12px;grid-template-columns:1.5fr 1fr 1fr 1fr 18px}
summary::-webkit-details-marker{display:none}summary:after{content:"+";font:24px Georgia}details[open] summary:after{content:"−"}
summary:hover{background:#eef5f1}summary b,small{display:block}summary span{font-size:15px;font-variant-numeric:tabular-nums}
section{padding:0 24px 14px;overflow-wrap:anywhere}section p{margin:8px 0}
.warn{color:#9c401d}.muted{color:#657871}.bar{height:4px;background:#e7ece8;display:block;width:92%;margin-top:5px}
.bar i{background:#15746a;display:block;height:100%}code{font-size:13px}a{color:#14635b}
@media(max-width:760px){body{padding:18px 12px}.stats{grid-template-columns:1fr 1fr}summary{grid-template-columns:1fr 1fr;padding:14px;gap:10px}
summary:after{display:none}summary b:before{content:"+ "}details[open] summary b:before{content:"− "}output{margin:0}input{max-width:100%}}
.decision{display:grid;grid-template-columns:1fr 2fr 2fr;gap:12px;font-size:14px;border-top:1px solid #dee6df;padding:12px 0}
.decision small{display:block}.condition h3{margin:28px 0 0}
@media(max-width:760px){.decision{grid-template-columns:1fr}.decision b small{display:inline;margin-left:12px}}
</style><header><div class="meta">SWARM STUDY LAB &nbsp; / &nbsp; PRIVATE ALPHA &nbsp; / &nbsp; @REV@</div>
<h1>What did the swarm finish?</h1>
<p>Historical evidence from local runs across versions and providers. Open any study to inspect the review still needed, the Sonnet results and the cost estimates.</p></header>
<div class="stats">@STATS@</div>
@LIVE@<h2>Use cases</h2>
<p>A pass requires a completed run and a successful task check. Files count runs with at least one readable submission. Acceptance requires a recorded approval of the current versions. Some studies have no review gate or no file deliverable.</p>
<form onsubmit="return false"><label>Search<input type="search" placeholder="Study or module" id="query"></label>
<label>Family<select id="family"><option value="">All families</option>@FAMILIES@</select></label>
<label>Evidence<select id="status"><option value="">All studies</option>
<option value="untried">No run history</option><option value="unmet">Ran without a pass</option>
<option value="hit">At least one pass</option><option value="blocked">Model blocked</option>
<option value="over">Above a planning cap</option></select></label><output id="total" aria-live="polite"></output></form>
<div id="studies">@STUDIES@</div><h2>Software checks</h2>
<p>These include mechanical tests. A software pass does not establish model behavior. Expand a group to see the covered modules and run command.</p>
@CHECKS@
<script>
const rows = [...document.querySelectorAll('#studies details')];
function filter(){
 const q = document.querySelector('#query').value.toLowerCase().trim().replaceAll('_',' ');
 const family = document.querySelector('#family').value, status = document.querySelector('#status').value;
 let count = 0;
 for (const row of rows) {
  row.hidden = !(row.dataset.name.includes(q) && (!family || family === row.dataset.family)
      && (!status || row.dataset.status.split(' ').includes(status)));
  if (!row.hidden) count++;
 }
 document.querySelector('#total').textContent = count + ' of ' + rows.length + ' studies';
}
document.querySelector('form').addEventListener('input',filter); filter();
</script></html>"""


def render(record, outputs, live=None):
    path = Path(__file__).resolve().parents[1] / "manifest.json"
    if sha256(path.read_bytes()).hexdigest() != record["manifest"]:
        raise ValueError("Use the manifest from the recorded revision")
    spec = json.loads(path.read_text())
    studies, checks = [], []
    totals = [0, 0, 0, 0]
    if outputs.keys() - record["studies"].keys():
        raise ValueError("Unregistered archive studies")
    for key, row in spec["studies"].items():
        data = record["studies"][key]
        h = data["history"]
        if h is None:
            raise ValueError("Provide an archive-backed checklist")
        a = outputs.get(key, {})
        runs, hits = h.get("runs", 0), h.get("completed_passes", 0)
        if (runs, hits) != (a.get("runs", 0), a.get("hits", 0)):
            raise ValueError("Different history for " + key)
        totals[0] += runs
        totals[1] += hits
        totals[2] += bool(hits)
        totals[3] += not runs
        status = ["untried" if not runs else "hit" if hits else "unmet"]
        preview = []
        for n, plan in data["preview"].items():
            if "blocked" in plan:
                status.append("blocked")
                preview.append(f"{n} agents blocked. " + plan["blocked"])
            else:
                if plan["usd"] > plan["cap"]:
                    status.append("over")
                preview.append(f"{n} agents ${plan['usd']:.3f} / ${plan['cap']:.2f}")
        notice = "Model blocked" if "blocked" in status else "Above cap" if "over" in status else "Within cap"
        name = escape(key.replace("_", " "))
        family = escape(row["family"])
        files = "—" if not runs or a.get("no_team_plugin") else str(a.get("runs_with_files", 0))
        badge = f"{hits} / {runs}" if runs else "No runs"
        sonnet = f"{h.get('model_hits', 0)} of {h['model_runs']} passed" if h.get("model_runs") else "No matching runs"
        studies.append(f"""<details data-name="{name} {escape(" ".join(row["gates"]))}" data-family="{family}" data-status="{' '.join(status)}">
<summary><span><b>{name.capitalize()}</b><small>{family}</small></span>
<span>{badge}<small>Passes / runs</small><span class="bar"><i style="width:{100*hits/max(1,runs):.1f}%"></i></span></span>
<span>{files}<small>Runs with files</small></span><span class="{'warn' if len(status)>1 else 'muted'}">{notice}<small>Sonnet preview</small></span></summary>
<section><p><strong>Software checks</strong> · {escape(' · '.join(row['gates']))}</p>
<code>engine/.venv/bin/python engine/scripts/check_manifest.py --study {escape(key)} --test</code>
<p><strong>Review</strong> · {escape(row['review'])}</p>
<p>{h.get('completed',0)} completed · {h.get('scored',0)} scored · {a.get('hits_version_accepted',0)} passing runs with version acceptance</p>
<p>Sonnet 5.6 history · {sonnet}</p><small>Offline estimate / cap · {escape(' · '.join(preview))}</small></section></details>""")
    for group in spec["checks"]:
        key = group["id"]
        counts = record["checks"][key]
        checks.append(f"""<details><summary><b>{escape(key)}</b><span>{counts['passed']} passed</span>
<span>{counts['failed']} failed</span><span>{counts['skipped']} skipped</span></summary>
<section><p>{escape(group['check'])}</p>
<p>Primary sources under engine/swarm_lab · {escape(', '.join(group['owns']))}</p><p>Missing modules · {escape(', '.join(counts['absent']) or 'none')}</p>
<code>cd engine &amp;&amp; .venv/bin/python -m pytest -q {escape(' '.join('tests/test_'+m+'.py' for m in group['tests']))}</code></section></details>""")
    families = sorted({row["family"] for row in spec["studies"].values()})
    stats = "".join(f"<div><b>{n}</b>{label}</div>" for n, label in zip(totals, (
        "Finished live runs", "Completed passes", "Studies with a pass", "Studies without runs")))
    panel = ""
    if live and "coordination" in live and "conditions" not in live:
        from coordination_view import coordination_view
        panel = coordination_view(live)
    elif live:
        from live_view import live_view
        panel = live_view(live)
    return (PAGE.replace("@LIVE@", panel).replace("@REV@", escape(record["revision"] + " · " + record["time"][:10]))
            .replace("@STATS@", stats).replace("@FAMILIES@", "".join(f"<option>{escape(f)}</option>" for f in families))
            .replace("@STUDIES@", "".join(studies)).replace("@CHECKS@", "".join(checks)))


if __name__ == "__main__":
    report, artifacts, output = map(Path, sys.argv[1:4])
    live = json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv) == 5 else None
    html = render(json.loads(report.read_text()), json.loads(artifacts.read_text()), live)
    with output.open("x") as stream:
        stream.write(html)
