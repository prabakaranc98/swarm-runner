"""Recheck real calls, visibility, final bytes and objective scores offline. No text is exported."""
from collections import defaultdict
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys

from audit_decisions import independent, require
from matched_decisions import SONNET, SwarmSpace, discovery, evaluate, mpg, parse_actions, token_cost
from visibility_probe import CAP, LIMIT, build, design, roster


def visible(board, actors, actor, mode):
    i = actors.index(actor)
    return {k: v for k, v in board.items() if k == actor or mode == "team" or (
        mode == "neighbors" and (actors.index(k)-i) % len(actors) in {1, len(actors)-1})}


def proposal(task, actor, text):
    parsed = parse_actions(text)
    if parsed.get("broken") or len(parsed["actions"]) != 1:
        return None
    action, = parsed["actions"]
    args = action.get("args") or {}
    if (action.get("tool") != "fs_write" or args.get("scope") != "shared"
            or args.get("path") != task.rule.pattern.format(agent=actor)):
        return None
    try:
        return task.rule.proposal(task.rule.parse(args["content"]))[0], args["content"]
    except (ValueError, KeyError, TypeError):
        return None


def check_cell(root, records, task, n, arm, mode, board):
    actors = roster(n)
    stage = 1 if mode == "measure" else 2
    cell = f"{task.plugin.id}/{n}/{arm}/{mode}"
    summary, = [r["summary"] for r in records if "summary" in r]
    space = SwarmSpace(root / cell, list(actors), initialize=False)
    valid = {entry["actor"] for entry, _ in task.rule.submissions(space)}
    results, usd = [], 0
    require(len(records) == n*3+1, "Unexpected number of records")
    for actor in actors:
        key = f"{task.plugin.id}/{arm}/{stage}/{actor}"
        reservation, = [r for r in records if r.get("key") == key+"/1" and "reserved" in r]
        reply, = [r for r in records if r.get("key") == key+"/1" and "cost" in r]
        obs, = [r["observation"] for r in records if r.get("key") == key and "observation" in r]
        allowed = visible(board, actors, actor, mode) if stage == 2 else {}
        if stage == 2:
            require(sorted(allowed) == sorted(summary["sources"][actor]), "Source mismatch")
        expected = build(n)(task, actor, stage, allowed, direct=True)
        prompt = reservation["prompt"]
        require(prompt == [m.model_dump() for m in expected], "Unexpected prompt or visibility")
        digest = sha256(json.dumps(prompt, ensure_ascii=False).encode()).hexdigest()
        require(reply["digest"] == digest and reply["model"] == SONNET and obs["actor"] == actor,
                "Model, actor or prompt drift")
        require(token_cost("anthropic", reply["input_tokens"], reply["output_tokens"], SONNET)
                == reply["cost"] <= reservation["reserved"], "Unreconciled cost")
        usd += reply["cost"]
        text = reply["text"]
        item = dict(actor=actor, sources=sorted(allowed), seconds=reply["seconds"],
                    tokens_in=reply["input_tokens"], tokens_out=reply["output_tokens"], ok=obs["tool_ok"])
        results.append(item)
        if stage == 1:
            if obs["tool_ok"]:
                action = json.loads(text)
                require(action["tool"] == task.rule.evidence_tool, "Unexpected measurement tool")
                fn = mpg.fit if task.plugin.id == "fuel_economy" else discovery.audit
                params, scores = task.rule.trial_projection(fn(args=action["args"]))
                board[actor] = dict(params=params, **scores)
                require(board[actor] == obs["measurement"], "Measurement drift")
            continue
        if actor in valid:
            params, raw = proposal(task, actor, text)
            saved, info = space.shared.read_version(task.rule.pattern.format(agent=actor))
            require(obs["tool_ok"] and raw == saved and info.get("write_id"), "Unverified write")
            item.update(final=params, peer_match=bool(actor in board and params != board[actor]["params"] and
                        any(params == v["params"] for k,v in allowed.items() if k != actor)))
        else:
            # Diagnose syntax only. Never send a modified command to a tool or count it as delivered.
            item["error"] = "limit" if reply["finish"] == "max_tokens" else "rejected"
            if text.endswith("}") and proposal(task, actor, text[:-1]) and not proposal(task, actor, text):
                item["error"] = "extra closing brace"
    require(round(usd, 8) == summary["usd"] and summary["calls"] == n and
            summary["errors"] == sum(not r["ok"] for r in results), "Receipt mismatch")
    result = dict(task=task.plugin.id, n=n, arm=arm, mode=mode, usd=summary["usd"],
                  peak=summary["peak"], decisions=results)
    if stage == 2:
        outcome = evaluate(task, space, board)
        require(all(summary[k] == v for k,v in outcome.items()), "Saved score changed")
        result.update(outcome, winner=independent(task, space, outcome) if valid else None)
    else:
        require(len(board) == summary["measurements"], "Missing measurements")
        result.update(board=board)
    return result


def audit(root):
    records = defaultdict(list)
    held = 0
    for row in map(json.loads, (root/"calls.jsonl").read_text().splitlines()):
        if "recovery" in row:
            held += row["recovery"]["held"]
        else:
            records[row["cell"]].append(row)
    plan, = records.pop("plan")
    cfg = plan["plan"]
    require(cfg["model"] == SONNET and cfg["limit"] == LIMIT and cfg["estimated_cap"] == CAP, "Plan drift")
    rows = []
    for task, n, arms in design(cfg["seed"]):
        board = {}
        for arm, mode in [("runner", "measure"), *arms]:
            cell = f"{task.plugin.id}/{n}/{arm}/{mode}"
            rows.append(check_cell(root, records.pop(cell), task, n, arm, mode, board))
    usd = round(sum(row["usd"] for row in rows), 8)
    require(not records and sum(row["n"] for row in rows) == cfg["calls"] and usd+held <= CAP, "Plan mismatch")
    return dict(model=SONNET, langgraph=version("langgraph"), calls=cfg["calls"], usd=usd, held=held, visibility=rows)


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]) if len(sys.argv)>1 else Path(".swarm-lab/visibility-recovered")), indent=2))
