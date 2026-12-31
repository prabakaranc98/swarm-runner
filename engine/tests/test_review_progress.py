"""Host checks against real workspace operations and fitted inputs. No model completions."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.newsletter import Newsletter
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness import repair
from swarm_lab.harness.acceptance import peer_tool
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    ActionCall, ActionReceipt, ContextSnapshot, TurnPorts, TurnProfile, TurnRequest, fitted_pages,
    pending_submission,
)
from swarm_lab.harness.context import bound_text, project_result
from swarm_lab.harness.kit import default_kit
from swarm_lab.harness.review_policy import Dependency, ReviewPolicy
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace


def check(path, author, **extra):
    return dict(path=path, version=1, state="needs review", write_id=path,
                author=author, reviews=[], **extra)


def test_missing_first_draft_can_move_but_authored_revision_cannot():
    path = "schedule.tsv"
    gate = {"checks": [dict(path=path, version=0, state="missing", author=None, reviews=[])]}
    grants = {"lead": {"fs_read", "fs_write"}, "peer": {"fs_read", "peer_check"},
              "other": {"fs_read", "fs_write"}, "reader": {"fs_read"}}
    def editors(previous):
        return list(repair.plan_corrections(gate, grants, leads={path:"lead"},
                                           previous_drafts={path:previous})[0])
    assert editors(set()) == ["lead"]
    assert editors({"lead"}) == ["other"]
    assert editors({"lead","other"}) == ["lead"]
    gate["checks"][0].update(author="lead", state="changes", version=1)
    assert editors({"lead"}) == ["lead"]
    del grants["lead"]
    assert editors({"lead"}) == []


@pytest.mark.parametrize("run", os.getenv("SWARM_MISSING_DRAFT_IDS", "").split())
def test_replan_after_actual_missing_draft(run, monkeypatch):
    """Replay assignments only. No claims about a substitute's eventual output."""
    # Restore the recorded tool inventory offline. The replay consumes only saved receipts.
    from swarm_lab.config import get_settings
    monkeypatch.setattr(get_settings(), "firecrawl_api_key", "offline-replay-only")
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.capabilities import study_kit
    from swarm_lab.harness.diagnostics import diagnose
    from swarm_lab.harness.kit import permissions_for

    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        status, raw = db.execute("SELECT status,config_json FROM runs WHERE id=?", (run,)).fetchone()
        config = resolve_run_config(json.loads(raw))
        assert status == "failed" and config.provider != "mock"
        report = diagnose(db, run)
    finally:
        db.close()
    plugin = get_teamwork_plugin(config.experiment)
    kit = study_kit(plugin, enable_wait=False)
    grants = {a.id:permissions_for(config, a.id, kit) for a in plugin.build_agents(config)}
    observed = 0
    for cycle in report["repair_cycles"]:
        for item in cycle["files"]:
            if item["before"]["state"] != "missing" or item["after"]["state"] != "missing":
                continue
            actors = {t["agent"] for t in item["turns"] if t["role"] == "correct"}
            if not actors:
                continue
            target = item["after"]
            jobs, blocked = repair.plan_corrections({"checks":[dict(target, reviews=[])]}, grants,
                leads=config.file_leads, previous_drafts={item["path"]:actors})
            assert not blocked and len(jobs) == 1 and set(jobs).isdisjoint(actors)
            assert {"fs_read","fs_write"} <= grants[next(iter(jobs))]
            observed += 1
    assert observed


