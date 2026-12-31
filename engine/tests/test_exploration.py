import json
import os
from pathlib import Path

import pytest

from swarm_lab.experiments.discovery import SUBMISSION, weight_ratio
from swarm_lab.harness.campaign import campaigns
from swarm_lab.harness.exploration import Exploration


def test_settings_are_distinct_from_strategy_families():
    replay = Exploration(SUBMISSION, [])
    for actor, n in [("a", 1), ("b", 1), ("a", 1), ("b", 2), ("a", -1)]:
        replay.observe("tool_call", dict(agent_id=actor, round=1, ok=True, tool="audit_strategy",
                                        result=dict(a=n,b=-n,cost=731.56)))
    replay.observe("tool_call", dict(agent_id="b", round=2, tool="audit_strategy", ok=True, result={}))
    replay.observe("tool_call", dict(agent_id="b", round=2, tool="audit_strategy", ok=False))
    report = replay.report([], {})
    assert report["settings"] == 3 and report["families"] == 2
    assert report["rounds"] == [dict(tick=1, tests=5, new=3, new_family=2, own_repeat=1, peer_repeat=1)]
    assert report["omitted"] == 1 and "731.56" not in json.dumps(report)
    assert weight_ratio(dict(a=0, b=0)) == [0,0]


def test_no_retrospective_credit_or_cross_agent_citation():
    path = "strategies/a000.json"
    replay = Exploration(SUBMISSION, [path])
    replay.observe("tool_call", dict(agent_id="a001", round=1, tool="fs_read", ok=True,
                   result=dict(scope="shared", path=path, author="a002", write_id="old", read_ref="x")))
    replay.observe("file_write", dict(agent_id="a000", round=1, scope="shared", path=path, write_id="new", uses=["x"]))
    replay.observe("tool_call", dict(agent_id="a001", round=2, tool="audit_strategy", ok=True,
                   result=dict(a=1,b=2,cost=20)))
    file = dict(path=path, author="a000", write_id="new",
                text=json.dumps(dict(a=1,b=2,lesson="Shared evidence")))
    result = replay.report([file], dict(policy_trial=dict(agent="a000"),
        contribution_report=dict(items=[dict(state="submitted", path=path, write_id="old")])))
    proposal, = result["proposals"]
    assert proposal["first"] is None and not proposal["selected"]
    assert result["outputs"][0]["peers"] == []


@pytest.mark.skipif("SWARM_CAMPAIGN_ROOT" not in os.environ, reason="requires the recorded live study pair")
def test_live_exploration_replay():
    rows = {r["name"]:r for g in campaigns(Path(os.environ["SWARM_CAMPAIGN_ROOT"])) for r in g["rows"]}
    for key, expected in [("dispatch_search-0",(86,20,17,1)), ("dispatch_search-1",(63,17,14,1)),
                          ("fuel_economy-0",(20,17,11,5)), ("fuel_economy-1",(23,17,8,2))]:
        row = rows[key]
        e = row["exploration"]
        assert (row["measured"],e["settings"],e["families"],e["distinct_submissions"]) == expected
        assert sum(p["selected"] for p in e["proposals"]) == 1
        assert row["repeated"] == row["measured"] - e["settings"]
    best, = [p for p in rows["fuel_economy-1"]["exploration"]["proposals"] if p["selected"]]
    assert best["actor"] == "a000" and best["first"] == "a003"


def test_custom_measurements_replay_without_registration_or_result_text():
    replay = Exploration(None, [])
    for actor, attempt in [("b",1), ("a",2), ("a",3), ("a",1)]:
        replay.observe("tool_call", dict(agent_id=actor, round=1, ok=True, tool="tides",
                                        team_trial=dict(attempt=attempt)))
    report = replay.report([], {})
    assert report["settings"] == 2 and report["receipts"]
    assert report["rounds"] == [dict(tick=1, tests=4, new=2, repeat=2)]
    assert report["agents"]["a"]["tests"] == 3
