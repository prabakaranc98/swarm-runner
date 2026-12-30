"""Host invariants and read-only replays. No model stubs or generated agent actions."""
import json
from pathlib import Path
import os
from contextlib import closing
import sqlite3

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.contributions import ContributionBoard, ContributionRule, writers
from swarm_lab.harness.manager import _validate_recovery_capabilities
from swarm_lab.harness.study_scheduler import StudyRecoveryError
from swarm_lab.harness.workspace import SwarmSpace, Workspace
from swarm_lab.harness.teamwork import teamwork_metrics


def study(**changes):
    return resolve_run_config({**dict(experiment="dispatch_search", provider="openai", n_agents=10,
                                      rounds=1, purpose="work", min_contributors=10), **changes})


@pytest.mark.parametrize("mode", ["rounds", "independent"])
def test_capacity_uses_authorized_and_scheduled_writers(mode):
    with pytest.raises(ValueError, match="1 scheduled"):
        study(scheduling=mode, speak_policy="round_robin")
    with pytest.raises(ValueError, match="9 scheduled"):
        study(scheduling=mode, tool_permissions={"a001":["fs_read"]})
    cfg = study(scheduling=mode, speak_policy="random_subset", rounds=2, min_contributors=3,
                tool_permissions={"a002":["fs_read"]})
    agents = get_teamwork_plugin(cfg.experiment).build_agents(cfg)
    permissions = {a.id: cfg.tool_permissions.get(a.id, ["fs_write"]) for a in agents}
    assert writers(cfg, agents, permissions) == ["a000","a001","a003"]


def test_reviews_cannot_supply_guaranteed_writer_slots():
    with pytest.raises(ValueError, match="2 scheduled"):
        study(experiment="fuel_economy", staged_review=True, rounds=4, repair_rounds=1,
              speak_policy="round_robin")
    with pytest.raises(ValueError, match="individual submissions"):
        study(experiment="newsletter")


def test_old_unrelated_checkpoint_resumes_without_loosening_explicit_minimum():
    config = study(experiment="newsletter", scheduling="independent", min_contributors=None)
    saved = config.model_dump(mode="json")
    saved.pop("min_contributors")
    _validate_recovery_capabilities(config, {"config":saved})
    explicit = study(scheduling="independent")
    snapshot = explicit.model_dump(mode="json")
    snapshot["min_contributors"] = 9
    with pytest.raises(StudyRecoveryError, match="different run configuration"):
        _validate_recovery_capabilities(explicit, {"config":snapshot})


def test_unrelated_measurements_use_current_content_and_identity(tmp_path):
    shared = Workspace(tmp_path)
    # A different primitive and format with no study-specific runtime branch.
    rule = ContributionRule("survey/{agent}.txt", "measure", "Publish the measured number.", int)
    board = ContributionBoard(shared, rule, ["alice","bob"], 2)
    assert board.context("alice", writable=True)[1].path == "survey/alice.txt"
    assert board.context("alice", writable=False)[1] is None
    shared.write("survey/alice.txt","1",agent_id="bob",round_index=1)
    shared.write("survey/bob.txt","missing",agent_id="bob",round_index=1)
    assert [i["state"] for i in board.report()["items"]] == ["wrong author","invalid"]
    # An independently opened workspace must also invalidate cached state.
    second = Workspace(tmp_path,initialize=False)
    second.write("survey/alice.txt","1",agent_id="alice",round_index=2)
    assert board.context("alice", writable=True)[1] is None
    second.write("survey/bob.txt","1",agent_id="bob",round_index=2)
    assert board.report()["met"]
    second.resolve("survey/bob.txt").write_text("2")
    assert board.report()["items"][1]["state"] == "unverified"
    assert not board.report()["met"]


def test_participation_is_distinct_from_quality_and_review():
    obs = dict(deliverable={"state":"present"}, acceptance={"accepted":True},
               contribution_report={"met":False}, objective_result={"passed":True})
    def passed():
        return teamwork_metrics(agents=[],observation=obs,message_volume=0,tokens=0,cost_usd=0,rounds_completed=1).task_success
    assert not passed()
    obs["contribution_report"]["met"] = True
    assert passed()
    obs["objective_result"]["passed"] = False
    assert not passed()


def test_prompt_summary_is_bounded_at_scale(tmp_path):
    roster = [f"a{i:03d}" for i in range(1000)]
    rule = ContributionRule("survey/{agent}.txt","measure","Post results.", int)
    board = ContributionBoard(Workspace(tmp_path), rule, roster, 900)
    notice, target = board.context("a999", writable=True)
    assert len(notice) < 500 and "992 more" in notice and target.path in notice


@pytest.mark.parametrize("run", os.getenv("SWARM_CONTRIBUTION_IDS","").split())
def test_original_submissions_match_saved_result_and_prompt_visibility(run):
    root = Path(__file__).resolve().parents[1] / "data"
    with closing(sqlite3.connect((root/"runs.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        raw, saved = db.execute("""SELECT config_json,payload_json FROM runs JOIN teamwork_artifacts ON id=run_id
            WHERE id=? AND finished_at IS NOT NULL""", (run,)).fetchone()
        cfg, obs = json.loads(raw), json.loads(saved)
        assert cfg["provider"] != "mock"
        plugin = get_teamwork_plugin(cfg["experiment"])
        ids = sorted(cfg["agent_models"])
        space = SwarmSpace(root / "workspaces" / run, ids, initialize=False)
        report = ContributionBoard(space.shared, plugin.contribution_rule, ids, len(ids)).report()
        assert report["submitted"] == len(obs.get("policies", obs.get("regression_models")))
        if cfg.get("min_contributors"):
            assert obs["contribution_report"] == report
            reached = set()
            for actor, payload in db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? AND kind='prompt'", (run,)):
                if any("Verified public submissions:" in m["content"] for m in json.loads(payload)["messages"]):
                    reached.add(actor)
            assert reached == set(ids)
        else:
            assert "contribution_report" not in obs
