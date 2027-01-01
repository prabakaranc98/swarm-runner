"""Host guarantees and opt-in checks against actual saved provider runs."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from types import SimpleNamespace as Obj

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.campaign import campaigns
from swarm_lab.harness.final_check import FinalChecks, parse_verdict
from swarm_lab.harness.project import recent_updates
from swarm_lab.harness.work_board import WorkBoard
from swarm_lab.harness.workspace import Workspace


def test_posts_on_same_target_and_different_titles_converge(tmp_path):
    space = Workspace(tmp_path / "shared")
    boards = [WorkBoard(tmp_path / "board.sqlite", ["a", "b"]) for _ in range(2)]
    def post(i):
        return boards[i].update("ab"[i], space, dict(operation="post", _operation_id=str(i),
            title=["Draft document", "Create guide"][i], target_path=["./guide.md", "guide.md"][i]))
    def change(**args):
        return boards[0].update("b", space, args)
    try:
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(post, [0, 1]))
        assert {x["operation"] for x in results} == {"post", "existing"}
        assert [x["work_item"]["id"] for x in results] == [1, 1]
        change(operation="claim", id=1, revision=1, _operation_id="take")
        assert "by b" in boards[1].preview("a")
        assert post(0) == results[0]
        args = dict(operation="complete", id=1, revision=2, _operation_id="done")
        space.write("other", "text", agent_id="b", round_index=1)
        with pytest.raises(ValueError, match="target_path"):
            change(path="other", **args)
        space.write("guide.md", "text", agent_id="b", round_index=1)
        change(path="guide.md", **args)
        assert "current" in boards[0].summary(space, can_update=True)
        space.write("guide.md", "text", agent_id="a", round_index=2)
        assert "changed since completion" in boards[0].summary(space, can_update=True)
        assert change(operation="post", target_path="guide.md", title="Revise", _operation_id="new")["work_item"]["id"] == 2
        with pytest.raises(ValueError, match="escapes"):
            change(operation="post", target_path="../file", title="Check", _operation_id="escape")
    finally:
        for board in boards:
            board.close()


def test_recall_respects_recipient_and_preserves_unicode():
    def msg(i, sender, recipients):
        return Obj(id=str(i), sender=sender, text="résumé 🌱", round=i, recipients=recipients)
    messages = [msg(1, "b", ["a"]), msg(2, "c", ["a"]), msg(3, "b", ["d"]), msg(4, "a", ["a"])]
    recalled = recent_updates(messages, "a")
    assert [key for key, _ in recalled] == ["2", "1"]
    assert json.loads(recalled[0][1])["text"] == "résumé 🌱"


def test_verdict_requires_matching_quote_and_exact_fields():
    good = dict(verdict="approve", quote="good", reason="Clear steps and owner.")
    assert parse_verdict(json.dumps(good), "good work") == good
    for bad in [None, {**good, "quote":"missing"}, {**good, "extra":1}, {**good, "verdict":"approved"}]:
        assert parse_verdict(json.dumps(bad), "good work")["verdict"] == "invalid"


def test_final_review_only_declared_outputs_and_current_revision(tmp_path):
    space = Workspace(tmp_path / "shared")
    for path in ("draft", "final"):
        space.write(path, "copy", agent_id="a", round_index=1)
    check = FinalChecks()
    check.freeze(Obj(topology="broadcast_board"), Obj(assignments={}), space,
                 {"a":["fs_read"], "b":["fs_read"], "c":[]}, {"ok":True, "paths":["final"]})
    assert list(check.jobs) == ["b"] and list(check.targets) == ["final"]
    assert check.report(space, closed=True)["items"][0]["verdict"] == "incomplete"
    check.jobs["b"]["verdict"] = "approve"
    assert check.report(space)["approved"]
    space.write("final", "copy", agent_id="a", round_index=2)
    assert not check.report(space)["approved"]
    assert check.report(space)["items"][0]["verdict"] == "stale"


def test_final_check_requires_time_for_response():
    with pytest.raises(ValueError, match="Final check"):
        resolve_run_config(dict(experiment="dispatch_search", provider="anthropic", n_agents=5,
            rounds=3, context_policy=dict(final_check=True, peer_critique=True, response_round=True, track_changes=True)))


@pytest.mark.skipif("SWARM_CAMPAIGN_ROOT" not in os.environ, reason="needs local live Sonnet campaign records")
def test_saved_campaigns():
    # Select the original cohorts by directory. Different campaigns may reuse run labels.
    original = {"board-trial", "delegation", "scaling-comparison", "editorial-retry", "scaling"}
    groups = [g for g in campaigns(Path(os.environ["SWARM_CAMPAIGN_ROOT"])) if g["directory"] in original]
    assert {g["directory"] for g in groups} == original
    rows = {r["name"]:r for g in groups for r in g["rows"] if r["status"] != "interrupted"}
    for name in ("board-0", "board-1"):
        row = rows[name]
        assert row["goal"] and row["review"]["approved"] and not row["overlap"]
        assert row["peak"] == 5 and row["files"][0]["path"] == "order.json"
    assert rows["board-0"]["tools"]["inbox_read"] == 20
    assert rows["board-1"]["tools"]["inbox_read"] == 0
    library = rows["library"]
    assert len(library["coordination"]["tasks"]) == 5
    assert len(library["timeline"]) == 5
    assert library["failures"]["a000 reply truncated"] == 5
    assert [a["label"] for a in library["actions"] if a["label"].startswith("post")] == [
        f"post #{i} · v1" for i in range(1, 6)]
    assert rows["ridge-6-1"]["goal"] is None
    assert rows["newsletter-retry"]["goal"]
    assert sum(r["status"] == "interrupted" for g in groups for r in g["rows"]) == 3


@pytest.mark.skipif("SWARM_CAMPAIGN_ROOT" not in os.environ, reason="needs saved live study")
def test_carry_forward_exports_only_pinned_evidence_to_named_reader():
    from swarm_lab.sdk import carry_forward
    from swarm_lab.harness.context_documents import ContextPack, ContextDocument
    directory = Path(os.environ["SWARM_CAMPAIGN_ROOT"]) / "editorial-retry/newsletter-retry"
    source, = (directory / "workspaces").iterdir()
    args = dict(directory=directory, run_id=source.name, path="pitch.md")
    doc = carry_forward(**args, recipients=["a002"])
    pack = ContextPack([ContextDocument(**doc)])
    assert pack.has_access("a002") and not pack.has_access("a000")
    assert json.loads(doc["content"])["source_run"] == args["run_id"]
    with pytest.raises(ValueError, match="recipients"):
        carry_forward(**args, recipients=[])
    with pytest.raises(ValueError, match="declared"):
        carry_forward(**{**args, "path":"notes/private.md"}, recipients=["a000"])


def test_recovery_advice_only_mentions_available_tools():
    from swarm_lab.harness.agent_turn import truncation_advice
    tools = {"assemble_private", "fs_write", "publish"}
    assert "assemble_private" in truncation_advice(1100, tools)
    assert "assemble_private" not in truncation_advice(1100, tools - {"publish"})
    hint = truncation_advice(1100, tools, delivery_only=True)
    assert "1100" in hint and "550" in hint and "fs_write" not in hint


def test_legacy_collective_uses_effective_grants_for_instructions(tmp_path):
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.agent_harness import AgentHarness
    from swarm_lab.harness.capabilities import resolve_capabilities
    from swarm_lab.harness.workspace import SwarmSpace
    plugin = get_teamwork_plugin("market_exchange")
    cfg = resolve_run_config(dict(experiment=plugin.id, n_agents=3, tool_permissions={
        "a000": ["fs_write", "memory_write"], "a001": ["inspect_artifact", "claim"], "a002": []}))
    agents = plugin.build_agents(cfg)
    space = SwarmSpace(tmp_path, [a.id for a in agents])
    caps = resolve_capabilities(plugin, cfg, space.private)
    for agent in agents:
        grants = caps.permissions[agent.id]
        harness = AgentHarness(agent.id, space, kit=caps.kit, permissions=grants)
        try:
            prompt = plugin.messages(agent=agent, config=cfg, round_index=1, heard=[], workspace_listing="",
                                     memory_notes=[], last_tool_result=None)
            for omit in [(), ("claim",)]:
                text = "\n".join(m.content for m in harness.with_environment(prompt, omit_tools=omit))
                for name in ("claim", "inspect_artifact", "memory_write", "web_search", "fs_write", "publish"):
                    assert (f"Tool {name}:" in text) == (name in grants.difference(omit))
                    if name not in grants.difference(omit):
                        assert f'"tool":"{name}"' not in text
                if "claim" not in grants.difference(omit):
                    assert "Claim a path" not in text
                if "inspect_artifact" not in grants:
                    assert "inspect_artifact" not in text
                if "memory_write" in grants:
                    assert '"key":"topic","value":' in text
        finally:
            harness.close()


def test_skipped_batch_is_an_action_event_without_effect(tmp_path):
    from swarm_lab.harness.agent_turn import step_limit_event
    from swarm_lab.harness.store import RunStore
    from swarm_lab.harness.teamwork import TeamworkEngine
    from swarm_lab.harness.types import RunRecord
    store = RunStore(tmp_path / "test.sqlite")
    try:
        cfg = resolve_run_config(dict(experiment="market_exchange", n_agents=3))
        store.create_run(RunRecord(id="overflow", status="running", config=cfg, created_at="t"))
        engine = TeamworkEngine(store, None, tmp_path)
        skipped = step_limit_event(3, {"action":"tool", "tool":"fs_write", "args":{}},
                                   dict(turn_id="3.a000.4", action_id="3.a000.4.2", provider="anthropic", uses=[]))
        assert engine._event("overflow", 1, "action", agent_id="a000", payload=skipped) == 2
        event, = store.list_events("overflow")
        assert event.kind == "action" and event.agent_id == "a000"
        assert event.payload["error_code"] == "step_limit" and not event.payload["ok"]
        assert not store.list_traces("overflow")
    finally:
        store.close()


def test_campaign_outputs_survive_restart_without_loading_user_plugin(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from index_campaigns import campaign, add
    root = tmp_path / "runs"
    folder = root / "museum"
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps({"alpha":{"experiment":"temporary_user_extension"}}))
    manifest = folder / "outputs.json"
    manifest.write_text(json.dumps({"alpha":["exhibition/maps.svg"]}))
    selected = campaign(root, "museum")
    assert selected["runs"] == {"alpha":["exhibition/maps.svg"]} and not selected["show_board"]
    add(root, selected)
    with pytest.raises(ValueError, match="already indexed"):
        add(root, selected)
    assert campaigns(root)[0]["rows"] == [{"name":"alpha","status":"queued"}]
    for invalid in ({"other":[]}, {"alpha":["../private.md"]}, {"alpha":[".ledger.jsonl"]}, {"alpha":"out"}):
        manifest.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            campaign(root, "museum")
    with pytest.raises(ValueError):
        campaign(root, "../museum")


@pytest.mark.skipif("SWARM_RECHECK_ROOT" not in os.environ, reason="requires local Sonnet rechecks")
def test_live_overflow_receipts_and_projection_after_process_restart():
    import sqlite3
    from contextlib import closing
    from swarm_lab.harness.campaign import activity
    root = Path(os.environ["SWARM_RECHECK_ROOT"]).resolve()
    for key in ("market-original", "market-repeat"):
        folder = root / "coordination-recheck" / key
        with closing(sqlite3.connect((folder / "runs.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
            row = activity(db, folder, ["ledger.md"])
            assert row["status"] == "completed" and row["files"] and not row["pending"]
            assert not {"claim","inspect_artifact"}.intersection(row["failures"])
            skipped = {v for v, in db.execute("""SELECT json_extract(payload_json,'$.action_id')
                     FROM events WHERE kind='action' AND json_extract(payload_json,'$.error_code')='step_limit'""")}
            effects = {v for v, in db.execute("""SELECT json_extract(payload_json,'$.action_id')
                     FROM traces WHERE kind IN ('effect','tool_call')""")}
            assert skipped and skipped.isdisjoint(effects)
    for mode in ("self", "team"):
        folder = root / "programme-pair" / mode
        with closing(sqlite3.connect((folder / "runs.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
            row = activity(db, folder, ["programme.json"])
            assert row["goal"] and row["measured"] == 11 and row["repeated"] == 9
            assert row["exploration"]["peer_rows"] == (20 if mode == "team" else 0)
            assert row["exploration"]["prompt_rows"] == (25 if mode == "team" else 5)


@pytest.mark.skipif("SWARM_CLOSING_ROOT" not in os.environ, reason="requires recorded live closing trials")
def test_recorded_response_windows_and_trade_evidence():
    import sqlite3
    from contextlib import closing
    root = Path(os.environ["SWARM_CLOSING_ROOT"]).resolve()
    groups = {g["directory"]: g for g in campaigns(root)}
    for group in ("closing-control", "closing-window"):
        assert len(groups[group]["rows"]) == 3
        for row in groups[group]["rows"]:
            assert row["peak"] == 5 and not row["overlap"] and not row["pending"]
            delivery = row["coordination"]
            assert sum(r["late"] for r in delivery["by_round"].values()) == delivery["late"]
            if not row["final_barrier"]:
                assert group == "closing-control"
                continue
            assert group == "closing-window"
            turns = [turn for agent in row["timeline"].values() for turn in agent]
            assert len(turns) == 15
            assert max(t["end"] for t in turns if t["round"] < 3) <= min(t["start"] for t in turns if t["round"] == 3)
            assert all(d["late"] == 0 for k, d in delivery["by_round"].items() if k < 3)
            path = root / group / row["name"] / "runs.sqlite"
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                counts = db.execute("""SELECT count(*) FROM events WHERE kind='reply'
                    GROUP BY agent_id,json_extract(payload_json,'$.round')""").fetchall()
                assert len(counts) == 15 and max(n for n, in counts) <= row["calls_per_turn"]
    for group in ("market-settlement", "market-visible"):
        row, = groups[group]["rows"]
        assert row["settlement"]["reciprocal"] > 0 and row["settlement"]["recorded"] == 0
        assert not row["goal"]
    assert len(groups["exploration-timing"]["rows"]) == 2
    for row in groups["exploration-timing"]["rows"]:
        assert any("invalid JSON" in issue for issue in row["failures"])


@pytest.mark.parametrize("option", [{"require_final_approval": True}, {"review_reference": "reference"}])
def test_final_gate_requires_a_review(option):
    with pytest.raises(ValueError, match="require final_check"):
        resolve_run_config(dict(experiment="dispatch_search", provider="anthropic", n_agents=5,
                                rounds=4, context_policy=option))
