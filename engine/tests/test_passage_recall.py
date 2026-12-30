"""Workspace operations, checkpoint validation and optional trace replay. No generated replies."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    ActionCall, ActionReceipt, TurnCursor, TurnProfile, TurnRequest, fitted_pages, visible_refs,
)
from swarm_lab.harness.recall import best_window, recall_pages
from swarm_lab.harness.workspace import SwarmSpace


@pytest.mark.asyncio
@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085"])
async def test_nonadjacent_evidence_from_real_pages(tmp_path, separator):
    space = SwarmSpace(tmp_path, ["reviewer", "writer"])
    agent = AgentHarness("reviewer", space, permissions=frozenset({"fs_read"}))
    path = "sensor.log"
    key = "temperature" + separator + "calibration verified"
    text = ("normal ΔoC\n"*700) + key + ("\nno updates"*900) + "END"
    versions = {path:space.write_shared("writer", path, text, round_index=1)["write_id"]}
    reads = []
    try:
        for step, offset in enumerate((0, 12000), 1):
            args = dict(scope="shared", path=path, offset=offset)
            turn = f"2.reviewer.{step}"
            call = ActionCall(dict(action="tool", tool="fs_read", args=args), turn, turn+".1", "openai", [], 0, 0, 0)
            outcome = await agent.run_tool(round_index=2, tool="fs_read", args=args, live_search=False)
            assert outcome["ok"]
            outcome["result"]["read_ref"] = call.action_id
            reads.append(ActionReceipt(call, outcome))

        def recall(items=reads, current=versions, limit=600, width=175):
            return recall_pages(items, {reads[-1].call.action_id}, current, {path:"temperature calibration"},
                                limit=limit, excerpt_chars=width)

        pages = recall()
        assert len(pages) == 1
        page = pages[0]
        excerpt = json.loads(page.line)["result"]["excerpt"]
        assert key in excerpt == text[page.offset:page.offset+page.chars]
        assert page.ref == reads[0].call.action_id and page.chars == 175
        assert visible_refs((), page.line, page.line, recalled=pages) == [page.ref]
        assert not visible_refs((), page.line[:-10], page.line, recalled=pages)
        assert not fitted_pages(reads, [(page.line, False)], page.line)
        assert not recall(current={path:"new"}) and not recall(current=None)
        assert not recall(limit=0) and not recall(width=0) and not recall(limit=30)
        assert not recall(items=reads[1:])
        assert recall(items=reads+reads) == pages
        private = dict(reads[0].outcome["result"], scope="private")
        assert not recall(items=[replace(reads[0], outcome=dict(ok=True,result=private))])
    finally:
        agent.close()


def test_phrase_match_and_limits():
    data = "The manual refers to the display brightness. " + "αβ "*600 + "Brightness threshold: 8 lux."
    rank, start = best_window(data, "Verify brightness threshold 8", 48)
    assert rank > 0 and "Brightness threshold: 8" in data[start:start+48]
    assert best_window(data, "independent evidence", 48) is None
    assert best_window(data, "brightness", 1) is None
    with pytest.raises(ValueError, match="checklist"):
        resolve_run_config(dict(provider="openai", experiment="majority", context_policy=dict(recall_pages=True)))


def test_checkpoint_rejects_other_agent_round_step_and_reordered_receipts():
    request = TurnRequest("tech.2", 9, "review", 100, TurnProfile(None))
    def action(turn, n=1):
        return ActionCall(dict(action="pass"), turn, f"{turn}.{n}", "mistral", [], 0, 0, 0)
    def checkpoint(*prior):
        return TurnCursor(step=3, calls=(action("9.tech.2.3"),), next_action=0,
                          receipts=tuple(ActionReceipt(call, {"ok":True}) for call in prior),
                          accepted=(), prior_heard={}, initial_tool_result=None, feedback=(), missing_reads=(),
                          prior_missing=(), last_public="", talk_follow_up=False, work_used=0)
    first, second = action("9.tech.2.1"), action("9.tech.2.2")
    checkpoint(first, action("9.tech.2.1",2), second).verify(request)
    checkpoint(second).verify(request)  # An invalid reply may leave no receipts.
    for bad in ((action("9.other.1"),), (action("8.tech.2.1"),), (action("9.tech.2.4"),),
                (second, first), (first, first), (action("9.tech.2.1",2),)):
        with pytest.raises(ValueError, match="receipt"):
            checkpoint(*bad).verify(request)


@pytest.mark.parametrize("run", os.getenv("SWARM_RECALL_IDS","").split())
def test_recorded_passages(run):
    from scripts.recall_audit import audit
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        report = audit(db, run)
        assert report["shown"] > 0
        assert report["violations"] == {}
        assert report["verified"] > 0
        from swarm_lab.harness.diagnostics import diagnose
        effects = [json.loads(row[0]) for row in db.execute(
            "SELECT payload_json FROM traces WHERE run_id=? AND kind='file_write'", (run,))]
        submissions = {(r["round"],r["agent_id"],r["path"]) for r in effects
                       if r.get("scope") == "shared" and r.get("write_id")}
        diagnostics = diagnose(db, run)
        turns = [(c["round"], f["path"], t) for c in diagnostics["repair_cycles"]
                 for f in c["files"] for t in f["turns"] if t["role"] == "correct"]
        assert len(turns) == diagnostics["metrics"]["correction_assignments"] > 0
        for tick, name, turn in turns:
            assert turn["submitted"] == ((tick, turn["agent"], name) in submissions)
        assert any(not t["submitted"] and t["turn_reads"] for _,_,t in turns)
        assert any(t["submitted"] and t["write_attempts"] for _,_,t in turns)
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("SWARM_PASSAGE_CASE"), reason="Needs the original review database")
async def test_rebuild_review_pair_from_local_evidence():
    from scripts.review_probe import compare, prepare
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)
    run = os.environ["SWARM_PASSAGE_CASE"]
    try:
        pair = prepare(db, run, 1700, 2057, 2095)
        assert pair.base[:-1] == pair.plus[:-1]
        base = pair.base[-1].content.split("\n")
        plus = pair.plus[-1].content.split("\n")
        assert len(plus) == len(base)+1
        added = next(i for i, (a,b) in enumerate(zip(base,plus)) if a!=b)
        excerpt = json.loads(plus.pop(added))["result"]["excerpt"]
        assert base == plus
        assert "disabled=month===0" in excerpt and "disabled=month===11" in excerpt
        assert (await compare(pair, 4, .10, False))["estimated_max_usd"] < .10
        with pytest.raises(ValueError, match="ceiling"):
            await compare(pair, 4, .0001, False)
        with pytest.raises(ValueError):
            prepare(db, run, 1700, 2057, 2050)
        with pytest.raises(ValueError):
            prepare(db, run, 1700, 2074, 2095)
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_WRITER_CASE","").split())
def test_writer_retry_reopens_only_complete_unsaved_work(run):
    from scripts.writer_probe import prepare
    from swarm_lab.harness.agent_turn import rejected_draft
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        pair = prepare(db, run, 863, 870)
        assert pair.base[:-1] == pair.plus[:-1]
        assert "Remove at least 22 words" in pair.plus[-1].content
        assert "Aim for 162 words" in pair.plus[-1].content
        assert "Your rejected draft" not in pair.base[-1].content
        with pytest.raises(ValueError,match="Newer edit"):
            prepare(db, run, 863, 880)
        events = {seq:json.loads(raw) for seq,raw in db.execute(
            "SELECT seq,payload_json FROM events WHERE run_id=? AND seq IN (861,863)", (run,))}
        action = json.loads(events[861]["text"])["actions"][0]
        failure = events[863]
        call = ActionCall(action,failure["turn_id"],failure["action_id"],failure["provider"],[],0,0,0)
        item = ActionReceipt(call,failure)
        ref, line = rejected_draft([item],2200)
        assert ref == call.action_id and line in pair.plus[-1].content
        assert rejected_draft([item],len(line)) == ("","")
        assert rejected_draft([item],len(line)+1) == (ref,line)
        assert not rejected_draft([],2200)[0]
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_WRITER_CASE","").split())
def test_observed_rejection_counts_and_missing_evidence(run):
    from scripts.trace_evaluation import score_run
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        report = score_run(db,run,[{"metric":"unresolved_size_rejections","op":"==","value":0}])
        assert report["checks"][0]["state"] == "fail"
        assert report["metrics"]["size_rejections"] == 3
        assert report["metrics"]["repeated_size_rejections"] == 2
        assert report["metrics"]["unresolved_size_rejections"] == 1
        assert report["metrics"]["rejected_drafts_shown"] == 0
        assert report["metrics"]["missing_files"] == 0
        assert report["metrics"]["peer_accepted"] is False
        assert any(issue["code"] == "size_rejection_without_revision" for issue in report["findings"])
    finally:
        db.close()


def test_focus_requires_a_repeated_complete_ready_target_in_a_multi_file_job():
    from swarm_lab.harness.repair import decision_focus
    states = [{"path":"sample.tsv","state":"decide"}, {"path":"schema","state":"read"}]
    page = dict(path="sample.tsv", ref="ref", offset=0, next_offset=None)
    assert decision_focus(states,[page],{"ref"})[0] == page["path"]
    assert decision_focus(states,[page],set()) is None
    assert decision_focus(states[:1],[page],{"ref"}) is None
    for changed in ({"offset":1},{"path":"schema"},{"ref":"new"},{"next_offset":40}):
        assert decision_focus(states,[{**page,**changed}],{"ref"}) is None


@pytest.mark.parametrize("run", os.getenv("SWARM_FOCUS_CASE","").split())
def test_reviewer_cycle_replay_and_team_acceptance_are_separate(run):
    from scripts.review_probe import prepare_focus
    from scripts.trace_evaluation import score_run
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        pair = prepare_focus(db,run,979)
        assert pair.base[:-1] == pair.plus[:-1]
        assert pair.plus[-1].content.startswith(pair.base[-1].content+"\n")
        assert "student.md alone" in pair.plus[-1].content
        with pytest.raises(ValueError,match="repeated"):
            prepare_focus(db,run,914)
        result = score_run(db,run,[{"metric":"ready_without_verdict","op":"==","value":0}])
        assert result["metrics"]["peer_accepted"] is True
        assert result["checks"][0]["observed"] == 2
        assert result["checks"][0]["state"] == "fail"
        assert result["metrics"]["rejected_drafts_shown"] == 0
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_TARGET_CASE","").split())
def test_compact_current_target_survives_later_dependency_read(run):
    from scripts.review_probe import prepare_focus
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        pair = prepare_focus(db,run,980,restore=True)
        before, after = [x[-1].content.split("\n") for x in (pair.base,pair.plus)]
        differences = [(a,b) for a,b in zip(before,after,strict=True) if a!=b]
        assert len(differences)==1
        short, complete = [json.loads(line)["result"] for line in differences[0]]
        assert short["read_ref"] == complete["read_ref"]
        assert short["write_id"] == complete["write_id"]
        assert short["partial"] and not complete["partial"]
        assert len(differences[0][1])+1 <= pair.config.context_policy.evidence_chars
        text = complete["excerpt"]
        assert len(text)==1025 and text[short["offset"]:short["offset"]+len(short["excerpt"])] == short["excerpt"]
        assert "[day/date]" in text and "[day/date]" not in short["excerpt"]
    finally:
        db.close()
