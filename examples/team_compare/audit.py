"""Offline trace audit. Export only scores and timing, never private board or model text."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from problems import TASKS, ACTORS
from random import Random
from extended_grants import extended_grants
from protocol import compact, request, decode, decision, waves


def require(condition, label):
    if not condition:
        raise ValueError(label)


def digest(text):
    return sha256(text.encode()).hexdigest()


def rows(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


def journal(root, plan):
    pending, calls = {}, {}
    spent = 0
    for event in rows(root / "usage.jsonl"):
        key = event["key"]
        if event["event"] == "start":
            require(key not in pending and key not in calls, f"Duplicate {key}")
            pending[key] = event
            require(
                spent + sum(x["reserve"] for x in pending.values())
                <= plan["cap"] + 1e-9,
                "Budget",
            )
            continue
        require(event["event"] == "end" and key in pending, f"Unexpected {key}")
        start = pending.pop(key)
        require(
            digest(start["prompt"]) == start["digest"] == event["digest"],
            f"Input {key}",
        )
        require(
            event["model"] == plan["model"]
            and start["time"] <= event["started"] <= event["time"],
            key,
        )
        amount = (2 * event["inputs"] + 10 * event["outputs"]) / 1e6
        require(
            0 < event["outputs"] <= plan["max_output"]
            and event["inputs"] > 0
            and abs(amount - event["cost"]) < 1e-9
            and amount <= start["reserve"],
            f"Usage {key}",
        )
        spent += amount
        calls[key] = event
    require(not pending, "Unsettled model calls")
    return calls


def replay(root, case, calls, tasks=TASKS):
    task = tasks[case["task"]]
    pattern = case["pattern"]
    board = {"priority": case["priority"]} if pattern == "vote" else {}
    durations = []
    records = []
    failures = Counter()
    timeline = []
    previous = 0
    for stage, actors in waves(pattern):
        file = root / case["id"] / (stage + ".json")
        wave = json.loads(file.read_text())
        require(
            wave["stage"] == stage and previous <= wave["started"] <= wave["ended"],
            str(file),
        )
        previous = wave["ended"]
        durations.append(previous - wave["started"])
        messages, errors = {}, {}
        for actor in actors:
            key = f"{case['id']}/{stage}/{actor}"
            event = calls.pop(key)
            records.append(event)
            require(
                wave["started"] <= event["started"] <= event["time"] <= previous, key
            )
            require(
                event["digest"] == digest(request(task, pattern, stage, actor, board)),
                f"Board drift {key}",
            )
            value, error = decode(event["text"], stage, task, board.get("propose", {}))
            if event["finish"] == "max_tokens":
                error = "output_limit"
            else:
                require(event["finish"] == "end_turn", f"Unexpected stop {key}")
            if error:
                errors[actor] = error
            else:
                messages[actor] = value
            mark = "error" if error else "delivered"
            if not error and "answer" in value:
                mark = "exact" if task.score(value["answer"])["exact"] else "miss"
            if not error and "pick" in value:
                mark = value["pick"]
            timeline.append(
                [
                    actor,
                    stage,
                    round(event["started"] - records[0]["started"], 3),
                    round(event["time"] - event["started"], 3),
                    mark,
                ]
            )
        # An adapter rejection of a valid model answer must be investigated separately.
        require(
            compact(messages) == compact(wave["messages"]) and errors == wave["errors"],
            f"Delivery {file}",
        )
        failures.update(errors.values())
        board[stage] = messages
    offset = min(r[2] for r in timeline)
    for r in timeline:
        r[2] = round(r[2] - offset, 3)
    active = peak = 0
    for _, delta in sorted(
        (r[k], d) for r in records for k, d in (("started", 1), ("time", -1))
    ):
        active += delta
        peak = max(peak, active)
    result = dict(
        **case,
        **decision(task, pattern, board),
        calls=len(records),
        peak=peak,
        seconds=round(sum(durations), 3),
        errors=dict(failures),
        **{
            k: round(sum(r[k] for r in records), 8)
            for k in ("cost", "inputs", "outputs")
        },
    )
    return result, timeline


def extension_plan(base):
    rng = Random("grantsXL.2")
    cases = []
    for pattern in ("lead", "vote"):
        arms = sorted({c["arm"] for c in base["cases"]})
        rng.shuffle(arms)
        priority = list(ACTORS)
        rng.shuffle(priority)
        for arm in arms:
            cases.append(
                dict(
                    id=f"grantsXL-{pattern}-2-{arm}",
                    arm=arm,
                    task="grantsXL",
                    pattern=pattern,
                    rep=2,
                    priority=priority,
                )
            )
    task = extended_grants()
    return dict(
        cases=cases,
        base=digest(compact(base)),
        problem=digest(compact([task.rules, task.shards])),
        implementation={
            n: digest(Path(__file__).with_name(n).read_text())
            for n in ["extend.py", "extended_grants.py", "audit.py"]
        },
    )


def audit(root):
    plan = json.loads((root / "plan.json").read_text())
    for name in ("run", "adapters", "protocol", "problems"):
        file = Path(__file__).with_name(name + ".py")
        require(
            plan["implementation"][file.name] == digest(file.read_text()),
            "Source drift " + name,
        )
    require(
        plan["problems"]
        == {k: digest(compact([v.rules, v.shards])) for k, v in TASKS.items()},
        "Changed task",
    )
    tasks = dict(TASKS)
    extra = root / "extension.json"
    if extra.exists():
        block = json.loads(extra.read_text())
        require(block == extension_plan(plan), "Extension drift")
        tasks["grantsXL"] = extended_grants()
        plan["cases"].extend(block["cases"])
        plan["implementation"].update(block["implementation"])
        plan["problems"]["grantsXL"] = block["problem"]
    calls = journal(root, plan)
    results = {}
    for row in rows(root / "results.jsonl"):
        require(row["id"] not in results, "Duplicate team")
        results[row["id"]] = row
    teams = []
    for case in plan["cases"]:
        actual, timeline = replay(root, case, calls, tasks)
        require(
            compact(actual) == compact(results.pop(case["id"])), f"Score {case['id']}"
        )
        teams.append({**actual, "timeline": timeline})
    require(not results and not calls, "Unmatched events")
    return {
        **{
            k: plan[k]
            for k in (
                "model",
                "versions",
                "max_output",
                "engine",
                "implementation",
                "problems",
                "cap",
            )
        },
        "teams": teams,
    }


def pilot_summary(root):
    plan = json.loads((root / "plan.json").read_text())
    calls = journal(root, plan)
    return dict(
        limit=plan["max_output"],
        calls=len(calls),
        cost=round(sum(e["cost"] for e in calls.values()), 6),
        stops=Counter(
            e["key"].split("/")[1] + "/" + e["finish"] for e in calls.values()
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pilot", type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    summary = audit(args.root)
    if args.pilot:
        summary["pilot"] = pilot_summary(args.pilot)
    if args.export:
        args.export.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    for expanded in (False, True):
        block = [t for t in summary["teams"] if (t["task"] == "grantsXL") == expanded]
        if not block:
            continue
        print("Changed-input repeat" if expanded else "Original matrix")
        for group in ("arm", "task", "pattern"):
            for label in sorted({t[group] for t in block}):
                matches = [t for t in block if t[group] == label]
                print(
                    label,
                    len(matches),
                    {
                        k: round(sum(t[k] for t in matches), 6)
                        for k in (
                            "exact",
                            "correct_candidates",
                            "lost_correct",
                            "calls",
                            "cost",
                        )
                    },
                )
