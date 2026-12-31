"""Native teamwork repeat of the crew problem. No imposed manager, voting or turn script."""

import argparse
import asyncio
import json
from pathlib import Path

from scaling import MODEL, launch
from swarm_lab.sdk import preview, register_document
from team_compare.problems import TASKS


def grade(text):
    """Grade the decision, computed times and a genuinely inferior feasible alternative."""
    task = TASKS["assignment"]
    try:
        doc = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        return "Expected one JSON object."
    if not isinstance(doc, dict):
        return "Expected one JSON object."
    best = task.score(doc.get("sites"))
    other = task.score(doc.get("alternative"))
    if not best["exact"] or not other["feasible"] or other["rank"] <= best["rank"]:
        return "Verify feasibility, worst travel time and total. Compare with a strictly worse feasible assignment."
    if any(
        type(doc.get(k)) is not int or doc[k] != v
        for k, v in zip(
            ("worst", "total", "other_worst", "other_total"),
            best["rank"] + other["rank"],
        )
    ):
        return "Recompute both pairs of travel times."
    if not isinstance(doc.get("reason"), str) or not doc["reason"].strip():
        return "Explain the tradeoff."


def plan():
    task = TASKS["assignment"]
    study = register_document(
        "crew_team",
        output="dispatch.json",
        check=grade,
        goal=task.rules
        + " The five travel time rows are distributed among your teammates. "
        "Publish one shared dispatch.json with sites (optimal assignment), worst and total minutes, "
        "alternative (a strictly worse feasible assignment), other_worst, other_total and reason "
        "(a short explanation of why the plan wins). Both assignments are arrays in crew order. "
        "Use integer times. Another person should be able to verify the decision.",
    )
    actors = [f"a{i:03d}" for i in range(len(task.shards))]
    permissions = [
        "context_read",
        "plan_update",
        "work_list",
        "work_update",
        "inbox_read",
        "memory_write",
        "memory_read",
        "fs_read",
        "fs_list",
        "fs_write",
        "python",
    ]
    return dict(
        experiment=study,
        provider="anthropic",
        model=MODEL,
        purpose="work",
        scheduling="rounds",
        speak_policy="all",
        topology="broadcast_board",
        seed=81,
        n_agents=len(actors),
        concurrency=len(actors),
        rounds=4,
        max_tokens=3100,
        budget_tokens=450000,
        budget_usd=1.04,
        retry_attempts=1,
        context_policy=dict(
            fresh_board=True,
            retain_updates=True,
            retain_results=dict(python="stdout", context_read="content"),
            project_board=True,
            message_chars=3000,
            calls_per_turn=5,
            track_changes=True,
        ),
        shared_brief="Each person can open their own row with context_read using the ID assigned to them. "
        "Share relevant facts. Choose how to plan, divide work, verify and publish together. "
        "Check the actual shared version before claiming success. Pass when done.",
        context_documents=[
            dict(id=f"row{i}", title=f"Crew {i}", agents=[a], content=task.shards[i])
            for i, a in enumerate(actors)
        ],
        agent_goals={
            a: f"Your private context_read document ID is row{i}."
            for i, a in enumerate(actors)
        },
        tool_permissions={a: permissions.copy() for a in actors},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    cfg = plan()
    print(preview(**cfg)["estimate"], flush=True)
    if parser.parse_args().live:
        asyncio.run(launch({"crew": cfg}, Path(".swarm-lab/team-assignment"), 1))
