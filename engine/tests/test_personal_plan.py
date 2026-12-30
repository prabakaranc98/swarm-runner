"""Private plan contracts plus opt-in verification of provider-backed traces."""
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.newsletter import Newsletter
from swarm_lab.harness.acceptance import review_batches, review_restrictions
from swarm_lab.harness.disputes import PanelJob
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_store import AgentStore
from swarm_lab.harness.agent_turn import (
    ActionCall, ActionReceipt, ContextSnapshot, TurnCursor, TurnPersistence, TurnPorts,
    TurnProfile, TurnRequest, fit_with_plan,
)
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.diagnostics import diagnose
from swarm_lab.harness.personal_plan import project_plan
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage


def harness(space, actor="reviewer", granted=True):
    kit = study_kit(Newsletter(), enable_wait=False)
    assert "plan_update" not in kit.default_permissions()
    tools = {"fs_read", "fs_write"}
    if granted:
        tools.add("plan_update")
    return AgentHarness(actor, space, kit=kit, permissions=frozenset(tools))


def test_unlinked_earlier_intention_does_not_become_a_current_instruction():
    saved = dict(revision=3, round=1, body={**PLAN, "sources":{}})
    current, now = project_plan(saved, None, current_round=1)
    prior, later = project_plan(saved, None, current_round=2)
    assert now["state"] == "current" and PLAN["next"] in current
    assert later["state"] == "unverified" and PLAN["objective"] in prior
    assert PLAN["next"] not in prior and saved["body"]["next"] == PLAN["next"]


async def snapshot(agent, tick=1, restricted=False):
    async def current():
        return ContextSnapshot([], "Current workspace")

    profile = TurnProfile(build_prompt=agent.with_environment,
                          available_tools=frozenset() if restricted else agent.permissions)
    request = TurnRequest(agent.agent_id, tick, "Review the allocations", 100, profile)
    # Only exercise the host's context port. No completion, reply or model action is created.
    ports = TurnPorts(current, agent.memory_port(list, round_index=tick), None, None, None, None, None)
    return (await agent._evidence_ports(request, ports).context()).personal_plan


async def tool(agent, name="plan_update", tick=1, **args):
    return await agent.run_tool(round_index=tick, tool=name, args=args, live_search=False)


PLAN = dict(objective="Check capacity", question="Is a 9 seat reserve defensible?", next="Check overflow")


def test_default_and_restricted_profiles_use_the_same_grants_as_the_environment(tmp_path):
    agent = harness(SwarmSpace(tmp_path, ["reviewer"]))
    try:
        for granted, expected in ((None, agent.permissions), (frozenset(), frozenset()),
                                  (frozenset({"unknown", "fs_read"}), frozenset({"fs_read"}))):
            profile = TurnProfile(lambda _: [ChatMessage(role="user", content="Inspect")], available_tools=granted)
            request = TurnRequest("reviewer", 1, "Inspect", 100, profile)
            assert agent._bind_request(request).profile.available_tools == expected
            bound = agent._bind_request(request, include_environment=True).profile
            text = " ".join(m.content for m in bound.build_prompt(None))
            assert "Inspect" in text
            assert ("plan_update" in text) == ("plan_update" in expected)
            assert bound.available_tools == expected
    finally:
        agent.close()


async def test_dependency_is_current_private_and_from_a_prior_reply(tmp_path):
    space = SwarmSpace(tmp_path, ["author", "reviewer"])
    record = space.write_shared("author", "capacity.csv", "20,9", round_index=1)
    writer = harness(space, "author")
    agent = harness(space)
    try:
        args = dict(PLAN, sources=["capacity.csv"])
        assert await snapshot(agent) is None
        assert (await tool(agent, **args))["error_code"] == "plan_unread"
        assert (await tool(agent, "fs_read", path="capacity.csv", scope="shared"))["ok"]
        forged = {"capacity.csv": record["write_id"]}
        assert (await tool(agent, **args, _prior_reads=forged))["error_code"] == "plan_unread"
        await snapshot(agent)
        result = await tool(agent, **args)
        assert result["ok"] and result["result"]["dependency_writes"] == forged
        assert PLAN["question"] not in json.dumps(result)
        assert (await tool(agent, **args))["error_code"] == "plan_conflict"
        assert not (await tool(agent, **args, scope="shared"))["ok"]
        assert await snapshot(writer) is None
        assert await snapshot(agent, restricted=True) is None
        assert not (await tool(agent, "fs_write", path="notes/../agent.sqlite",
                               content="overwrite", scope="private"))["ok"]
        agent.close()
        agent = harness(space)
        text, meta = await snapshot(agent, 9)
        assert PLAN["question"] in text and meta["state"] == "current" and meta["source_round"] == 1
        space.write_shared("author", "capacity.csv", "24,4", round_index=10)
        text, meta = await snapshot(agent, 11)
        assert meta["state"] == "stale" and "capacity.csv" in text
        assert all(value not in text for value in PLAN.values())
        assert (await tool(agent, **PLAN, revision=1, sources=[]))["error_code"] == "plan_sources"
        assert (await tool(agent, **PLAN, revision=1))["error_code"] == "plan_unread"
        assert (await tool(agent, "fs_read", path="capacity.csv", scope="shared"))["ok"]
        assert (await snapshot(agent, 11))[1]["state"] == "stale"
        updated = dict(PLAN, question="Can 4 reserve seats cover delays?")
        result = await tool(agent, tick=11, **updated, revision=1)
        assert result["result"]["replaced_stale"]
        text, meta = await snapshot(agent, 12)
        assert meta["revision"] == 2 and updated["question"] in text and PLAN["question"] not in text
        space.shared.resolve("capacity.csv").write_text("changed externally")
        assert (await snapshot(agent, 13))[1]["state"] == "stale"
        assert (await tool(agent, tick=13, retire=True, revision=2))["ok"]
        assert (await snapshot(agent, 14))[1]["state"] == "retired"
        assert agent.store.plan()["body"] == {}
        assert (await tool(agent, **PLAN, revision=3))["ok"]
    finally:
        agent.close()
        writer.close()


