"""Compare a recorded review input with one extra passage. No workspace tools or verdict submission.

Dry by default. --live resends the private input to its original provider and costs money.
Results summarize proposed actions, never the draft, model prose or private inputs.
"""
import argparse
import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.recall_audit import results
from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, parse_actions
from swarm_lab.harness.budget import Budget, estimate_call_reservation
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.recall import recall_pages
from swarm_lab.harness.types import RunConfig
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage


@dataclass
class Pair:
    config: RunConfig
    model: str
    provider: str
    limit: int
    path: str
    base: list[ChatMessage]
    plus: list[ChatMessage]
    start: int
    chars: int


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def prepare(db, run, objection, read, decision):
    row = db.execute("SELECT status,config_json FROM runs WHERE id=?", (run,)).fetchone()
    require(row and row[0] in ("completed","failed"), "Select a closed original study")
    config = RunConfig.model_validate_json(row[1])
    require(config.provider != "mock" and not config.panel_source and not config.luna_responses,
            "Use an ordinary provider-backed review")
    require(objection < read < decision, "Expected an earlier objection, read and later decision")

    def tool(seq, name):
        result = db.execute("SELECT payload_json FROM traces WHERE run_id=? AND seq=? AND kind='tool_call'",
                            (run,seq)).fetchone()
        require(result, "Missing tool record")
        p = json.loads(result[0])
        require(p.get("ok") and p["tool"] == name and p.get("scope") == "shared", "Invalid shared tool record")
        return p

    before, source, vote = tool(objection,"peer_check"), tool(read,"fs_read"), tool(decision,"peer_check")
    actor, turn = vote["agent_id"], vote["turn_id"]
    require(actor == source["agent_id"] and vote["round"] == source["round"], "Read outside this activation")
    prior, page, final = before["result"], source["result"], vote["result"]
    require(prior.get("verdict") == "changes" and prior["path"] == page["path"] == final["path"]
            and page.get("write_id") and page["write_id"] == final["write_id"], "Wrong file or version")

    def events(kind):
        for raw, in db.execute("SELECT payload_json FROM events WHERE run_id=? AND agent_id=? AND kind=? ORDER BY seq",
                               (run,actor,kind)):
            event = json.loads(raw)
            if event.get("round") == vote["round"]:
                yield event

    ref = source["action_id"]
    item = prompt = None
    for event in events("prompt"):
        if event.get("turn_id") == turn:
            prompt = event
            break
        if any(mark["ref"] == ref and mark["write_id"] == page["write_id"] for mark in event.get("shared_pages",())):
            item = next((v for _,v in results(event) if v["read_ref"] == ref and
                         v.get("write_id") == page["write_id"] and v.get("path") == page["path"]), None)
    require(prompt and item and ref not in prompt.get("input_refs",()), "Need an earlier displayed page absent at decision")
    reply = next((e for e in events("reply") if e.get("turn_id") == turn), None)
    require(reply and reply.get("attempt_id"), "Missing provider identity")
    raw = db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt'
        AND json_extract(payload_json,'$.attempt_id')=? AND json_extract(payload_json,'$.state')='settled'
        AND json_extract(payload_json,'$.turn_id')=? AND seq<?""",(run,reply["attempt_id"],turn,decision)).fetchone()
    require(raw, "Missing settlement")
    attempt = json.loads(raw[0])
    model, provider = attempt.get("model"), attempt.get("provider")
    require(attempt["agent_id"] == actor and provider in ("openai","mistral") and attempt.get("reported_model") == model
            and attempt.get("reservation_kind") == "estimated" and vote.get("provider") == provider,
            "Provider route mismatch or strict admission")
    base = [ChatMessage.model_validate(m) for m in prompt["messages"]]
    require(base[-1].role == "user" and prior["evidence"] in base[-1].content,
            "Objection was not already visible to the reviewer")
    call = ActionCall(dict(tool="fs_read",args=source["args"]), source["turn_id"], ref, provider, [],0,0,0)
    policy = config.context_policy
    path = page["path"]
    passages = recall_pages([ActionReceipt(call,dict(ok=True,result=item))], set(prompt.get("input_refs",())),
                            {path:page["write_id"]}, {path:prior["criterion"]+"\n"+prior["evidence"]},
                            limit=policy.evidence_chars, excerpt_chars=policy.excerpt_chars)
    require(len(passages)==1, "No relevant passage fits")
    fragment = passages[0]
    lines = base[-1].content.split("\n")
    at = [i for i,line in enumerate(lines) if line.startswith("Earlier reads this turn, newest first.")]
    require(len(at)==1, "Need a single existing excerpt block")
    slot = at[0]+1
    size = len(fragment.line)+1
    for line in lines[slot:]:
        if not line.startswith("{"):
            break
        size += len(line)+1
    require(size<=policy.evidence_chars, "Would exceed the original evidence limit")
    lines.insert(slot,fragment.line)
    plus = [*base[:-1], base[-1].model_copy(update={"content":"\n".join(lines)})]
    require(sum(len(m.content) for m in plus)<=32000, "Would exceed the review prompt limit")
    return Pair(config,model,provider,attempt["max_output_tokens"],path,base,plus,fragment.offset,fragment.chars)


def prepare_focus(db, run, seq, *, restore=False):
    """Replay one fully evidenced repeated read, changing just the final decision cue."""
    from swarm_lab.harness.repair import decision_focus
    from swarm_lab.harness.agent_turn import repeated_reads
    row = db.execute("""SELECT status,config_json,agent_id,payload_json FROM runs JOIN events ON id=run_id
        WHERE run_id=? AND seq=? AND kind='prompt'""", (run,seq)).fetchone()
    require(row and row[0] in ("completed","failed"), "Select a closed run and prompt")
    config = RunConfig.model_validate_json(row[1])
    require(config.provider != "mock" and not config.panel_source and not config.luna_responses
            and config.context_policy.focus_work, "Use a live focused review")
    actor, prompt = row[2], json.loads(row[3])
    states, pages = prompt.get("review_progress", []), prompt.get("shared_pages", [])
    require(restore or not any(s.get("focused") for s in states), "Already focused")
    turn = prompt["turn_id"]
    history = []
    for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
        event = json.loads(raw)
        if (event.get("agent_id") != actor or event.get("round") != prompt["round"]
                or event.get("tool") != "fs_read" or not event.get("ok") or event.get("scope") != "shared"
                or int(event["turn_id"].rsplit(".",1)[1]) >= int(turn.rsplit(".",1)[1])):
            continue
        call = ActionCall(dict(tool="fs_read",args=event["args"]), event["turn_id"], event["action_id"],
                          event["provider"],[],0,0,0)
        history.append(ActionReceipt(call,event))
    repeats = repeated_reads(history,{p["path"]:p["write_id"] for p in pages})
    focus = decision_focus(states,pages,repeats)
    require(restore or focus, "No repeated, fully displayed current target")
    attempt = db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt'
        AND json_extract(payload_json,'$.turn_id')=? AND json_extract(payload_json,'$.state')='settled'
        AND json_extract(payload_json,'$.usage')='reported'""", (run,turn)).fetchall()
    require(len(attempt)==1, "Need one verified settlement")
    settled = json.loads(attempt[0][0])
    model, provider = settled["model"], settled["provider"]
    require(settled["agent_id"] == actor and provider in ("mistral","openai") and
            settled.get("reported_model") == model and settled.get("reservation_kind") == "estimated",
            "Unverified route")
    base = [ChatMessage.model_validate(m) for m in prompt["messages"]]
    if restore:
        return restore_target(db, run, actor, prompt, history, config, base, settled)
    require(base[-1].role=="user" and sum(len(m.content) for m in base)+len(focus[1])+1 <= 32000,
            "Focus exceeds context limit")
    plus = [*base[:-1],base[-1].model_copy(update={"content":base[-1].content+"\n"+focus[1]})]
    return Pair(config,model,provider,settled["max_output_tokens"],focus[0],base,plus,0,len(focus[1]))


