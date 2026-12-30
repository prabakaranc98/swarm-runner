"""Replay a verified size failure privately, changing only the retry feedback. Never execute replies."""
import argparse
import asyncio
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.review_probe import Pair, compare, require
from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, rejected_draft
from swarm_lab.harness.output_constraints import submission_error
from swarm_lab.harness.types import RunConfig
from swarm_lab.schemas import ChatMessage


def prepare(db, run, rejection, retry):
    row = db.execute("SELECT status,config_json FROM runs WHERE id=?", (run,)).fetchone()
    require(row and row[0] in ("failed", "completed") and rejection < retry, "Choose ordered events in a closed run")
    config = RunConfig.model_validate_json(row[1])
    require(config.provider != "mock" and not config.panel_source and not config.luna_responses,
            "Choose a provider-backed original study")

    def event(seq, kind):
        item = db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? AND seq=? AND kind=?",
                          (run, seq, kind)).fetchone()
        require(item, "Missing " + kind)
        return item[0], json.loads(item[1])

    agent, outcome = event(rejection, "action")
    who, prompt = event(retry, "prompt")
    require(agent == who and prompt["round"] == outcome["round"] and not outcome["ok"]
            and outcome.get("error_code") == "output_constraint", "Choose one writer's size error and retry")
    data = db.execute("SELECT seq,kind,payload_json FROM events WHERE run_id=? AND agent_id=? "
                      "AND kind IN ('reply','action') ORDER BY seq", (run, agent)).fetchall()
    actions = [(i, json.loads(raw)) for i,k,raw in data if k == "action" and rejection < i < retry]
    require(not any(x.get("tried", {}).get("tool") == "fs_write" for _,x in actions), "Newer edit exists")
    replies = {p["turn_id"]: p for _,k,raw in data if k=="reply" and (p:=json.loads(raw)).get("turn_id")}
    failed = replies[outcome["turn_id"]]
    ordinal = int(outcome["action_id"].rsplit(".",1)[1])
    original = json.loads(failed["text"])["actions"][ordinal-1]
    args = original["args"]
    path = args["path"]
    require(original.get("tool") == "fs_write" and args.get("scope") == "shared"
            and path == outcome["tried"]["args"]["path"], "Missing shared candidate")
    call = ActionCall(original, outcome["turn_id"], outcome["action_id"], outcome["provider"], [], 0, 0, 0)
    _, draft = rejected_draft([ActionReceipt(call,outcome)], config.context_policy.evidence_chars)
    explanation = submission_error(path, args["content"], config.output_constraints)
    require(explanation and draft and not prompt.get("rejected_draft"), "Need a full original size failure")
    turn = prompt["turn_id"]
    attempt = db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt'
        AND json_extract(payload_json,'$.attempt_id')=? AND json_extract(payload_json,'$.state')='settled'
        AND json_extract(payload_json,'$.turn_id')=?""", (run, replies[turn]["attempt_id"], turn)).fetchone()
    require(attempt, "Missing provider receipt")
    settled = json.loads(attempt[0])
    provider, model = settled["provider"], settled["model"]
    require(settled["agent_id"] == agent and provider in ("openai","mistral")
            and settled.get("reported_model") == model and settled.get("reservation_kind") == "estimated",
            "Missing verified model identity")
    base = [ChatMessage.model_validate(m) for m in prompt["messages"]]
    text = base[-1].content
    error = outcome["error"]
    require(base[-1].role=="user" and text.count(error)==1 and "Earlier reads this turn" not in text
            and not prompt.get("recalled_pages"), "Choose a standalone rejection reminder with room for the edit")
    revised = text.replace(error, explanation+"\n"+draft)
    plus = [*base[:-1],base[-1].model_copy(update={"content":revised})]
    require(sum(len(m.content) for m in plus)<=32000, "Retry would exceed prompt size")
    return Pair(config,model,provider,settled["max_output_tokens"],path,base,plus,0,len(draft))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--rejection", type=int, required=True, help="Action event sequence")
    parser.add_argument("--retry", type=int, required=True, help="Prompt event sequence")
    parser.add_argument("--pairs", type=int, choices=range(1,11), default=4)
    parser.add_argument("--ceiling", type=float, default=.10)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1]/"data/runs.sqlite")
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        pair = prepare(db,args.run,args.rejection,args.retry)
    finally:
        db.close()
    print(json.dumps(dict(run=args.run,rejection=args.rejection,retry=args.retry,
                          **asyncio.run(compare(pair,args.pairs,args.ceiling,args.live,writer=True))), indent=2))
