"""Offline audit of the three private live conditions. Emits aggregates and numeric candidates only."""
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys

from matched_decisions import (
    ACTORS, CAP, SONNET, TASKS, SwarmSpace, evaluate, frozen_boards, messages, mpg, parse_actions, token_cost,
)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs/evaluations/releases"))
from check_field import cost, verify


def require(condition, message):
    if not condition:
        raise ValueError(message)


def independent(task, space, outcome):
    if task.plugin.id == "fuel_economy":
        candidates = mpg.candidates(space)
        for item in candidates:
            verify(item, "validation", item["validation"])
        winner = min(candidates, key=lambda row: (row["validation"]["objective"], row["agent"]))
        test = mpg.score(*mpg.spec(winner), "test")
        verify(winner, "test", test)
        reference = dict(features=["weight", "year"], ridge=1, radius=7)
        baseline = mpg.score(*mpg.spec(reference), "test")
        verify(reference, "test", baseline)
        score, base = test["objective"], baseline["objective"]
        numeric = dict(mae=test["mae"], coverage=test["coverage"], interval_width=2*winner["radius"],
                       radius=winner["radius"], features=winner["features"], ridge=winner["ridge"])
        actor = winner["agent"]
    else:
        def weighted(p, split):
            return cost(split, lambda job: p["a"]*job[0] + p["b"]*job[1])

        policies = [(entry["actor"], task.rule.proposal(parsed)[0]) for entry, parsed in task.rule.submissions(space)]
        actor, numeric = min(policies, key=lambda row: (weighted(row[1], "validation"), row[0]))
        score, base = weighted(numeric, "heldout/71"), cost("heldout/71", lambda job: 0)
    require(actor == outcome["selected"] and score == outcome["candidate_objective"]["value"]
            and base == outcome["candidate_objective"]["baseline"], "Independent regrade disagrees")
    return numeric


def audit_trial(folder, task, arm, board, direct):
    records = list(map(json.loads, (folder / "calls.jsonl").read_text().splitlines()))
    prefix = f"{task.plugin.id}/{arm}/"
    subset = [r for r in records if r.get("key", "").startswith(prefix)]
    prompts = {r["key"]: r for r in subset if "reserved" in r}
    settled = {r["key"]: r for r in subset if "cost" in r}
    require(prompts.keys() == settled.keys() and
            len(prompts) * 2 == sum("reserved" in r or "cost" in r for r in subset), "Duplicate or open call")
    for key, r in settled.items():
        encoded = json.dumps(prompts[key]["prompt"], ensure_ascii=False).encode()
        require(sha256(encoded).hexdigest() == r["digest"], "Prompt changed")
        require(r["model"] == SONNET and r["cost"] == token_cost("anthropic", r["input_tokens"],
                r["output_tokens"], SONNET) <= prompts[key]["reserved"], "Unreconciled usage")
    space = SwarmSpace(folder / task.plugin.id / arm, list(ACTORS), initialize=False)
    valid = {entry["actor"] for entry, _ in task.rule.submissions(space)}
    outcome = evaluate(task, space, board)
    summary, = [r["summary"] for r in records if r.get("summary", {}).get("study") == task.plugin.id
                and r["summary"]["arm"] == arm]
    require(all(summary[k] == v for k, v in outcome.items()), "Recorded outcome changed")
    require(len(settled) == summary["calls"] and
            round(sum(r["cost"] for r in settled.values()), 8) == summary["usd"], "Call count or cost drift")
    stats = Counter(rejected=0, closers=0, output_limits=0)
    first, final, activity = [], [], []
    for actor in ACTORS:
        key = prefix + "2/" + actor
        calls = sorted(k for k in settled if k.startswith(key + "/"))
        require(calls and calls[0] == key + "/1" and len(calls) <= (1 if direct else 2), "Unexpected attempts")
        for stage in (1, 2):
            ident = prefix + f"{stage}/{actor}/1"
            if stage == 1 and records[0]["plan"].get("frozen"):
                continue
            expected = messages(task, actor, stage, board, direct=direct)
            require(prompts[ident]["prompt"] == [m.model_dump() for m in expected], "Unmatched first prompt")
        for k in calls:
            reply = settled[k]
            stats["output_limits"] += int(reply["finish"] == "max_tokens")
            parsed = parse_actions(reply["text"])
            if parsed.get("broken") or not reply["text"].strip():
                stats["rejected"] += 1
                stats["closers"] += int("closing" in parsed.get("error", ""))
        item = dict(actor=actor, measured=board[actor], attempts=len(calls), final=None)
        activity.append(item)
        if actor in valid:
            parsed = parse_actions(settled[calls[-1]]["text"])
            action, = parsed["actions"]
            path = task.rule.pattern.format(agent=actor)
            text, identity = space.shared.read_version(path)
            require(action.get("tool") == "fs_write" and action["args"]["path"] == path
                    and action["args"]["scope"] == "shared" and action["args"]["content"] == text
                    and identity.get("write_id"), "Stored bytes differ from final action")
            item["final"] = task.rule.proposal(task.rule.parse(text))[0]
            final.append(actor)
            if len(calls) == 1:
                first.append(actor)
    return dict(study=task.plugin.id, arm=arm, calls=len(settled), usd=summary["usd"], peak=summary["peak"],
                first=first, delivered=final, activity=activity, retries=sum("/2/" in k and k.endswith("/2") for k in settled),
                **stats, **outcome, winner=independent(task, space, outcome))


def audit(root):
    order = [(task, arm) for task in TASKS for arm in ("runner", "langgraph")]
    boards, _ = frozen_boards(root / "matched-decisions", order)
    report = {}
    for name in ("decisions", "delivery", "direct"):
        folder = root / ("matched-" + name)
        rows = [audit_trial(folder, task, arm, boards[task.plugin.id, arm], name == "direct")
                for task, arm in order]
        report[name] = dict(calls=sum(r["calls"] for r in rows), usd=round(sum(r["usd"] for r in rows), 8),
                            first=sum(len(r["first"]) for r in rows), valid=sum(r["submissions"] for r in rows),
                            trials=rows)
    total = round(sum(r["usd"] for r in report.values()), 8)
    require(total <= CAP, "Exceeded campaign estimate")
    return dict(model=SONNET, langgraph=version("langgraph"), estimated_usd=total, conditions=report)


if __name__ == "__main__":
    print(json.dumps(audit(ROOT / ".swarm-lab"), indent=2))