def restore_target(db, run, actor, prompt, history, config, base, settled):
    """Change one previously displayed short target from a partial excerpt to the exact complete text."""
    from swarm_lab.harness.repair import ReviewProgress, Target, Assignment
    marks = prompt.get("recalled_pages", [])
    require(len(marks)==1 and not marks[0].get("complete") and not prompt.get("rejected_draft"),
            "Need a single prior excerpt")
    ref, path, write = (marks[0][k] for k in ("ref","path","write_id"))
    require(any(s["path"]==path and s["state"]=="decide" for s in prompt.get("review_progress", [])),
            "Not a ready target")
    receipt = next((r for r in history if r.call.action_id==ref), None)
    require(receipt and receipt.outcome["result"]["write_id"]==write, "Missing original read")
    progress = ReviewProgress()
    page = None
    for raw, in db.execute("SELECT payload_json FROM events WHERE run_id=? AND agent_id=? AND kind='prompt' ORDER BY seq",
                           (run,actor)):
        earlier = json.loads(raw)
        if earlier.get("turn_id")==prompt["turn_id"]:
            break
        if earlier.get("round") != prompt["round"]:
            continue
        for mark in earlier.get("shared_pages", ()):
            if mark["ref"] == ref:
                progress.record(mark)
                page = next((v for _,v in results(earlier) if v["read_ref"]==ref and v.get("write_id")==write), None)
    require(page and page.get("content"), "No earlier full page")
    current = {path:write}
    job = Assignment("recheck",(Target(path, page.get("version"), None, "needs review", ()),))
    policy = config.context_policy
    fragments = recall_pages([ActionReceipt(receipt.call,dict(ok=True,result=page))], set(), current, {},
                             limit=policy.evidence_chars, excerpt_chars=policy.excerpt_chars,
                             review_refs=progress.complete_refs(job,current))
    require(len(fragments)==1 and fragments[0].complete, "Target does not fit")
    old = next((line for line,v in results(prompt) if v["read_ref"]==ref and v.get("partial")), None)
    require(old and base[-1].role=="user" and base[-1].content.count(old)==1, "Missing excerpt")
    text = base[-1].content.replace(old,fragments[0].line)
    plus = [*base[:-1],base[-1].model_copy(update={"content":text})]
    require(sum(len(m.content) for m in plus)<=32000, "Prompt limit")
    return Pair(config,settled["model"],settled["provider"],settled["max_output_tokens"],path,base,plus,0,len(page["content"]))


