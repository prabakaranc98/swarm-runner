"""Regression checks for the published study. No live dispatch. Private replay is optional."""

from collections import Counter
import json
from pathlib import Path
import re

import pytest

from audit import audit, pilot_summary
from extended_grants import extended_grants
from problems import TASKS
from protocol import compact

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "docs" / "evaluations" / "frameworks"
LOCAL = ROOT / ".swarm-lab" / "framework-main"


def test_public_data():
    summary = json.loads((PUBLIC / "scores.json").read_text())
    teams = summary["teams"]
    assert len({t["id"] for t in teams}) == len(teams) == 56
    assert Counter(t["arm"] for t in teams) == dict.fromkeys(
        ["runner", "camel", "agno", "langchain"], 14
    )
    for t in teams:
        assert len(t["timeline"]) == t["calls"]
        assert sum(mark == "error" for *_, mark in t["timeline"]) == sum(
            t["errors"].values()
        )
        active = peak = 0
        for _, delta in sorted(
            (time, delta)
            for _, _, start, seconds, _ in t["timeline"]
            for time, delta in ((start, 1), (start + seconds, -1))
        ):
            active += delta
            peak = max(active, peak)
        assert peak == t["peak"] and active == 0
        task = extended_grants() if t["task"] == "grantsXL" else TASKS[t["task"]]
        grade = task.score(t["answer"])
        assert compact(grade) == compact({k: t[k] for k in grade})
    assert sum(t["calls"] for t in teams) == 728
    assert sum(t["cost"] for t in teams) == pytest.approx(4.606132)
    assert set(summary).isdisjoint(["prompt", "text", "messages", "reason"])
    from render import render

    assert render(summary) == (PUBLIC / "teams.html").read_text()


@pytest.mark.skipif(
    not (LOCAL / "extension.json").exists(), reason="Requires private trial archive"
)
def test_private_replay():
    report = audit(LOCAL)
    report["pilot"] = pilot_summary(LOCAL.parent / "framework-trial")
    assert compact(report) == compact(json.loads((PUBLIC / "scores.json").read_text()))
    # Numeric fidelity only. This does not measure whether an agent used the facts correctly.
    tasks = {**TASKS, "grantsXL": extended_grants()}
    for team in report["teams"]:
        data = json.loads((LOCAL / team["id"] / "evidence.json").read_text())
        problem = tasks[team["task"]]
        for i, shard in enumerate(problem.shards):
            numbers = re.findall(r"\d+", shard.split("[", 1)[1])
            seen = re.findall(r"\d+", data["messages"][f"a{i}"]["text"])
            assert any(seen[j : j + len(numbers)] == numbers for j in range(len(seen)))


def test_replay_excluded_from_team_grades():
    data = json.loads((PUBLIC / "scores.json").read_text())
    replay = json.loads((PUBLIC / "replay.json").read_text())
    originals = {
        t["id"] + "/final/a0"
        for t in data["teams"]
        if t["task"] == "grantsXL" and t["pattern"] == "lead" and not t["exact"]
    }
    assert {r["key"] for r in replay["scores"]} == originals
    problem = extended_grants()
    assert all(
        problem.score(r["answer"])["exact"]
        and data["max_output"] < r["outputs"] <= replay["limit"]
        for r in replay["scores"]
    )
    total = (
        data["pilot"]["cost"]
        + sum(t["cost"] for t in data["teams"])
        + sum(r["cost"] for r in replay["scores"])
    )
    assert total == pytest.approx(4.941212)
    assert total <= 6
