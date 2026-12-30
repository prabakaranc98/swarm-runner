"""Exercise real workspace, policy and prompt paths without generating agent replies."""
import json
import os
from pathlib import Path
import sqlite3
from dataclasses import replace
from types import SimpleNamespace

import pytest

from swarm_lab.experiments.newsletter import Newsletter
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.acceptance import evaluate, notice, peer_tool
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.disputes import PanelJob
from swarm_lab.harness.kit import kit_for
from swarm_lab.harness.observe import observe_teamwork
from swarm_lab.harness.repair import Target, plan_rechecks
from swarm_lab.harness.review_policy import Dependency, Research, ReviewPolicy
from swarm_lab.harness.tools import read_handler
from swarm_lab.harness.workspace import SwarmSpace


def read(space, path, actor="peer", offset=0):
    return read_handler(space=space, workspace=space.shared, agent_id=actor,
                        args={"path": path, "offset": offset})


def vote(space, tool, path, actor="peer"):
    result = tool.handler(space=space, agent_id=actor, args={
        "path": path, "verdict": "approve", "evidence": "The recorded total matches the source rows.",
        "dependency_writes": {"raw.csv": "model-supplied"},
    })
    return SimpleNamespace(seq=1, kind="tool_call", payload={
        "agent_id": actor, "tool": "peer_check", "ok": True, "result": result})


def test_names_never_select_a_study(tmp_path):
    criteria = dict.fromkeys(("decision.md", "strategy.md", "cast.px", "shot-2", "pitch.md"), "Check data")
    policy = ReviewPolicy(reviewers=1, require_revision=False)
    tool = peer_tool(criteria, policy)
    space = SwarmSpace(tmp_path, ["writer", "peer"])
    rows = []
    for path in reversed(criteria):
        space.write_shared("writer", path, "independent table", round_index=1)
        read(space, path)
        rows.append(vote(space, tool, path))
    gate = evaluate(criteria, space, rows, {"ok": True}, policy=policy)
    assert gate["accepted"] and gate["research"] is None
    assert all(not c["dependencies"] for c in gate["checks"])
    policy = replace(policy, research=Research("pitch.md", queries=3, hosts=4))
    gate = evaluate(criteria, space, rows, {"ok": True}, policy=policy)
    assert not gate["accepted"] and gate["research"]["required_hosts"] == 4


def test_dependencies_bind_real_reads_and_stale_votes_expire(tmp_path):
    criteria = dict.fromkeys(("raw.csv", "schema.txt", "totals.json", "notes.md"), "Check totals")
    policy = ReviewPolicy(dependencies=tuple(Dependency(p, ("totals.json",)) for p in ("raw.csv", "schema.txt")))
    space = SwarmSpace(tmp_path, ["writer", "peer", "new"])
    tool = peer_tool(criteria, policy)
    path = "totals.json"
    space.write_shared("writer", path, "{}", round_index=1)
    space.mark_seen("peer", path)
    with pytest.raises(ValueError, match="fs_read"):
        vote(space, tool, path)
    read(space, path)
    with pytest.raises(ValueError, match="Wait for shared"):
        vote(space, tool, path)
    ids = {p: space.write_shared("peer", p, "x", round_index=1)["write_id"] for p in ("raw.csv", "schema.txt")}
    read(space, "raw.csv", offset=1)
    with pytest.raises(ValueError, match="raw.csv"):
        vote(space, tool, path)
    for source in ids:
        read(space, source)
    receipt = vote(space, tool, path)
    assert receipt.payload["result"]["dependency_writes"] == ids
    rows = [receipt]

    def gate():
        return evaluate(criteria, space, rows, {"ok": True}, policy=policy)

    before = gate()
    assert before["checks"][2]["state"] == "approved"
    space.write_shared("peer", "schema.txt", "y", round_index=2)
    assert gate()["checks"][2]["state"] == "recheck dependencies"
    jobs, _ = plan_rechecks(before, gate(), {"new": {"peer_check", "fs_read"}}, set())
    assert path in {target.path for target in jobs["new"].targets}
    with pytest.raises(ValueError, match="schema.txt"):
        vote(space, tool, path)
    read(space, "schema.txt")
    rows.append(vote(space, tool, path))
    assert gate()["checks"][2]["state"] == "approved"
    space.shared.resolve("raw.csv").write_text("unrecorded edit")
    assert gate()["checks"][2]["state"] == "recheck dependencies"


def test_policy_validation_and_identity():
    neutral = ObservationSpec(subgoals=(), subgoal_patterns={}, file_hints={})
    assert neutral.artifact_kind == "document" and not neutral.artifact_names
    criteria = {"a": "check", "b": "verify"}
    policy = ReviewPolicy(dependencies=(Dependency("a", ("b",)),))
    policy.validate(criteria)
    assert policy.version(criteria) != replace(policy, reviewers=1).version(criteria)
    for rule in (Dependency("absent", ("b",)), Dependency("a", ("a",)), Dependency("a", ("b", "b"))):
        with pytest.raises(ValueError):
            replace(policy, dependencies=(rule,)).validate(criteria)


def test_missing_prerequisite_does_not_instruct_agents_to_read_it(tmp_path):
    plugin = Newsletter()
    space = SwarmSpace(tmp_path, ["a", "b"])
    budget = SimpleNamespace(tokens_used=0, tokens_reserved=0, tokens_unknown=0, budget_tokens=100, budget_usd=0)
    gate = evaluate(plugin.criteria, space, [], {"ok": True}, policy=plugin.review_policy)
    text = notice(gate, budget)
    assert text.count("Wait for pitch.md") == 1 and "fs_read shared pitch.md" not in text