async def test_grants_bounds_and_permissions(tmp_path):
    space = SwarmSpace(tmp_path, ["reviewer"])
    agent = harness(space, granted=False)
    try:
        assert not (await tool(agent, **PLAN))["ok"]
        assert "plan_update" not in agent.with_environment([], actions=True)[0].content
    finally:
        agent.close()
    agent = harness(space)
    try:
        agent.kit.register(ToolSpec("shared_edit", list, scope="shared", effect="private_memory"))
        allowed = frozenset({"shared_edit", "plan_update", "fs_write", "fs_read"})
        assert set(review_restrictions(agent.kit, allowed)) == {"fs_write", "shared_edit"}
        panel = PanelJob("panel", (), (), (), "id")
        assert "plan_update" in panel.disabled(agent.kit, allowed)
        for bad in (dict(revision=False), dict(sources="file"), dict(question=" "),
                    dict(next="x"*161), dict(retire=True), dict(unexpected=1)):
            assert not (await tool(agent, **{**PLAN, **bad}))["ok"]
        assert agent.store.plan()["revision"] == 0
        assert "plan_update" in agent.with_environment([], actions=True)[0].content
        assert "fs_read" not in agent.with_environment([], actions=True, omit_tools=("fs_read",))[0].content
    finally:
        agent.close()


def test_store_old_revision_cannot_overwrite_another_commit(tmp_path):
    first, second = (AgentStore(tmp_path / "agent.sqlite") for _ in range(2))
    try:
        assert first.replace_plan(0, 1, PLAN)
        assert not second.replace_plan(0, 2, {})
        assert second.plan()["body"] == PLAN
    finally:
        first.close()
        second.close()


def test_fitting_drops_whole_plan_before_losing_the_goal(tmp_path):
    plan = project_plan(dict(revision=3, round=1, body=PLAN), SwarmSpace(tmp_path, []).shared)
    messages = [ChatMessage(role="system", content="Shared objective: check seats"),
                ChatMessage(role="user", content="Goal: audit\n" + "a"*1000)]
    for limit, shown in [(120, False), (500, False), (1400, True)]:
        fitted, audit = fit_with_plan(messages, plan, limit=limit, keep=["Goal: audit"])
        text = fitted[-1].content
        assert "Goal: audit" in text and audit["shown"] == shown
        assert text.count("Private plan") == int(shown) and (PLAN["next"] in text) == shown
        assert sum(len(m.content) for m in fitted) <= limit
    for limit in (12000, 32000):
        last = ChatMessage(role="user", content="x" * (limit - 90) + "Error: latest action failed")
        fitted, audit = fit_with_plan([messages[0], last], plan, limit=limit, keep=[])
        assert fitted[-1] == last and not audit["shown"]


@pytest.mark.parametrize("mid_batch", [False, True])
async def test_resume_preserves_pre_dispatch_evidence(tmp_path, mid_batch):
    space = SwarmSpace(tmp_path, ["author", "reviewer"])
    agent = harness(space)
    try:
        for path in ("before", "during"):
            space.write_shared("author", path, "evidence", round_index=1)
        await tool(agent, "fs_read", path="before", scope="shared")
        saved = []

        async def context():
            return ContextSnapshot([], "workspace")

        request = TurnRequest("reviewer", 2, "compare", 100,
                              TurnProfile(agent.with_environment, available_tools=agent.permissions))
        ports = TurnPorts(context, agent.memory_port(list, round_index=2), None, None, None, None, None,
                          persistence=TurnPersistence(saved.append, saved.clear))
        bound = agent._evidence_ports(request, ports)
        await bound.context()
        calls = tuple(ActionCall(dict(action="tool", tool=name), "2.reviewer.1", f"2.reviewer.1.{i}",
                                  "openai", [], 1, 0, 0)
                      for i, name in enumerate(["fs_read", "plan_update"], 1))
        receipts = ()
        if mid_batch:
            result = await tool(agent, "fs_read", path="during", scope="shared")
            receipts = (ActionReceipt(calls[0], result),)
        cursor = TurnCursor(step=1, calls=calls, next_action=len(receipts), receipts=receipts, accepted=(),
                            prior_heard={}, initial_tool_result=None, feedback=(), missing_reads=(),
                            prior_missing=(), last_public="", talk_follow_up=False, work_used=len(receipts))
        bound.persistence.save(cursor)
        restored = TurnCursor.model_validate_json(saved[0].model_dump_json())
        agent.close()
        agent = harness(space)
        from dataclasses import replace
        agent._evidence_ports(request, replace(ports, persistence=replace(ports.persistence, resume=restored)))
        assert not (await tool(agent, **PLAN, sources=["during"]))["ok"]
        assert (await tool(agent, **PLAN, sources=["before"]))["ok"]
    finally:
        agent.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_PLAN_IDS", "").split())
