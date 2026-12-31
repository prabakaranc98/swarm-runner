"""Offline contract checks. Run with the optional comparison dependencies installed."""

from collections import Counter
from itertools import combinations, permutations

import pytest

from problems import ACTORS, TASKS
from protocol import compact, decision, decode, request, waves
from run import ARMS, Budget, log, manifest, read, schedule


@pytest.mark.parametrize(
    "task,choices,expected,baseline",
    [
        ("assignment", permutations(range(5)), (7, 27), (13, 35)),
        ("grants", combinations(range(8), 3), (-9, -54), (-5, -67)),
        ("reconciliation", [[9, 18, 0, 8, 2]], (0,), (2,)),
    ],
)
def test_scores(task, choices, expected, baseline):
    t = TASKS[task]
    scores = [t.score(list(c)) for c in choices]
    assert min(s["rank"] for s in scores if s["feasible"]) == t.optimum == expected
    assert t.score(t.baseline)["rank"] == baseline
    assert not t.score(None)["exact"]
    assert not t.score([True] * t.width)["feasible"]


def test_feasibility():
    assert not TASKS["assignment"].score([0, 1, 2, 3, 3])["feasible"]
    for choice in [[1, 6, 2], [0, 0, 2], [2, 3, 5], [-1, 2, 4]]:
        assert not TASKS["grants"].score(choice)["feasible"]
    assert not TASKS["reconciliation"].score([9, 18, 0, 9, 2])["feasible"]


def test_vote():
    task = TASKS["grants"]
    board = dict(
        evidence={},
        priority=list(ACTORS),
        ballot={},
        propose={
            "a0": {"answer": [4, 5, 7]},
            "a1": {"answer": [0, 3, 4]},
            "a2": {"answer": [3, 4, 0]},
        },
    )
    board["ballot"] = {"a0": {"pick": "a0"}, "a1": {"pick": "a1"}}
    row = decision(task, "vote", board)
    assert row["answer"] is None and row["lost_correct"]
    board["ballot"].update(a2={"pick": "a1"}, a3={"pick": "a0"})
    row = decision(task, "vote", board)
    assert row["tie"] and row["picked"] == "a0" and row["self_votes"] == 2
    assert row["distinct"] == 2 and row["lost_correct"]
    board["priority"].reverse()
    assert decision(task, "vote", board)["exact"]


def test_ordering():
    def changes(task, first, last):
        return decision(
            TASKS[task],
            "lead",
            dict(
                evidence={},
                draft={"a0": {"answer": first}},
                review={},
                final={"a0": {"answer": last}},
            ),
        )["changed"]

    assert not changes("grants", [0, 3, 4], [3, 4, 0])
    assert changes("assignment", [4, 0, 2, 3, 1], [4, 0, 3, 2, 1])


def test_input_visibility():
    for task in TASKS.values():
        for i, actor in enumerate(ACTORS):
            prompt = request(task, "lead", "evidence", actor, {})
            assert [s in prompt for s in task.shards] == [j == i for j in range(5)]
            assert "shared-fact" in request(
                task,
                "lead",
                "review",
                actor,
                {"evidence": {"a1": {"text": "shared-fact"}}},
            )


def test_action_validation():
    task = TASKS["grants"]

    def check(stage, args):
        return decode(
            compact(dict(action="tool", tool="submit", args=args)),
            stage,
            task,
            {"a1": {}},
        )[1]

    assert decode('{"x":0,"x":1}', "draft", task, {})[1] == "invalid_json"
    assert check("ballot", dict(pick="a0", reason="check")) == "invalid_arguments"
    assert check("ballot", dict(pick="a1", reason="check")) is None
    assert (
        check("draft", dict(answer=[True, 3, 4], reason="check")) == "invalid_arguments"
    )
    assert check("evidence", dict(text="x" * 321)) == "invalid_note"


def test_coverage():
    cases = schedule()
    assert manifest()["cases"] == cases
    assert len(set(c["id"] for c in cases)) == 48
    for i in range(0, len(cases), len(ARMS)):
        block = cases[i : i + len(ARMS)]
        assert {c["arm"] for c in block} == set(ARMS)
        assert (
            len(
                {
                    (c["task"], c["pattern"], c["rep"], tuple(c["priority"]))
                    for c in block
                }
            )
            == 1
        )
    assert Counter(
        sum(len(group) for _, group in waves(c["pattern"])) for c in cases
    ) == {11: 24, 15: 24}


def test_journal(tmp_path):
    path = tmp_path / "usage.jsonl"
    budget = Budget(path, 1)
    budget.admit("key", "one\u2028two", 10)
    assert read(path)[0]["prompt"] == "one\u2028two"
    with pytest.raises(RuntimeError, match="Unsettled"):
        Budget(path, 1)
    with pytest.raises(ValueError, match="Duplicate"):
        budget.admit("key", "two", 10)
    log(path, dict(event="end", key="key", cost=0.001))
    with pytest.raises(ValueError, match="Duplicate"):
        Budget(path, 1).admit("key", "three", 10)
    with pytest.raises(RuntimeError, match="Admission"):
        Budget(path, 0.001).admit("next", "next", 10)


def test_changed_input_block():
    from extended_grants import extended_grants
    from audit import extension_plan

    task = extended_grants()
    scores = [task.rank(ids) for ids in combinations(range(14), 5)]
    assert len(scores) == 2002 and scores.count(None) == 856
    assert min(x for x in scores if x) == task.optimum == (-42, -239)
    assert task.rank(task.baseline) == (-38, -242)
    plan = manifest()
    extension = extension_plan(plan)
    assert extension == extension_plan(plan)
    assert len(extension["cases"]) == 8
    assert {c["id"] for c in extension["cases"]}.isdisjoint(
        c["id"] for c in plan["cases"]
    )
    for pattern in ["vote", "lead"]:
        assert {c["arm"] for c in extension["cases"] if c["pattern"] == pattern} == set(
            ARMS
        )


def test_replay_rejects_unsettled_or_duplicate_usage(tmp_path):
    from audit import journal

    path = tmp_path / "usage.jsonl"
    plan = {"cap": 1}
    start = dict(event="start", key="paid", reserve=0.01)
    log(path, start)
    with pytest.raises(ValueError, match="Unsettled"):
        journal(tmp_path, plan)
    log(path, start)
    with pytest.raises(ValueError, match="Duplicate"):
        journal(tmp_path, plan)
