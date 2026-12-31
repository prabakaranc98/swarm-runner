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
