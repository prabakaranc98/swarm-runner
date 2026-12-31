"""No model doubles. Check local registration, preflight and actual workspace bytes."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab import sdk
from swarm_lab.experiments.registry import REGISTERED_STUDIES, TEAMWORK_PLUGINS
from swarm_lab.harness.workspace import SwarmSpace


@pytest.fixture
def study():
    key = "external_essay"
    try:
        yield sdk.register_document(key, goal="Write a brief", output="docs/brief.txt",
                                    check=lambda text: None if text.endswith("!") else "Add an ending")
    finally:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def options(study):
    return dict(experiment=study, provider="mistral", model="mistral-5-0-flash", budget_usd=0.10)


def test_free_preflight(study, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    plan = sdk.preview(**options(study))
    assert plan["config"]["experiment"] == study
    assert plan["budget_usd"] == 0.1 and plan["estimate"]["estimated_calls"] > 0
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("override", [dict(budget_usd=None), dict(budget_usd=0), dict(provider="mock"),
                                      dict(budget_usd=float("inf")), dict(experiment=None),
                                      dict(buget=2), dict(model=" ")])
def test_preflight_rejects_implicit_or_invalid_choices(study, override):
    with pytest.raises(ValueError):
        sdk.preview(**(options(study) | override))


def test_check_uses_recorded_version(study, tmp_path):
    space = SwarmSpace(tmp_path, ["a000"])
    grade = TEAMWORK_PLUGINS[study].required_artifact_report
    assert not grade(space)["ok"]
    space.shared.write("docs/brief.txt", "draft", agent_id="a000", round_index=1)
    assert grade(space)["detail"] == "Add an ending"
    space.shared.write("docs/brief.txt", "final!", agent_id="a000", round_index=2)
    assert grade(space)["ok"]
    space.shared.resolve("docs/brief.txt").write_text("unrecorded!")
    assert not grade(space)["ok"]


@pytest.mark.parametrize("path", ["../x", "/tmp/unrelated", ".ledger.jsonl", "x//y"])
def test_unsafe_paths(path):
    with pytest.raises(ValueError):
        sdk.register_document("unsafe", goal="Text", output=path)


def test_recall_needs_explicit_private_measurement():
    with pytest.raises(ValueError, match="private local_read"):
        sdk.register_document("bad_tool", goal="Draft", output="out.txt", evidence_tool="fs_read")


def test_early_exit_requires_an_objective_check(study):
    assert not TEAMWORK_PLUGINS[study].stop_on_valid_artifact
    with pytest.raises(ValueError, match="requires a document check"):
        sdk.register_document("empty_check", goal="Draft", output="out.txt", stop_when_valid=True)


def test_live_measurement_replay():
    """Rebuild the correction cue from actual recorded measurements, with no provider calls."""
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, Contribution, contribution_hint
    if not (path := os.getenv("SWARM_PROGRAMME_DB")):
        pytest.skip("Supply SWARM_PROGRAMME_DB from a live external study")
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        run = db.execute("""select id from runs where json_extract(config_json,'$.experiment')='event_programme'
                            order by created_at desc limit 1""").fetchone()[0]
        records = [json.loads(p) for p, in db.execute("""select payload_json from traces
            where run_id=? and kind='tool_call' and json_extract(payload_json,'$.tool')='score_sessions'
            and json_extract(payload_json,'$.agent_id')='a000' and json_extract(payload_json,'$.ok')=1
            order by seq""", (run,))]
    assert records
    activation = records[0]["round"]
    receipts = [ActionReceipt(ActionCall({"tool": d["tool"], "args": d["args"]}, d["turn_id"], d["action_id"],
                                         d["provider"], d["uses"], 0, 0, d["latency_ms"]), d)
                for d in records if d["round"] == activation]
    target = Contribution("programme.json", "score_sessions", "Verify and write", "invalid", True)
    hint = contribution_hint(target, receipts, 1, {"score_sessions", "fs_write"})
    lines = hint.splitlines()[1:]
    assert 1 <= len(lines) <= 4 and len(set(lines)) == len(lines)
    assert len("\n".join(lines)) <= 640
    assert json.loads(lines[0]) == [receipts[-1].call.action["args"], receipts[-1].outcome["result"]]
    assert not contribution_hint(target, receipts, 0, {"score_sessions", "fs_write"})


def test_document_checks_actual_speaker_slots(study):
    request = dict(options(study), n_agents=3, rounds=1, speak_policy="round_robin",
                   tool_permissions={"a000": ["fs_read"], "a001": ["fs_write"], "a002": []})
    with pytest.raises(ValueError, match="No scheduled writer"):
        sdk.preview(**request)
    assert sdk.preview(**dict(request, rounds=2))["config"]["purpose"] == "work"
    assert sdk.preview(**request, purpose="experiment")["config"]["purpose"] == "experiment"


def test_custom_publication_capability():
    key = "custom_output_check"
    publish = sdk.ToolSpec("publish", lambda **_: {}, scope="shared", effect="workspace")
    try:
        with pytest.raises(ValueError, match="writer_tools"):
            sdk.register_document(key, goal="Publish", output="notes.txt", writer_tools=("fs_read",))
        sdk.register_document(key, goal="Publish", output="notes.txt", tools=(publish,), writer_tools=("publish",))
        request = dict(options(key), n_agents=1)
        sdk.preview(**request, tool_permissions={"a000": ["publish"]})
        with pytest.raises(ValueError, match="No scheduled writer"):
            sdk.preview(**request, tool_permissions={"a000": ["fs_write"]})
    finally:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def test_evidence_is_directed_frozen_and_detached():
    roster = ["painter", "editor", "visitor"]
    routes = {"painter": ["editor"]}
    palette = {"painter": {"colors": ["teal"]}, "visitor": {"draft": "private"}}
    frozen = sdk.EvidenceSnapshot(roster, palette, audience=routes)
    palette["painter"]["colors"].clear()
    routes["painter"].append("visitor")
    read = frozen.view("editor")
    assert read == {"painter": {"colors": ["teal"]}}
    read["painter"]["colors"].append("rust")
    assert frozen.view("editor") == {"painter": {"colors": ["teal"]}}
    assert frozen.view("visitor") == {"visitor": {"draft": "private"}}
    assert frozen.view("painter") == frozen.view("editor")
    assert sdk.EvidenceSnapshot(roster, palette).view("editor") == {}
    with pytest.raises(ValueError):
        frozen.view("guest")


@pytest.mark.parametrize("roster, observations, audience", [
    (["a"], {"b": {}}, "team"), (["a", "a"], {}, "self"), (["a"], {}, {"a": ["b"]}),
    (["a"], {}, {"a": "a"}), (["a"], {"a": {"bad": float("nan")}}, "team"),
])
def test_snapshot_rejects_inconsistent_inputs(roster, observations, audience):
    with pytest.raises(ValueError):
        sdk.EvidenceSnapshot(roster, observations, audience=audience)


def test_public_projection_without_per_agent_submissions(tmp_path):
    from swarm_lab.experiments.catalog import get_experiment
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.project import Project
    from swarm_lab.harness.capabilities import resolve_capabilities
    key = "freight_delay"
    tool = sdk.ToolSpec("transit", lambda **_: {"delay": 7, "route":"R", "internal": "private"},
                        "private", effect="local_read")
    with pytest.raises(ValueError, match="evidence_tool"):
        sdk.register_document(key, goal="Choose a route", output="route.txt", trial_projection=lambda r: r)
    try:
        sdk.register_document(key, goal="Choose a route", output="route.txt", tools=(tool,), evidence_tool=tool.name,
                              trial_projection=lambda r: ({"route":r["route"]}, {"delay":r["delay"]}))
        plugin = TEAMWORK_PLUGINS[key]
        opts = options(key) | dict(n_agents=3, rounds=2, context_policy=dict(trial_snapshot="team"))
        assert get_experiment(key)["trial_tool"] == tool.name
        assert sdk.preview(**opts)["outputs"] == ["route.txt"]
        with pytest.raises(ValueError):
            sdk.preview(**opts, min_contributors=2)
        cfg = resolve_run_config(opts)
        ids = ["a000","a001","a002"]
        caps = resolve_capabilities(plugin, cfg, ids)
        assert "trial_projection" in caps.document_contract
        project = Project(cfg, plugin, ids)
        trials = project.trials
        trials.begin_round(cfg, ids, 1)
        trials.observe(ids[0], tool.name, dict(ok=True, result=tool.handler()))
        assert trials.render(ids[1]) == ("", ())
        trials.begin_round(cfg, ids, 2)
        assert trials.frozen.view(ids[1]) == {"a000":{"params":{"route":"R"},"metric":{"delay":7}}}
        assert not project.notices(SwarmSpace(tmp_path,ids), ids[1], set(), [], False)
    finally:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def test_output_declarations_match_study_and_roster():
    assert sdk.preview(**options("public_goods"))["outputs"] == []
    assert set(sdk.preview(**options("dispatch_search"), n_agents=7)["outputs"]) == {
        f"strategies/a{i:03d}.json" for i in range(7)}


def test_document_prompt_matches_publishing_permissions(study):
    from swarm_lab.experiments.resolve import resolve_run_config
    plugin = TEAMWORK_PLUGINS[study]
    cfg = resolve_run_config(dict(options(study), n_agents=2,
                                  tool_permissions={"a000":["fs_read"],"a001":["fs_write"]}))
    reader, writer = plugin.build_agents(cfg)
    assert "fs_write" not in plugin.system_prompt(reader, cfg)
    assert "fs_write" in plugin.system_prompt(writer, cfg)


def test_barrier_preview_keeps_the_scheduled_turn_count_and_caps_the_call_estimate(study):
    cfg = dict(options(study), scheduling="independent", rounds=2, n_agents=3, speak_policy="all")
    assert sdk.preview(**cfg)["estimate"]["estimated_calls"] == 18
    cfg["context_policy"] = dict(final_barrier=True, calls_per_turn=1)
    assert sdk.preview(**cfg)["estimate"]["estimated_calls"] == 6
    for edit in [dict(scheduling="rounds"), dict(rounds=1), dict(speak_policy="round_robin"),
                 dict(context_policy={"calls_per_turn": True}), dict(context_policy={"calls_per_turn": 0})]:
        with pytest.raises(ValueError):
            sdk.preview(**(cfg | edit))


def test_version_bound_task_receipt_does_not_survive_revision(tmp_path):
    from swarm_lab.harness.work_board import WorkBoard
    from swarm_lab.experiments.plugin import artifact_status
    key = "museum_catalog"
    from swarm_lab.harness.manager import RunManager
    from swarm_lab.harness.types import RunRecord
    from swarm_lab.experiments.resolve import resolve_run_config
    manager = RunManager(tmp_path / "runs.sqlite", None)
    space = SwarmSpace(manager.workspace_root / "museum", ["a000", "a001", "a002"])
    space.work_board = board = WorkBoard(space.root / "work-board.sqlite", space.private)
    try:
        sdk.register_document(key, goal="Catalog the museum", output="index.txt", require_task_receipt=True)
        cfg = dict(options(key), n_agents=3, speak_policy="all")
        grants = {f"a{i:03d}": ["fs_write"] if i == 0 else ["work_update"] for i in range(3)}
        with pytest.raises(ValueError, match="work_update"):
            sdk.preview(**cfg, tool_permissions=grants)
        grants["a000"].append("work_update")
        assert sdk.preview(**cfg, tool_permissions=grants)
        plugin = TEAMWORK_PLUGINS[key]
        def change(operation, **args):
            board.update("a000", space.shared, dict(operation=operation, _operation_id=operation, **args))
        space.shared.write("index.txt", "Object 1", agent_id="a000", round_index=1)
        report = plugin.required_artifact_report(space)
        assert not report["ok"] and plugin.pending_deliverable(artifact_status(report)) is None
        change("post", title="Index", target_path="index.txt")
        change("claim", id=1, revision=1)
        assert not plugin.required_artifact_report(space)["ok"]
        change("complete", id=1, revision=2, path="index.txt")
        assert plugin.required_artifact_report(space)["ok"]
        config = resolve_run_config(cfg)
        manager.store.create_run(RunRecord(id="museum", status="completed", config=config, created_at="t"))
        manager.store.save_snapshot("museum", 1, plugin.build_agents(config))
        manager.store.save_teamwork("museum", {"deliverable": {"state": "present"}})
        assert manager._teamwork_view("museum")["current"]["deliverable"]["state"] == "present"
        space.shared.write("index.txt", "Object 1", agent_id="a000", round_index=2)
        view = manager._teamwork_view("museum")
        assert view["current"]["deliverable"]["state"] == "invalid"
        assert view["finalized"]["deliverable"]["state"] == "present"
        assert plugin.required_artifact_report(space)["reason"] == "task_receipt"
    finally:
        manager.close()
        board.close()
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def test_author_profile_changes_only_explicit_settings(study, monkeypatch):
    from copy import deepcopy

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from harness_profile import configure

    host = dict(options(study), n_agents=3, concurrency=2, context_policy={"memory_entries": 4},
                tool_permissions={f"a{i:03}": ["fs_read", "fs_write"] for i in range(3)},
                shared_brief="Original", agent_behavior={"a001": "Keep citations."})
    original = deepcopy(host)
    assert configure(host, "{}") == original
    tuned = configure(host, json.dumps({
        "agents": {"a001": {"tools": [], "guidance": "Check dates."}},
        "memory_entries": 2, "coordination": "Choose a reviewer.",
    }))
    cfg = sdk.preview(**tuned)["config"]
    assert cfg["tool_permissions"]["a001"] == []
    assert cfg["tool_permissions"]["a000"] == ["fs_read", "fs_write"]
    assert cfg["agent_behavior"]["a001"] == "Keep citations.\nCheck dates."
    assert cfg["shared_brief"] == "Original\nChoose a reviewer."
    assert cfg["context_policy"]["memory_entries"] == 2
    for key in ("budget_usd", "model", "provider", "concurrency", "experiment"):
        assert cfg[key] == original[key]
    for forbidden in (
        {"budget_usd": 15}, {"concurrency": 5}, {"memory_entries": 5}, {"memory_entries": True},
        {"agents": {"a001": {"tools": ["bash"]}}}, {"agents": {"a099": {}}},
        {"agents": {"a001": {"handler": "custom"}}}, {"context_policy": {"calls_per_turn": 30}},
    ):
        with pytest.raises(ValueError):
            configure(host, json.dumps(forbidden))
    assert host == original


def test_optional_turn_window_preserves_budget_and_planned_calls(study):
    cfg = dict(options(study), scheduling="independent", rounds=5, n_agents=5)
    original = sdk.preview(**cfg)
    assert original["config"]["max_turn_lead"] is None
    bounded = sdk.preview(**cfg, max_turn_lead=2)
    assert bounded["config"]["max_turn_lead"] == 2
    assert bounded["budget_usd"] == original["budget_usd"]
    assert bounded["estimate"]["estimated_calls"] == original["estimate"]["estimated_calls"]
    for invalid in [True, 0, -1, "2", 1.5]:
        with pytest.raises(ValueError):
            sdk.preview(**cfg, max_turn_lead=invalid)
    with pytest.raises(ValueError, match="independent"):
        sdk.preview(**options(study), scheduling="rounds", max_turn_lead=2)
