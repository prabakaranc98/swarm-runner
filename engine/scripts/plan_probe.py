"""Compare an older unlinked plan with a reminder to reassess it. No actions execute."""
import argparse
import asyncio
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.review_probe import Pair, compare, require
from swarm_lab.harness.personal_plan import project_plan
from swarm_lab.harness.agent_turn import synthesis_hint
from swarm_lab.harness.types import RunConfig
from swarm_lab.schemas import ChatMessage


def prepare(db, run, seq, *, synthesis=False):
    row = db.execute("""SELECT status,config_json,agent_id,payload_json FROM runs JOIN events ON id=run_id
        WHERE run_id=? AND seq=? AND kind='prompt'""", (run,seq)).fetchone()
    require(row and row[0] in ("completed","failed"), "Select a closed study and exact prompt")
    config = RunConfig.model_validate_json(row[1])
    actor, prompt = row[2], json.loads(row[3])
    meta = prompt.get("plan_input") or {}
    require(config.provider != "mock" and not config.panel_source and not config.luna_responses
            and config.context_policy.focus_work and meta.get("shown") and meta["state"] == "current"
            and not meta["sources"] and meta["source_round"] < prompt["round"], "Need an earlier unlinked plan")
    attempts = db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt'
        AND json_extract(payload_json,'$.turn_id')=? AND json_extract(payload_json,'$.state')='settled'
        AND json_extract(payload_json,'$.usage')='reported'""", (run,prompt["turn_id"])).fetchall()
    require(len(attempts)==1, "Need one settled attempt")
    call = json.loads(attempts[0][0])
    require(call["agent_id"] == actor and call["provider"] in ("mistral","openai")
            and call.get("reported_model") == call["model"] and call.get("reservation_kind") == "estimated",
            "Cannot confirm the original provider and model")
    base = [ChatMessage.model_validate(m) for m in prompt["messages"]]
    plus = list(base)
    if synthesis:
        from swarm_lab.harness.teamwork import MAX_TOOL_STEPS
        paths = [path for path, lead in config.file_leads.items() if lead == actor]
        require(len(paths)==1 and base[-1].role=="user" and
                "Your missing drafts are "+paths[0]+"." in base[-1].content, "Need one recorded missing draft")
        used = db.execute("""SELECT count(*) FROM events WHERE run_id=? AND agent_id=? AND seq<?
            AND kind='tool_call' AND json_extract(payload_json,'$.round')=?""",
            (run,actor,seq,prompt["round"])).fetchone()[0]
        remaining = MAX_TOOL_STEPS-used
        require("You have used "+str(used)+" tool actions" in base[-1].content and
                prompt["context"]["repeated_reads"] >= 2 and 0 < remaining <= 2, "Need a late repeated read")
        text = synthesis_hint(paths[0],remaining)
        plus[-1] = base[-1].model_copy(update={"content":base[-1].content+"\n"+text})
        require(sum(len(m.content) for m in plus)<=32000,"Exceeds context limit")
        return Pair(config,call["model"],call["provider"],call["max_output_tokens"],paths[0],base,plus,0,len(text))
    for i, msg in enumerate(base):
        if msg.role != "user" or not msg.content.startswith("Private plan revision "):
            continue
        line, rest = msg.content.split("\n",1)
        body = json.loads(line.split("subject to the current goal: ",1)[1])
        require(body.pop("sources")==[], "Expected no linked sources")
        saved = dict(revision=meta["revision"],round=meta["source_round"],body=body)
        require(line == project_plan(saved, None)[0], "Plan differs from original")
        text, _ = project_plan(saved,None,current_round=prompt["round"])
        plus[i] = msg.model_copy(update={"content":text+"\n"+rest})
        require(sum(len(m.content) for m in plus) <= 32000,"Exceeds context limit")
        return Pair(config,call["model"],call["provider"],call["max_output_tokens"],"",base,plus,0,len(text))
    raise ValueError("Missing displayed plan")


def classify(action):
    kind = action.get("tool") or action.get("action")
    if kind == "fs_write":
        args = action.get("args") or {}
        if args.get("scope")=="shared" and args.get("path") and args.get("content"):
            return "shared_write"
    return kind if kind in ("fs_read","web_search","plan_update","handoff","pass","say") else "other"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("event", type=int)
    parser.add_argument("--pairs",type=int,choices=range(1,11),default=4)
    parser.add_argument("--synthesis",action="store_true",help="Keep the original plan and add a final drafting cue")
    parser.add_argument("--ceiling",type=float,default=.10)
    parser.add_argument("--live",action="store_true",help="Send inputs to their original provider. Incur charges.")
    args = parser.parse_args()
    with sqlite3.connect((ROOT/"data/runs.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        pair = prepare(db,args.run,args.event,synthesis=args.synthesis)
    result = asyncio.run(compare(pair,args.pairs,args.ceiling,args.live,classify=classify))
    print(json.dumps(dict(run=args.run,prompt_event=args.event,synthesis=args.synthesis,**result),indent=2))
