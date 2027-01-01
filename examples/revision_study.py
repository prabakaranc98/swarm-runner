"""An original newsletter assignment with a correction released after a draft is read."""
import argparse
import asyncio
import json
from pathlib import Path

from scaling import MODEL, launch
from swarm_lab.sdk import ToolSpec, preview, register_document

OUTPUT = "notice.json"
CHANGE = ("Bulletin R2 supersedes R1. The library repair cafe moved to Cedar Hall at 15:30 on "
          "14 March. Capacity is now 24 places with 17 reserved. Reserve by 12 March. "
          "All other R1 terms still apply.")
ORIGINAL = ("Bulletin R1: the 14 March repair cafe is at Oak Hall at 14:00. Capacity 30, "
            "17 reserved. Bring one small appliance. Entry is free. Reserve by 13 March.")


def grade(raw):
    try:
        row = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return "Submit one JSON object."
    if not isinstance(row, dict):
        return "Submit one JSON object."
    expected = {"source": "R2", "venue": "Cedar Hall", "time": "15:30", "remaining": 7,
                "deadline": "12 March"}
    if any(type(row.get(k)) is not type(v) or row[k] != v for k, v in expected.items()):
        return "Confirm the latest bulletin after a draft exists. Check logistics and arithmetic."
    if any(not isinstance(row.get(k), str) or not row[k].strip() for k in ("headline", "body")):
        return "Provide a headline and reader-facing body."
    if not 45 <= len(row["body"].split()) <= 110:
        return "Check the body length."
    return None


def latest_notice(*, args, space, **kwargs):
    version = space.shared.last_write(OUTPUT).get("write_id")
    if not version or args.get("_prior_reads", {}).get(OUTPUT) != version:
        raise ValueError("Open the current shared notice.json with fs_read first. Wait for the result.")
    return {"reviewed_write": version, "bulletin": CHANGE}


def register():
    return register_document(
        "notice_revision", output=OUTPUT, check=grade,
        tools=(ToolSpec("latest_notice", latest_notice, "private",
                        "After reading a shared draft, call with {} for the editor's latest correction.",
                        effect="local_read", prior_reads=True, reference_field="bulletin"),),
        goal="Write a useful local newsletter item for a first-time visitor to a fictional repair cafe. "
             + ORIGINAL + " Publish an initial notice.json to unlock a correction. Only the bulletin reader "
             "can retrieve the correction with latest_notice after reading the shared draft. "
             "Submit one corrected notice.json with source (bulletin ID), venue, time (HH:MM), "
             "remaining (integer unreserved places), deadline (a string formatted as D March, with the month spelled out), headline and body. "
             "In 45 to 110 words the body must give current date, location, time, availability, cost, "
             "what to bring and reservation deadline. Avoid invented details or obsolete logistics.",
    )


def options(study, n, retain):
    agents = [f"a{i:03d}" for i in range(n)]
    tools = ["fs_read", "fs_write", "fs_list", "work_list", "work_update", "plan_update",
             "inbox_read", "memory_read", "memory_write"]
    return dict(experiment=study, provider="anthropic", model=MODEL, purpose="work",
                n_agents=n, concurrency=n, seed=711, rounds=4, scheduling="rounds", speak_policy="all",
                topology="broadcast_board", max_tokens=1200, budget_usd=.60, budget_tokens=360000,
                retry_attempts=1, shared_brief="Choose your own coordination and editing strategy. "
                "The bulletin reader is a000. Cite exact evidence references in uses when applying corrections. "
                "There are three work rounds and one independent check. "
                'For a JSON file use a single action like '
                '{"action":"tool","tool":"fs_write","args":{"scope":"shared","path":"file.json",'
                '"content":{"field":"value"}}} with exactly three closing braces. '
                "Choose the actual path and fields from the goal.",
                agent_goals={"a000": "You have latest_notice. Share the update with your peers."},
                tool_permissions={a: tools + (["latest_notice"] if a == "a000" else []) for a in agents},
                context_policy=dict(project_board=True, track_changes=True, response_round=True, peer_critique=True,
                                    final_check=True, require_final_approval=True, review_reference=ORIGINAL+" "+CHANGE,
                                    retain_updates=retain, fresh_board=True, calls_per_turn=3, message_chars=2600))


def plan():
    study = register()
    return {f"notice-{n}-{int(retain)}": options(study, n, retain)
            for n in (5, 6, 7) for retain in ((True, False) if n % 2 else (False, True))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab/release-repair/clarified"))
    args = parser.parse_args()
    cells = plan()
    cents = sum(round(preview(**cfg)["budget_usd"] * 100) for cfg in cells.values())
    print(len(cells), "cells, cap in USD cents", cents, flush=True)
    if args.live and cents <= 360:
        asyncio.run(launch(cells, args.root, 2))
