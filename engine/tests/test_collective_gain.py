"""The evaluation contract, with no model or simulated agent interactions."""
import json
from itertools import permutations
from pathlib import Path

import pytest


@pytest.fixture
def trial(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    import collective_gain
    from swarm_lab.experiments.registry import REGISTERED_STUDIES, TEAMWORK_PLUGINS
    prior = set(TEAMWORK_PLUGINS)
    yield collective_gain
    for key in set(TEAMWORK_PLUGINS) - prior:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def test_evidence_and_caps_are_matched(trial):
    from swarm_lab.sdk import preview

    cells = dict(trial.schedule())
    assert len(cells) == 26
    assert sum(round(c["budget_usd"] * 100) for c in cells.values()) <= 1500
    for key, cfg in cells.items():
        seed, size, policy = key.split("-")
        n = int(size)
        assert preview(**cfg)["config"]["n_agents"] == n
        assert (cfg["max_turn_lead"] == 2) == (policy == "window")
        assert (cfg["scheduling"] == "rounds") == (policy == "rounds")
        assert cfg["context_policy"]["final_barrier"] == (policy == "barrier")
        docs = cfg["context_documents"]
        assert set(cfg["tool_permissions"]) == {d["agents"][0] for d in docs}
        assert all(len(d["agents"]) == 1 for d in docs)
        assert sorted(line for d in docs for line in d["content"].splitlines()) == (
            cells[f"{seed}-1-solo"]["context_documents"][0]["content"].splitlines()
        )


def test_no_relaunch_after_partial_work_or_plan_change(tmp_path, trial):
    plan = {"old": {"cap": 1}, "next": {"cap": 1}}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (tmp_path / "old").mkdir()  # No receipt. Treat the entire allocation as spent.
    assert trial.pending(plan, [tmp_path]) == {"next": {"cap": 1}}
    with pytest.raises(ValueError, match="differs"):
        trial.pending({"old": {"cap": 2}}, [tmp_path])


def test_assignment_grader_requires_tie_break_correct_totals_and_alternative(trial):
    rows = [[1, 2, 4], [2, 2, 3], [3, 3, 2]]
    ranked = sorted((trial.rank(rows, perm), perm) for perm in permutations(range(3)))
    (worst, total), sites = ranked[0]
    (other_worst, other_total), alternative = ranked[-1]
    answer = dict(sites=sites, worst=worst, total=total, alternative=alternative,
                  other_worst=other_worst, other_total=other_total, reason="Lower maximum.")
    assert trial.assess(rows, json.dumps(answer)) == "pass"
    (tied, larger), worse = ranked[1]
    assert worst == tied and total < larger
    assert trial.assess(rows, json.dumps(answer | dict(sites=worse, total=larger))) == "suboptimal"
    for edits in (dict(other_total=-1), dict(worst=True), dict(sites=[0, True, 2]),
                  dict(sites=[0, 0, 2]), dict(reason=" "), dict(alternative=sites,
                  other_worst=worst, other_total=total)):
        assert trial.assess(rows, json.dumps(answer | edits)) != "pass"
    assert trial.assess(rows, "") == "missing"
    assert trial.assess(rows, "[") == "invalid"


def test_selection_has_equal_evidence_and_aggregate_limits(trial):
    import selection_study as case
    plan = case.plan()
    for seed in case.SEEDS:
        solo, swarm = [plan[f"{seed}-{arm}"] for arm in ("solo", "swarm")]
        independent = [plan[f"{seed}-candidate{i}"] for i in range(5)]
        assert all(dict(c, budget_usd=solo["budget_usd"]) == solo for c in independent)
        assert solo["context_documents"] == swarm["context_documents"]
        assert solo["context_documents"][0]["agents"] is None
        assert sum(round(c["budget_usd"]*100) for c in independent) == round(swarm["budget_usd"]*100) == 70
    assert case.select([b"bad", b'{"sites":[1,0]}', b'{"sites":[0,1]}']) == 1
    assert case.select([b'{"sites":[1,0]}', b'{"sites":[0,1]}', b'{"sites":[0,1]}']) == 1
    assert case.select([b'{"sites":[false]}', b'{}']) is None


def test_bulletin_requires_exact_reader_version_and_a_consistent_submission(trial, tmp_path):
    from swarm_lab.harness.workspace import SwarmSpace
    import revision_study as case
    space = SwarmSpace(tmp_path, ["a000", "a001"])
    space.write_shared("a001", case.OUTPUT, "first", round_index=1)
    version = space.shared.last_write(case.OUTPUT)["write_id"]
    args = {"_prior_reads": {case.OUTPUT: version}}
    assert case.latest_notice(args=args, space=space)["reviewed_write"] == version
    space.write_shared("a001", case.OUTPUT, "next", round_index=2)
    with pytest.raises(ValueError, match="current"):
        case.latest_notice(args=args, space=space)
    doc = dict(source="R2", venue="Cedar Hall", time="15:30", remaining=7, headline="Test",
               body="word " * 45, deadline=12)
    assert case.grade(json.dumps(doc))
    assert case.grade(json.dumps(dict(doc, deadline="12 March"))) is None
    for cfg in case.plan().values():
        assert [a for a, t in cfg["tool_permissions"].items() if "latest_notice" in t] == ["a000"]
        assert cfg["context_policy"]["require_final_approval"]