@pytest.mark.parametrize("focus", [False, True])
def test_panel_isolated_from_role_messages_and_previous_results(tmp_path, focus):
    job = PanelJob("panel", (Target("summary.csv", 1, "owner", "changes", ()),), ("peer", "other"), (1, 2), "id")
    space = SwarmSpace(tmp_path, ["peer"])
    harness = AgentHarness("peer", space, kit=kit_for(Newsletter()))
    try:
        harness.profile_notes = ("compete for attention",)
        harness.last_tool = "inbox from yesterday"
        memory = harness.memory_port(lambda: ["unrelated"], round_index=2, isolated=True)
        assert memory.working_notes() == [] and memory.last_result() is None
        harness.review_notice = job.instruction()
        messages = harness.with_environment(job.messages("Check sums", memory.last_result(), "Research brief"),
            assignment=job.goal(), focus_work=focus, independent_panel=True, actions=True,
            omit_tools=job.disabled(harness.kit, harness.permissions))
        text = "\n".join(m.content for m in messages)
        assert "Research brief" in text and "No editing or messaging" in text
        for phrase in ("compete for attention", "inbox from yesterday", "Send findings via", "Tool fs_write"):
            assert phrase not in text
        assert job.error("fs_read", "private", "journal", set())
    finally:
        harness.close()


def test_feasibility_is_scoped_to_delivery_runs():
    base = dict(experiment="newsletter", n_agents=1, purpose="work", provider="openai")
    with pytest.raises(ValueError, match="peer reviewers"):
        resolve_run_config(base)
    assert resolve_run_config(dict(base, purpose="experiment")).n_agents == 1
    for tools, error in [(["fs_read", "fs_write"], "peer reviewers"),
                         (["fs_read", "peer_check", "publish"], "write shared")]:
        with pytest.raises(ValueError, match=error):
            resolve_run_config(dict(base, n_agents=3, tool_permissions={f"a00{i}": tools for i in range(3)}))
    assert resolve_run_config(dict(base, n_agents=2)).n_agents == 2


@pytest.mark.parametrize("kind", ["newsletter", "regression", "custom_table", "slides"])
def test_slide_metrics_only_measure_slides(tmp_path, kind):
    spec = replace(Newsletter().observation, artifact_kind=kind)
    report = observe_teamwork(spec=spec, workspace=SwarmSpace(tmp_path, []).shared, traces=[],
                              messages=[], agents=[], materialize=False, artifact_markdown="a\n---\nb")
    assert (report["quality"] is not None) == (kind == "slides")
    assert bool(report["slide_count"]) == (kind == "slides")


@pytest.mark.parametrize("run", os.getenv("SWARM_REVIEW_IDS", "").split())
def test_live_reviews_follow_actual_reads_and_final_versions(run):
    """Opt in with completed original study IDs. Never send data to providers."""
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        status, raw, saved = db.execute("""
            SELECT status, config_json, payload_json FROM runs JOIN teamwork_artifacts ON id=run_id
            WHERE id=?""", (run,)).fetchone()
        config, observation = json.loads(raw), json.loads(saved)
        assert status in ("completed", "failed") and config["provider"] != "mock" and not config.get("panel_source")
        plugin = get_teamwork_plugin(config["experiment"])
        policy = plugin.review_policy
        gate = observation["acceptance"]
        assert policy.supports_read_audit(plugin.criteria, gate["policy_version"])
        if gate["policy_version"] != policy.version(plugin.criteria):
            assert gate["policy_version"].startswith("3-") and policy.research
            assert "counted_queries" not in gate["research"]
            assert not replace(policy, reviewers=policy.reviewers+1).supports_read_audit(
                plugin.criteria, gate["policy_version"])
        if (gate["research"] or {}).get("counted_queries") is not None:
            assert gate["policy_version"] == policy.version(plugin.criteria)
        from scripts.review_audit import audit
        assert audit(db, run)["missing_prior_display"] == 0
        reads, reviews = set(), {}
        for seq, raw in db.execute("SELECT seq, payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
            payload = json.loads(raw)
            if not payload.get("ok"):
                continue
            result, actor = payload["result"], payload["agent_id"]
            if payload["tool"] == "fs_read" and payload["scope"] == "shared" and result.get("content"):
                reads.add((actor, result["path"], result.get("write_id")))
            if payload["tool"] != "peer_check":
                continue
            target = result["path"]
            assert (actor, target, result["write_id"]) in reads
            assert actor != result["author"]
            for rule in policy.for_path(target):
                source_id = result["dependency_writes"][rule.source]
                if rule.require_read:
                    assert (actor, rule.source, source_id) in reads
            reviews[seq] = result
        assert reviews
        final = {c["path"]: c for c in gate["checks"]}
        for target, check in final.items():
            for vote_row in check["reviews"]:
                receipt = reviews[vote_row["seq"]]
                assert receipt["path"] == target and receipt["write_id"] == check["write_id"]
                assert policy.current(target, receipt, final)
        if gate["accepted"]:
            assert all(c["state"] == "approved" and c["reviews"] for c in final.values())
        for raw, in db.execute("SELECT payload_json FROM events WHERE run_id=? AND kind='prompt'", (run,)):
            event = json.loads(raw)
            text = "\n".join(m["content"] for m in event["messages"])
            if "You are deciding a split review." in text:
                assert "Send findings via" not in text and not event["message_inputs"]
    finally:
        db.close()
