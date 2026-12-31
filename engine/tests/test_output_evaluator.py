"""Host contracts and optional offline replay of the original paid trials."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.mpg import FuelEconomy, candidates
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.acceptance import evaluate
from swarm_lab.harness.capabilities import resolve_capabilities
from swarm_lab.harness.output_evaluator import LEGACY_VERSION, VERSION, evidence, validate_review
from swarm_lab.harness.repair import plan_corrections
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import teamwork_metrics
from swarm_lab.harness.workspace import SwarmSpace


def test_review_is_an_opt_in_capability():
    plugin = FuelEconomy()
    base = dict(experiment=plugin.id, provider="openai", purpose="work", n_agents=3, rounds=3)
    for enabled in (False, True):
        config = resolve_run_config(dict(base, staged_review=enabled))
        inventory = resolve_capabilities(plugin, config, ["a000"])
        assert ("peer_check" in inventory.permissions["a000"]) == enabled
    with pytest.raises(ValueError, match="peer reviewers"):
        resolve_run_config(dict(base, staged_review=True, n_agents=2))
    with pytest.raises(ValueError, match="Unknown tool"):
        resolve_run_config(dict(base, tool_permissions={"a000": ["peer_check"]}))


def test_missing_contribution_clears_only_on_authentic_write(tmp_path):
    study = FuelEconomy()
    space = SwarmSpace(tmp_path, ["a000"])
    path = study.pending_contribution(space, "a000").path
    model = json.dumps(dict(features=["year"], ridge=1, radius=7, reason="Compare a temporal feature."))
    space.write_shared("a000", path, model, round_index=1)
    assert study.pending_contribution(space, "a000") is None
    space.shared.resolve(path).write_text(model + " ")
    assert not candidates(space)
    assert study.pending_contribution(space, "a000").path == path


def test_unstarted_contribution_respects_available_tools():
    from swarm_lab.harness.agent_turn import Contribution, contribution_hint
    target = Contribution("measurements.csv", "sample_rows", "Save measured data.")
    assert "No successful sample_rows" in contribution_hint(target, [], 4, {"sample_rows"})
    assert "request a handoff" in contribution_hint(target, [], 4, set())
    assert contribution_hint(target, [], 0, {"sample_rows"}) is None
    assert contribution_hint(None, [], 4, {"sample_rows"}) is None


@pytest.mark.parametrize("run", os.getenv("SWARM_UNSTARTED_ID", "").split())
def test_replay_unstarted_submission_before_review(run):
    from swarm_lab.harness.agent_turn import contribution_hint
    root = Path(__file__).resolve().parents[1] / "data"
    with closing(sqlite3.connect((root / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        config = json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
        actor = "a006"
        tools = [json.loads(row[0])["tool"] for row in db.execute("""SELECT payload_json FROM events
            WHERE run_id=? AND kind='tool_call' AND agent_id=? AND json_extract(payload_json,'$.round')<=2
            ORDER BY seq""", (run,actor))]
        assert tools == ["mpg_data"]
        space = SwarmSpace(root / "workspaces" / run, list(config["agent_models"]), initialize=False)
        target = FuelEconomy().pending_contribution(space, actor)
        assert target.path in contribution_hint(target, [], 10, config["tool_permissions"][actor])
        assert not FuelEconomy().pending_contribution(space, "a005")


def test_stale_selection_is_actionable_even_without_objections(tmp_path):
    study = FuelEconomy()
    space = SwarmSpace(tmp_path, ["a000"])
    space.write_shared("a000", "models/a000.json", json.dumps(dict(
        features=["year"], ridge=1, radius=7, reason="Compare a temporal feature.")), round_index=1)
    space.write_shared("a000", "report.md", "Selected a000 at 0\n" + "Evidence. " * 12, round_index=1)
    gate = evaluate(study.criteria, space, [], study.required_artifact_report(space), policy=study.review_policy)
    assert gate["checks"][0]["state"] == "changes"
    assert study.selection(candidates(space)[0]) in gate["checks"][0]["criterion"]
    jobs, blocked = plan_corrections(gate, {"a000": {"fs_read", "fs_write"}})
    assert not blocked and jobs["a000"].targets[0].path == "report.md"


def test_delivery_peer_review_and_performance_are_separate():
    obs = dict(deliverable={"state": "present"}, acceptance={"accepted": True})
    def passed():
        return teamwork_metrics(agents=[], observation=obs, message_volume=0, tokens=0,
                                cost_usd=0, rounds_completed=1).task_success
    assert passed()
    obs["objective_result"] = {"passed": False}
    assert not passed()
    obs["objective_result"] = {"passed": True}
    assert passed()
    obs["acceptance"]["accepted"] = False
    assert not passed()


def test_review_is_bound_to_snapshot_and_keeps_failed_attempts(tmp_path):
    with closing(RunStore(tmp_path / "runs.sqlite")) as store:
        key = store.reserve_output_review("study", "abc", 0.1)
        assert store.output_review("study", "abc") is None
        store.settle_output_review(key, 0.02, {"version": "v1"})
        store.settle_output_review(key, 0.07, {"version": "v2"})
        store.settle_output_review(store.reserve_output_review("study", "abc", 0.1), 0.01)
        assert store.output_review("study", "abc") == {"version": "v1"}
        assert store.output_review("study", "def") is None


@pytest.mark.parametrize("run", os.getenv("SWARM_EVALUATOR_IDS", "").split())
def test_replay_measured_submissions_and_model_quotes(run):
    root = Path(__file__).resolve().parents[1] / "data"
    with closing(sqlite3.connect((root / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        messages, sources, meta = evidence(db, run, root / "workspaces")
        assert len(messages) == 2
        coordination = json.loads(sources["coordination"])
        assert coordination["first_answered_system_prompt"]["common_goal"] == {"expected":10,"exact":10}
        assert coordination["agents_with_answered_prompt"] == 10
        payload = db.execute("""SELECT payload_json FROM output_reviews WHERE run_id=? AND snapshot=?
            AND payload_json IS NOT NULL ORDER BY id DESC LIMIT 1""", (run,meta["snapshot"])).fetchone()
        recorded = json.loads(payload[0])
        assert meta["version"] == VERSION
        assert "pressure_measured" in json.loads(sources["process"])
        if recorded["version"] == LEGACY_VERSION:
            _, original_sources, original = evidence(db, run, root / "workspaces", version=LEGACY_VERSION)
            assert original["version"] == LEGACY_VERSION
            assert original["snapshot"] == meta["snapshot"]
            assert original["evidence_hash"] == recorded["evidence_hash"]
            assert "pressure_measured" not in json.loads(original_sources["process"])
            validate_review(json.dumps({k: recorded[k] for k in ("verdict", "summary", "next_test", "findings")}),
                            original_sources)
        if recorded["version"] == meta["version"]:
            assert recorded["evidence_hash"] == meta["evidence_hash"]
        fields = {key:recorded[key] for key in ("verdict","summary","next_test","findings")}
        validate_review(json.dumps(fields), sources)
        if fields["verdict"] == "ready":
            facts = json.loads(sources["result"])
            with pytest.raises(ValueError, match="Missing delivered file"):
                validate_review(json.dumps(fields), {k:v for k,v in sources.items() if not k.startswith("file:")})
            for change in (dict(recorded_success=None), dict(status="failed"), dict(delivery={"state":"missing"})):
                with pytest.raises(ValueError, match="successful recorded checks"):
                    validate_review(json.dumps(fields), dict(sources, result=json.dumps({**facts, **change})))
            with pytest.raises(ValueError, match="Missing delivered file"):
                validate_review(json.dumps(fields), dict(sources, result=json.dumps(
                    {**facts, "delivery":{"state":"present","path":"absent.csv"}})))
        finding = next(f for f in fields["findings"] if f["dimension"] == "usefulness")
        original = finding["quote"]
        finding.update(quote="[excerpt omitted]")
        source = finding["source"]
        with pytest.raises(ValueError, match="Unverified"):
            validate_review(json.dumps(fields), {**sources, source:sources[source] + "\n[excerpt omitted]\n"})
        finding["quote"] = original[:150] + " [unsubstantiated addition]"
        with pytest.raises(ValueError, match="Unverified"):
            validate_review(json.dumps(fields), sources)


@pytest.mark.parametrize("run", os.getenv("SWARM_UNLINKED_IDS", "").split())
def test_legacy_reply_without_prompt_ids_is_unscored(run):
    from swarm_lab.harness.goal_audit import goal_audit
    root = Path(__file__).resolve().parents[1] / "data"
    with closing(sqlite3.connect((root / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("SELECT count(*) FROM events WHERE run_id=? AND kind='reply'", (run,)).fetchone()[0]
        audit = goal_audit(db, run, {}, "unavailable")
        assert audit["agents_with_answered_prompt"] is None
        assert audit["first_answered_system_prompt"] is None


def test_unsupported_review_format_fails_before_loading_evidence():
    with pytest.raises(ValueError, match="Unsupported output review"):
        evidence(None, "study", None, version="future")


def test_replay_message_counts_are_isolated_from_current_audit():
    from swarm_lab.harness.communication_audit import communication_audit
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE events (run_id,seq,agent_id,kind,payload_json)")
        db.execute("CREATE TABLE traces (run_id,seq,kind,payload_json)")
        events = [
            ("sender", "message", {"kind": "disagreement"}),
            ("sender", "message", {"message_id": "m", "recipients": ["reader"], "tagged": True}),
            ("reader", "prompt", {"message_inputs": {"m": "retained"}, "turn_id": "t"}),
        ]
        db.executemany("INSERT INTO events VALUES ('study',?,?,?,?)",
                       [(i, a, k, json.dumps(data)) for i, (a, k, data) in enumerate(events)])
        old, _ = communication_audit(db, "study", legacy_review=True)
        current, _ = communication_audit(db, "study")
        assert (old["messages"], old["prompt_ids"]) == (2, 0)
        assert (current["messages"], current["prompt_ids"]) == (1, 1)
