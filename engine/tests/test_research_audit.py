"""Replay live handoff and evidence failures without contacting any providers."""
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from swarm_lab.harness.acceptance import research_receipts
from swarm_lab.harness.communication_audit import handoff_notices, transfer_notice
from swarm_lab.harness.diagnostics import diagnose
from swarm_lab.harness.research_audit import links


def test_literal_urls_preserve_balanced_parentheses_and_exact_paths():
    url = "https://example.org/review_(paper)?item=2"
    for wrapper in ("**", "_", "`", ""):
        assert links(f"Evidence {wrapper}{url}{wrapper}.") == {url}
    assert links(f"[paper]({url}).") == {url}
    assert url not in links(url + "1")


def test_role_and_status_determine_transfer_instruction():
    def notice(who, answer=None, opened=False):
        return transfer_notice(who, "p", "q", "data.tsv", "x", answer, opened=opened)
    assert "awaiting" in notice("p").lower() and "handoff_ack" not in notice("p")
    assert "Open the private" in notice("q")
    assert "Copy opened" in notice("q", opened=True)
    assert "fs_read" not in transfer_notice("q", "p", "q", "data.tsv", "x", None, grants={"handoff_ack"})
    for answer in ("accepted Confirmed", "blocked Need the schema", "declined Obsolete"):
        assert "already responded" in notice("q", answer)
        assert "handoff_ack" not in notice("q", answer)
        assert "already responded" not in notice("p", answer)


def test_repair_waves_follow_declared_sources():
    from swarm_lab.harness.repair import Assignment, Target, correction_batches
    from swarm_lab.harness.review_policy import Dependency, ReviewPolicy
    roles = {"analysis":"totals.tsv", "definitions":"schema.md", "raw":"data.csv", "ops":"ops.md"}
    jobs = {actor: Assignment("correct", (Target(path,1,actor,"changes",()),)) for actor,path in roles.items()}
    policy = ReviewPolicy(dependencies=(Dependency("schema.md", ("data.csv",)), Dependency("data.csv", ("totals.tsv",))))
    assert correction_batches(jobs,policy) == [["definitions","ops"],["raw"],["analysis"]]
    cycle = ReviewPolicy(dependencies=policy.dependencies + (Dependency("totals.tsv", ("schema.md",)),))
    assert correction_batches(jobs,cycle) == [["ops"],["analysis","definitions","raw"]]
    assert not correction_batches({},policy)


def test_drafting_focus_requires_a_single_missing_assignment_and_repeated_reads():
    from swarm_lab.harness.agent_turn import ContextSnapshot, drafting_focus
    target = ContextSnapshot([], "", missing_drafts=("forecast.tsv",))
    repeats = {"3.d.1.1", "3.d.4.2"}
    grants = {"fs_write"}
    assert "forecast.tsv" in drafting_focus(target, grants, repeats, 2)
    assert not drafting_focus(target, set(), repeats, 2)
    assert not drafting_focus(target, grants, repeats, 4)
    assert not drafting_focus(target, grants, set(), 1)
    assert not drafting_focus(ContextSnapshot([], ""), grants, repeats, 1)
    assert not drafting_focus(ContextSnapshot([], "", missing_drafts=("a","b")), grants, repeats, 1)


def test_search_capacity_uses_grants_and_registered_metadata():
    from swarm_lab.harness.kit import ToolKit, ToolSpec
    from swarm_lab.harness.tools import firecrawl_search, search_snapshot, validate_firecrawl
    from swarm_lab.harness.single_use import SingleUse
    from swarm_lab.harness.review_policy import Research, ReviewPolicy
    policy = ReviewPolicy(reviewers=1, research=Research("paper",2,2))
    grants = {"writer":{"catalog_lookup","fs_write"}, "reviewer":{"fs_read","peer_check"}}
    kit = ToolKit()
    kit.register(ToolSpec("catalog_lookup",SingleUse("catalog_lookup",firecrawl_search,validate_firecrawl,search_snapshot),
                          scope="private",reference_field="hits",research_source="firecrawl"))
    with pytest.raises(ValueError, match="single-use search grants"):
        policy.check_team({"paper":"Check sources"}, grants, kit)
    grants["reviewer"].add("catalog_lookup")
    policy.check_team({"paper":"Check sources"},grants,kit)


@pytest.fixture
def trial():
    run = os.getenv("SWARM_RESEARCH_CASE")
    if not run:
        pytest.skip("Opt in with the recorded research study")
    path = Path(__file__).resolve().parents[1] / "data/runs.sqlite"
    db = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
    try:
        yield db, run
    finally:
        db.close()


