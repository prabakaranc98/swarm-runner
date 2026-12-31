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
    history = defaultdict(list)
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
        observed[p["agent_id"], p["action_id"]] = (ActionReceipt(call, p), seq)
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
                items.append(observed[key][0])
            continue
        if not items or p.get("delivery_only"):
            continue
        messages = p["messages"]
        if not messages or messages[-1]["role"] != "user":
            continue
        size = sum(len(m["content"]) for m in messages)
        latest = "\n".join(m["content"] for m in messages if m["role"] == "user")
        totals["later_prompts"] += 1
        cue, added = prior_results(
            items, fields, allowed=set(fields), latest=latest, available=min(PROMPT_CHARS - size, 2200)
        )
        if added:
            assert size + len(cue) <= PROMPT_CHARS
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