async def compare(pair, pairs, ceiling, live, *, writer=False, classify=None):
    require(0 < ceiling < float("inf"), "Set a finite positive estimate ceiling")
    estimates = [estimate_call_reservation(messages, max_tokens=pair.limit, provider=pair.provider, model=pair.model)
                 for messages in (pair.base, pair.plus)]
    tokens, cost = map(max,zip(*estimates))
    require(cost * 2*pairs <= ceiling, "Reduce pairs or explicitly raise the estimate ceiling")
    info = dict(provider=pair.provider, model=pair.model, output_limit=pair.limit, pairs=pairs,
                offset=pair.start, chars=pair.chars, estimated_max_usd=round(cost*2*pairs,8))
    if not live:
        return info
    client = ProviderRegistry().get(pair.provider)
    budget = Budget(pair.config.model_copy(update=dict(budget_tokens=tokens*2*pairs,budget_usd=ceiling)))
    info["responses"] = []
    for index in range(pairs):
        for condition in (("plus","base") if index%2 else ("base","plus")):
            reply = await complete_admitted(client, getattr(pair,condition), model=pair.model, max_tokens=pair.limit,
                                            attempts=1, provider_name=pair.provider, budget=budget, lock=asyncio.Lock())
            require(reply and reply.model == pair.model, "Missing reply or model mismatch")
            tools = frozenset({"fs_read", "fs_write" if writer else "peer_check"})
            parsed = (parse_actions(reply.text, shorthand=True) if classify else
                      parse_actions(reply.text, tools=tools, shorthand=True))
            decisions = []
            for action in parsed.get("actions",()):
                args = action.get("args") or {}
                verdict = args.get("verdict")
                if classify:
                    decisions.append(classify(action))
                elif (writer and action.get("tool") == "fs_write" and args.get("scope") == "shared"
                        and args.get("path") == pair.path and isinstance(args.get("content"), str)
                        and args["content"].strip()):
                    checks = [rule.inspect(args["content"]) for rule in pair.config.output_constraints
                              if rule.path == pair.path]
                    decisions.append(dict(size_met=bool(checks) and all(c["met"] for c in checks),
                                          observed={c["unit"]: c["observed"] for c in checks}))
                elif action.get("tool") == "peer_check" and args.get("path") == pair.path and verdict in ("approve","changes"):
                    decisions.append(verdict)
                else:
                    decisions.append("read" if action.get("tool") == "fs_read" else "other")
            info["responses"].append(dict(condition=condition, proposed=decisions,
                                          input=reply.input_tokens, output=reply.output_tokens))
    info["estimated_usd"] = budget.cost_usd
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    for name in ("objection", "read", "decision"):
        parser.add_argument("--"+name, type=int, help="Trace sequence number")
    parser.add_argument("--focus-prompt",type=int,help="Instead compare a repeated multi-file review prompt event")
    parser.add_argument("--restore-target",action="store_true",help="Compare a short target with its recorded excerpt")
    parser.add_argument("--pairs",type=int,choices=range(1,11),default=4)
    parser.add_argument("--ceiling",type=float,default=.10)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--db",type=Path,default=Path(__file__).resolve().parents[1]/"data/runs.sqlite")
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        traces = [args.objection,args.read,args.decision]
        if args.focus_prompt and not any(traces):
            pair = prepare_focus(db,args.run,args.focus_prompt,restore=args.restore_target)
        elif all(traces) and not args.focus_prompt and not args.restore_target:
            pair = prepare(db,args.run,*traces)
        else:
            parser.error("Supply either --focus-prompt or all three trace sequence numbers")
    finally:
        db.close()
    print(json.dumps(asyncio.run(compare(pair,args.pairs,args.ceiling,args.live)),indent=2))
