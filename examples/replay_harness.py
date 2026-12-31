"""Compare saved observations and interaction envelopes offline, emitting counts only."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from swarm_lab.harness.agent_turn import parse_actions
from swarm_lab.harness.interactions import INTERACTIONS
from swarm_lab.harness.memory import compress_memory
from swarm_lab.harness.types import AgentState


def interactions(batch):
    # Reference filtering needs a fitted prompt. Only compare interaction payloads.
    return [{k: v for k, v in a.items() if k != "uses"} for a in batch if a["action"] in INTERACTIONS]


def context_pressure(db, run):
    counts = Counter()
    for raw, in db.execute("SELECT payload_json FROM events WHERE run_id=? AND kind='prompt'", (run,)):
        row = json.loads(raw)
        ctx = row.get("context")
        if not ctx:
            counts["unmeasured"] += 1
            continue
        counts["measured"] += 1
        counts["with_partial_message"] += "excerpt" in row.get("message_inputs", {}).values()
        counts["with_repeat"] += bool(ctx.get("repeated_reads"))
        if "prompt_clipped" in ctx:
            counts["directly_measured"] += 1
            for field in ("prompt_clipped", "feedback_shortened", "pressure_shown"):
                counts[field] += int(ctx.get(field, 0))
        elif ctx["assembled_chars"] > ctx["fitted_chars"]:
            counts["legacy_gaps"] += 1
            # Historical limits for this campaign. A request reserved at most
            # 1,600 of at least 12,000 characters. An optional plan may be omitted.
            if ctx["assembled_chars"] <= 12000 - 1600 and not row.get("plan_input"):
                counts["legacy_gaps_inside_minimum_budget"] += 1
    return counts


def compare_memory(db, run, limit):
    counts = Counter()
    for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='memory'", (run,)):
        row = json.loads(raw)
        before, after = row.get("before"), row.get("memory")
        # The old trace kept just the last six entries. Skip ambiguous, clipped windows.
        if not before or not after or len(before) > 6 or before[0] != after[0]:
            counts["incomplete"] += 1
            continue
        counts["snapshots"] += 1
        actor = AgentState(id=row["agent_id"], role="", private_goal="", incentive="shared",
                           stance="", memory=before)
        replay = compress_memory(actor, limit)["kept"]
        observations = Counter(x for x in before[1:] if not x.startswith("summary:"))
        counts["observations"] += observations.total()
        for label, items in (("recorded", after), ("replayed", replay)):
            counts[label + "_retained"] += (observations & Counter(items[1:])).total()
            counts[label + "_entries"] += len(items)
            counts[label + "_characters"] += sum(map(len, items))
            counts[label + "_over_limit"] += int(len(items) > limit)
    return counts


def compare_interactions(db, run, permissions):
    counts = Counter()
    for actor, raw in db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? AND kind='reply'", (run,)):
        row = json.loads(raw)
        counts["replies"] += 1
        if not row.get("normalized") or row.get("provider_text_truncated") or not row.get("provider_text"):
            counts["unavailable"] += 1
            continue
        actions = interactions(json.loads(row["text"])["actions"])
        if not actions:
            continue
        counts["eligible"] += 1
        counts.update(a["action"] for a in actions)
        result = parse_actions(row["provider_text"], tools=frozenset(permissions.get(actor, ())), shorthand=True)
        if result.get("broken"):
            counts["rejected"] += 1
            continue
        counts["matched" if actions == interactions(result["actions"]) else "changed"] += 1
    return counts


def replay_archive(path):
    totals = Counter()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for run, raw in db.execute("SELECT id,config_json FROM runs"):
            config = json.loads(raw)
            if config["provider"] != "mock":
                totals.update(compare_interactions(db, run, config.get("tool_permissions") or {}))
    return totals


def replay(root):
    memory, actions, pressure = Counter(), Counter(), Counter()
    runs = 0
    for spec in json.loads((root / "campaign-index.json").read_text()):
        for key in spec["runs"]:
            path = root / spec["directory"] / key / "runs.sqlite"
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                for run, raw, status in db.execute("SELECT id,config_json,status FROM runs"):
                    config = json.loads(raw)
                    if status not in {"completed", "failed", "budget_exhausted"} or config["provider"] == "mock":
                        continue
                    runs += 1
                    memory.update(compare_memory(db, run, config["memory_limit"]))
                    actions.update(compare_interactions(db, run, config.get("tool_permissions") or {}))
                    pressure.update(context_pressure(db, run))
    return dict(runs=runs, memory=memory, interactions=actions, context=pressure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab"))
    parser.add_argument("--archive", type=Path, help="Optional older runs database for interaction coverage")
    args = parser.parse_args()
    report = replay(args.root)
    if args.archive:
        report["archive_interactions"] = replay_archive(args.archive)
    print(json.dumps(report, indent=2))