def test_live_plan_receipts_and_inputs(run):
    path = Path(__file__).resolve().parents[1] / "data/runs.sqlite"
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        status, cfg = db.execute("SELECT status,config_json FROM runs WHERE id=?", (run,)).fetchone()
        assert status in ("completed", "failed", "budget_exhausted") and json.loads(cfg)["provider"] != "mock"
        reads, plans, latest = {}, {}, {}
        for kind, raw in db.execute("SELECT kind,payload_json FROM traces WHERE run_id=? "
                                    "AND kind IN ('tool_call','file_write') ORDER BY seq", (run,)):
            p = json.loads(raw)
            if kind == "file_write":
                if p["scope"] == "shared":
                    latest[p["path"]] = p["write_id"]
                continue
            if not p["ok"]:
                continue
            r, actor = p["result"], p["agent_id"]
            if p["tool"] == "fs_read" and r.get("scope") == "shared" and r.get("content"):
                reads[actor, r["path"], r.get("write_id")] = p["turn_id"]
            if p["tool"] != "plan_update":
                continue
            prior = plans.get((actor, r["revision"] - 1))
            assert prior or r["revision"] == 1
            old = prior["result"]["dependency_writes"] if prior else {}
            assert r["replaced_stale"] == any(latest.get(name) != version for name, version in old.items())
            for source, version in r["dependency_writes"].items():
                assert latest[source] == version
                assert reads[actor, source, version] != p["turn_id"]
            plans[actor, r["revision"]] = p
        assert plans
        audit = diagnose(db, run)
        later, stale = set(), set()
        for actor, raw in db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? AND kind='prompt'", (run,)):
            p = json.loads(raw)
            meta = p.get("plan_input")
            if not meta or not meta["shown"]:
                continue
            key = actor, meta["revision"]
            saved = plans[key]
            assert saved["round"] == meta["source_round"]
            user = "\n".join(m["content"] for m in p["messages"] if m["role"] == "user")
            line = next(x for x in user.splitlines() if x.startswith("Private plan revision "))
            if meta["state"] == "stale":
                assert "Prior contents withheld" in line and '"question":' not in line
                stale.add(key)
            elif meta["state"] == "current":
                assert json.dumps(" ".join(saved["args"]["question"].split()), ensure_ascii=False) in line
                if p["round"] > saved["round"]:
                    later.add(key)
        assert audit["metrics"]["plans_recalled"] == len(later)
        assert audit["metrics"]["plans_stale"] == len(stale)
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_MISSING_LEAD_IDS", "").split())
def test_replay_previously_stranded_lead(run):
    """Reconstruct a recorded pre-review boundary. No new actions or replies."""
    path = Path(__file__).resolve().parents[1] / "data/runs.sqlite"
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        config = json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
        assert config["provider"] != "mock"
        phase = next(event for raw, in db.execute(
            "SELECT payload_json FROM events WHERE run_id=? AND kind='round_started' ORDER BY seq", (run,)
        ) if (event := json.loads(raw)).get("review_batches"))
        authors = {}
        for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='file_write' ORDER BY seq", (run,)):
            p = json.loads(raw)
            if p["scope"] == "shared" and p["round"] < phase["round"] and p["bytes"]:
                authors[p["path"]] = p["agent_id"]
        leads = config["file_leads"]
        stranded = {actor for name, actor in leads.items() if name not in authors
                    and actor in phase["review_batches"]["review"]}
        assert stranded
        checks = [dict(path=name, author=authors.get(name), state="needs review" if name in authors else "missing")
                  for name in leads]
        grants = {actor: set(names) for actor, names in config["tool_permissions"].items()}
        batches = dict(review_batches(phase["speakers"], {"checks": checks}, grants, leads=leads))
        assert stranded <= set(batches["repair"])
        assert set(batches["review"]).isdisjoint(batches["repair"])
        assert sorted(batches["repair"] + batches["review"]) == sorted(phase["speakers"])
    finally:
        db.close()