def test_spares_cover_every_feasible_file_once_and_never_retry_a_vote():
    grants = {who: {"fs_read", "peer_check"} for who in "ABCD"}
    gate = {"checks": [check("x", "A"), check("y", "C"), check("z", "C")]}
    primary, _ = repair.plan_rechecks(gate, gate, grants, {"A", "B", "C"})
    reserve = repair.plan_uncovered(gate, grants, {"D"}, primary)
    assert set(reserve) == {"A", "B", "C"}
    assert {job.targets[0].path for job in reserve.values()} == set("xyz")
    assert all(job.targets[0].author != actor for actor, job in reserve.items())
    gate["checks"][0]["reviews"] = [{"reviewer": "D", "verdict": "changes", "evidence": "x"}]
    gate["checks"][1]["state"] = "approved"
    assert [r.targets[0].path for r in repair.plan_uncovered(gate, grants, {"D"}, primary).values()] == ["z"]


def test_optional_read_still_requires_the_source_to_exist():
    grants = {"reader": {"fs_read", "peer_check"}}
    check_row = check("report", "writer", dependencies=[{"path": "schema", "require_read": False}])
    gate = {"checks": [check_row]}
    job = repair.Assignment("recheck", (repair.Target.from_check(check_row),))
    progress = repair.ReviewProgress()
    progress.record(dict(path="report", write_id="report", offset=0, next_offset=None))
    assert progress.describe(job, gate)[0][0]["state"] == "blocked"
    assert not repair.plan_rechecks(gate, gate, grants, set())[0]
    assert not repair.plan_uncovered(gate, grants, set(), {"other": job})
    gate["checks"].append(check("schema", "architect"))
    assert progress.describe(job, gate)[0][0]["state"] == "decide"


@pytest.mark.asyncio
async def test_recheck_needs_a_prior_displayed_page_and_current_basis(tmp_path):
    kit = default_kit()
    policy = ReviewPolicy(dependencies=(Dependency("schema", ("rows.tsv",)),))
    kit.register(peer_tool({"rows.tsv":"inspect", "schema":"layout"}, policy))
    space = SwarmSpace(tmp_path, ["writer", "reader"])
    agent = AgentHarness("reader", space, kit=kit, permissions=frozenset({"fs_read", "peer_check"}))
    versions = {path: space.write_shared("writer", path, text, round_index=1)["write_id"]
                for path, text in [("schema", "甲"*11000+"END"), ("rows.tsv", "a"*13000)]}

    async def context():
        return ContextSnapshot([], "Review files")

    events = []
    async def observe(kind, item):
        events.append(kind)

    async def execute(call):
        return await agent.run_tool(round_index=2, tool=call.action["tool"], args=call.action["args"], live_search=False)

    request = agent._bind_request(TurnRequest("reader", 2, "Review", 100, TurnProfile(agent.with_environment)))
    ports = agent._evidence_ports(request, TurnPorts(context, None, None, execute, None, observe, None))
    async def action(name, ref, **args):
        call = ActionCall(dict(action="tool", tool=name, args=dict(scope="shared", **args)),
                          "2.reader.1", ref, "openai", [], 0, 0, 0)
        result = await ports.tool(call)
        return ActionReceipt(call, result)

    async def vote():
        return (await action("peer_check", "vote", path="rows.tsv", verdict="changes",
                             evidence="Rows do not match the current schema.", _prior_reads=versions)).outcome

    try:
        await ports.context()
        reads = [await action("fs_read", path, path=path) for path in versions]
        assert (await vote())["error_code"] == "review_wait_for_read"
        projected = [project_result(json.dumps(r.outcome), versions) for r in reads]
        batch = bound_text("\n".join(r[0] for r in projected), 18000, durable="trace")
        assert "END" in batch
        pages = fitted_pages(reads, projected, batch)
        assert [p["path"] for p in pages] == ["schema"]
        await ports.observe("prompt", dict(turn_id="first", shared_pages=pages))
        await ports.observe("reply", dict(turn_id="first"))
        assert (await vote())["error_code"] == "review_wait_for_read"
        assert not fitted_pages(reads, projected, projected[0][0][:500])
        assert not fitted_pages(reads, [(projected[0][0], True)], batch)
        pages = fitted_pages(reads, projected, projected[1][0])
        assert pages[0]["next_offset"] == 12000
        await ports.observe("prompt", dict(turn_id="second", shared_pages=pages))
        await ports.observe("reply", dict(turn_id="second"))
        assert (await vote())["ok"]
        progress = repair.ReviewProgress()
        progress.record(pages[0])
        row = check("rows.tsv", "writer")
        row["write_id"] = versions["rows.tsv"]
        job = repair.Assignment("recheck", (repair.Target.from_check(row),))
        gate = {"checks": [row]}
        assert "offset 12000" in progress.describe(job, gate)[1]
        tail = await action("fs_read", "last", path="rows.tsv", offset=12000)
        line = project_result(json.dumps(tail.outcome), versions)
        progress.record(fitted_pages([tail], [line], line[0])[0])
        assert progress.describe(job, gate)[0][0]["state"] == "decide"
        assert not progress.complete_refs(job, versions)  # Two pages cannot become a single read.
        progress.record(dict(path="rows.tsv",write_id=versions["rows.tsv"],offset=0,next_offset=None,ref="single"))
        assert progress.complete_refs(job, versions) == ("single",)
        assert not progress.complete_refs(job, {"rows.tsv":"newer"})
        row["write_id"] = "changed"
        assert progress.describe(job, gate)[0][0]["state"] == "read"
        space.write_shared("writer", "schema", "new", round_index=3)
        assert not (await vote())["ok"]
    finally:
        agent.close()


