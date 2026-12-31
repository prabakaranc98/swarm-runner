"""Replay a proposed private context addition against the actual space left in recorded prompts."""

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import argparse
import json
import sqlite3

from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt
from swarm_lab.harness.context import PROMPT_CHARS
from swarm_lab.harness.recall import prior_results


def replay(db, run, fields):
    config = json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
    allowance = (config.get("context_policy") or {}).get("evidence_chars", 2200)
    history = defaultdict(dict)
    uncertain = set()
    observed = {}
    for seq, raw in db.execute(
        "SELECT seq,payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)
    ):
        p = json.loads(raw)
        if p["tool"] not in fields or not p.get("action_id"):
            continue
        call = ActionCall(
            dict(tool=p["tool"]), p["turn_id"], p["action_id"], p["provider"], p["uses"], 0, 0, 0
        )
        # Reconstruct the feedback envelope without trace-only metadata.
        outcome = dict(ok=p["ok"], result=p.get("result"), tool=p["tool"])
        if p.get("outcome_unknown") or p.get("effect_unknown"):
            outcome["effect_unknown"] = True
        # Older traces trim large fields without an explicit truncation flag.
        # Never credit a prefix as a complete historical observation.
        field = fields[p["tool"]]
        result = p.get("result")
        value = result.get(field) if isinstance(result, dict) else None
        if (p.get("ok") and isinstance(value, str) and len(value) == 800
                and (field == "memory" or (field in {"content", "stdout"} and value.endswith("...")))):
            uncertain.add((p["agent_id"], p["action_id"]))
        observed[p["agent_id"], p["action_id"]] = (ActionReceipt(call, outcome), seq)
    totals = Counter()
    placements = []
    for seq, who, kind, raw in db.execute(
        "SELECT seq,agent_id,kind,payload_json FROM events WHERE run_id=? AND kind IN ('action','prompt') ORDER BY seq",
        (run,),
    ):
        p = json.loads(raw)
        items = history[who, p["round"]]
        if kind == "action":
            key = who, p.get("action_id")
            if key in observed:
                item = observed[key][0]
                tool = item.call.action["tool"]
                items.pop(tool, None)
                items[tool] = item
            continue
        if not items:
            continue
        messages = p["messages"]
        if not messages or messages[-1]["role"] != "user":
            continue
        size = sum(len(m["content"]) for m in messages)
        latest = {line for m in messages if m["role"] == "user" for line in m["content"].split("\n")}
        context = p.get("context") or {}
        limit = context.get("limit_chars", PROMPT_CHARS)
        remaining = context.get("evidence_chars_before_recall", allowance)
        totals["later_prompts"] += 1
        if remaining <= 0 or size >= limit:
            continue
        if any((who, item.call.action_id) in uncertain for item in items.values()):
            totals["unknown_truncated"] += 1
            continue
        if "evidence_chars_before_recall" not in context and (config.get("final_writer") or limit > PROMPT_CHARS):
            totals["unknown_allowance"] += 1
            continue
        cue, added = prior_results(
            items.values(), fields, allowed=set(fields), latest=latest, available=min(limit - size, remaining)
        )
        if added:
            assert size + len(cue) <= limit
            placements.append(
                dict(
                    actor=who,
                    prompt_event=seq,
                    round=p["round"],
                    added_chars=len(cue),
                    source_traces=[observed[who, item["action_id"]][1] for item in added],
                )
            )
            totals["extra_prompts"] += 1
            totals["extra_chars"] += len(cue)
    return dict(totals=dict(totals), placements=placements)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--fields", type=json.loads, default={"python": "stdout"})
    args = parser.parse_args()
    results = []
    for folder in args.folders:
        with closing(
            sqlite3.connect((folder / "runs.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            ((run,),) = db.execute("SELECT id FROM runs")
            results.append(dict(group=folder.parent.name, case=folder.name, **replay(db, run, args.fields)))
    print(json.dumps(results, indent=2))