def test_live_bold_links_and_unrelated_queries(trial):
    db, run = trial
    reply = json.loads(db.execute("SELECT payload_json FROM events WHERE run_id=? AND seq=383 AND kind='reply'",
                                  (run,)).fetchone()[0])
    memo = json.loads(reply["text"])["actions"][0]["args"]["content"]
    assert "**https://" in memo
    receipts = []
    for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
        payload = json.loads(raw)
        if payload.get("action_id") == "2.a003.6.1":
            break
        receipts.append(SimpleNamespace(kind="tool_call", payload=payload))
    report = research_receipts(receipts, memo)
    assert report["matched_hosts"] == ["barnesandnoble.com", "walmart.com"]
    assert report["matched_queries"] >= 2
    unrelated = research_receipts(receipts, "https://example.invalid/other")
    assert unrelated["queries"] >= 2 and not unrelated["matched_queries"]


def test_live_acceptance_is_not_evidence_of_integration(trial):
    db, run = trial
    metrics = diagnose(db, run)["metrics"]
    assert metrics["search_snapshots"] == metrics["search_snapshots_read"] == 2
    assert metrics["research_transfers"] == metrics["research_transfers_read"] == 1
    assert metrics["research_transfers_shown"] == metrics["handoffs_accepted"] == 1
    assert metrics["research_transfers_overlap"] == 1
    assert metrics["research_transfers_credited"] == 0
    sender, receiver = (handoff_notices(db,run,person)[0] for person in ("a005","a003"))
    assert "Recipient reported accepted" in sender and "already responded" in receiver
    assert "handoff_ack" not in receiver


def test_later_exposure_cannot_credit_an_earlier_write(trial):
    from swarm_lab.harness.research_audit import ResearchAudit
    db, run = trial
    audit = ResearchAudit()
    for seq, actor, kind, raw in db.execute(
            "SELECT seq,agent_id,kind,payload_json FROM events WHERE run_id=? AND kind IN ('prompt','reply') ORDER BY seq",
            (run,)):
        event = json.loads(raw)
        if kind == "prompt":
            # Delay the fitted transfer page beyond every real writing decision.
            transfer = any('"handoff_id"' in m["content"] for m in event["messages"])
            audit.prompt(actor, event, seq + 100000 if transfer else seq)
        else:
            audit.reply(actor, event)
    for kind, raw in db.execute("SELECT kind,payload_json FROM traces WHERE run_id=? ORDER BY seq", (run,)):
        audit.trace(kind, json.loads(raw))
    metrics = audit.report()
    assert metrics["research_transfers_shown"] == 1
    assert metrics["research_transfers_overlap"] == metrics["research_transfers_credited"] == 0


def test_live_reservations_and_private_snapshots_survive_worker_exit(trial):
    from swarm_lab.harness.workspace import Workspace
    db, run = trial
    root = Path(__file__).resolve().parents[1] / "data/workspaces" / run
    owners = set()
    for raw, in db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'
            AND json_extract(payload_json,'$.tool')='firecrawl_search'""", (run,)):
        call = json.loads(raw)
        owner, result = call["agent_id"], call["result"]
        assert call["ok"] and owner not in owners
        owners.add(owner)
        folder = root / "agents" / owner
        with sqlite3.connect((folder / "agent.sqlite").as_uri()+"?mode=ro", uri=True) as local:
            state, receipt = local.execute("SELECT state,receipt FROM single_use WHERE tool=?", (call["tool"],)).fetchone()
        saved = json.loads(receipt)
        assert state == "saved" and saved == result["snapshot"]
        body, version = Workspace(folder, initialize=False).read_version(saved["path"])
        assert all(version[k] == saved[k] for k in ("write_id", "sha256"))
        assert all(hit["url"] in body for hit in result["hits"])
        assert not (root/"shared"/saved["path"]).exists()
    assert len(owners) == 2


def test_repair_preserves_declared_product_identity(trial, tmp_path):
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.output_constraints import revision_error
    from swarm_lab.harness.workspace import Workspace

    db, run = trial
    study = get_teamwork_plugin("calendar_studio")
    shared = Workspace(tmp_path)
    drafts = []
    for raw, in db.execute("SELECT payload_json FROM events WHERE run_id=? AND kind='reply' ORDER BY seq", (run,)):
        reply = json.loads(raw)
        if reply["parse"] != "actions":
            continue
        for action in json.loads(reply["text"])["actions"]:
            if action.get("tool") != "fs_write":
                continue
            args = action["args"]
            if args["path"] == "decision.md":
                shared.write("decision.md", args["content"], agent_id="lead", round_index=1)
            if args["path"] == "calendar.html":
                drafts.append(args["content"])
    assert len(drafts) == 2
    assert revision_error(study, shared, "calendar.html", drafts[0]) is None
    assert "Week Zero 2027" in revision_error(study, shared, "calendar.html", drafts[1])
    assert revision_error(study, shared, "plan.md", drafts[1]) is None
    assert revision_error(get_teamwork_plugin("newsletter"), shared, "calendar.html", drafts[1]) is None