@pytest.mark.asyncio
async def test_submission_error_reaches_agent_after_intervening_read(tmp_path):
    config = resolve_run_config(dict(experiment="newsletter", provider="openai", n_agents=4,
        output_constraints=[dict(path="student.md", unit="words", minimum=1, maximum=2)]))
    store = RunStore(tmp_path / "lab.sqlite")
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    engine = TeamworkEngine(store, None, tmp_path)
    plugin = Newsletter()
    agent = plugin.build_agents(config)[0]
    space = SwarmSpace(tmp_path / "work", [agent.id])
    harness = AgentHarness(agent.id, space)
    trace = TraceLog(store, "r")
    locks = {name: asyncio.Lock() for name in ("space","seq")}
    seq = {"seq": 1}
    job = repair.Assignment("correct", (repair.Target("student.md", 0, None, "missing", ()),))
    async def send(tool, path, **options):
        action = dict(action="tool", tool=tool, args=dict(scope="shared", path=path, **options))
        call = ActionCall(action, "1.a000.1", tool, "openai", [], 0, 0, 0)
        result = await engine._apply_action(run_id="r", config=config, plugin=plugin, agent=agent, round_index=1,
            space=space, harness=harness, channel=None, messages=[], trace=trace, action=action, seq_box=seq,
            locks=locks, tokens=0, cost=0, latency_ms=0, repair_job=job, link=call.trace_link())
        return ActionReceipt(call, result)
    try:
        space.write_shared(agent.id, "notes.txt", "outline", round_index=1)
        rejected = await send("fs_write", "student.md", content="over the limit")
        assert rejected.outcome["error_code"] == "output_constraint"
        read = await send("fs_read", "notes.txt")
        assert read.outcome["ok"]
        latest = project_result(json.dumps(read.outcome), None)[0]
        reminder = pending_submission([rejected, read], latest)
        from swarm_lab.harness.agent_turn import rejected_draft
        assert "over the limit" in rejected_draft([rejected, read], 500)[1]
        prompts = plugin.messages(agent=agent, config=config, round_index=1, heard=[], workspace_listing="",
                                  memory_notes=[], last_tool_result=latest+"\n"+reminder)
        assert "3 words" in prompts[-1].content
        saved = await send("fs_write", "student.md", content="fits")
        assert saved.outcome["ok"] and not pending_submission([rejected, read, saved], "")
        assert rejected_draft([rejected, read, saved], 500) == ("", "")
    finally:
        store.close()
        harness.close()
