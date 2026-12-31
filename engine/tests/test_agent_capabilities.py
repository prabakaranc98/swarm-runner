import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.planner.plugin import DESIGN_FILE, SCHEMA_EXAMPLE, PlannerPlugin
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.context_documents import CONTEXT_READ, ContextDocument, ContextPack
from swarm_lab.harness.kit import ToolKit
from swarm_lab.harness.manager import RunManager, reset_run_manager
from swarm_lab.harness.mcp_tools import bind_read_only_tool
from swarm_lab.harness.skills import Skill
from swarm_lab.harness.swarm_harness import SwarmHarness
from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.main import app
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, CompletionResult


def state(identity: str) -> AgentState:
    return AgentState(id=identity, role="teammate", private_goal="shared team goal",
                      incentive="shared", stance="ready")


@pytest.mark.asyncio
async def test_skill_metadata_and_read_respect_individual_selection(tmp_path):
    agents = [state("a000"), state("a001")]
    config = RunConfig(n_agents=2, agent_skills={"a001": []})
    space = SwarmSpace(tmp_path, [agent.id for agent in agents])
    skill = Skill("design-review", "2", "Review physical designs.", "Ask for dimensions.")
    swarm = SwarmHarness(space, agents, config, SimpleNamespace(skills=(skill,)))
    try:
        first, second = (swarm.harness(agent.id) for agent in agents)
        prompt = [ChatMessage(role="system", content="Shared objective: Design something.")]
        assert "design-review (2)" in first.with_environment(prompt)[0].content
        assert "Ask for dimensions" not in first.with_environment(prompt)[0].content
        assert "design-review" not in second.with_environment(prompt)[0].content
        kwargs = dict(round_index=1, tool="skill_read", args={"name": skill.name}, live_search=False)
        result = await first.run_tool(**kwargs)
        assert result["ok"] and result["result"]["instructions"] == skill.instructions
        assert not (await second.run_tool(**kwargs))["ok"]
    finally:
        swarm.close()


@pytest.mark.asyncio
async def test_mcp_bound_tool_uses_same_harness_permissions(tmp_path):
    calls = []

    class Client:
        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            return {"structuredContent": {"label": "Early prototype"}}

    space = SwarmSpace(tmp_path, ["a000", "a001"])
    kit = ToolKit()
    spec = bind_read_only_tool(Client(), server="catalog", tool="lookup", description="Look up a product")
    kit.register(spec)
    allowed = AgentHarness("a000", space, kit=kit, permissions=frozenset({spec.name}))
    denied = AgentHarness("a001", space, kit=kit)
    try:
        kwargs = dict(round_index=1, tool=spec.name, args={"query": "planner"}, live_search=False)
        assert not (await denied.run_tool(**kwargs))["ok"]
        result = await allowed.run_tool(**kwargs)
        assert calls == [("lookup", {"query": "planner"})]
        assert result["ok"] and "Early prototype" in result["result"]["content"]
    finally:
        allowed.close()
        denied.close()


def test_checkpoint_reopens_private_working_context(tmp_path: Path):
    space = SwarmSpace(tmp_path, ["a000", "a001"])
    first = AgentHarness("a000", space)
    first.last_tool = "Result to use on the next turn"
    first.checkpoint("main", 1, "acted", ["One decision"])
    first.close()
    reopened = AgentHarness("a000", space)
    peer = AgentHarness("a001", space)
    try:
        assert peer.restore_checkpoint() is None
        checkpoint = reopened.restore_checkpoint()
        assert checkpoint["tick"] == 1 and checkpoint["memory"] == ["One decision"]
        assert reopened.last_tool == "Result to use on the next turn"
    finally:
        reopened.close()
        peer.close()


def test_population_minimum_and_skill_selection_are_use_case_specific():
    assert resolve_run_config({"experiment": "mobile_planner", "n_agents": 1}).n_agents == 1
    with pytest.raises(ValueError, match="at least three"):
        resolve_run_config({"experiment": "majority", "n_agents": 2})
    with pytest.raises(ValueError, match="Unknown agent or skill"):
        resolve_run_config({"experiment": "mobile_planner", "agent_skills": {"a000": ["missing"]}})
    with pytest.raises(ValueError, match="Unknown agent in tool grant"):
        resolve_run_config({"experiment": "mobile_planner", "n_agents": 1, "tool_permissions": {"a001": []}})
    with pytest.raises(ValueError, match="Unknown tool in grant"):
        resolve_run_config({"experiment": "mobile_planner", "tool_permissions": {"a000": ["mcp.external.lookup"]}})
    with pytest.raises(ValueError, match="Unknown tool in grant"):
        resolve_run_config({"experiment": "mobile_planner", "scheduling": "rounds", "tool_permissions": {"a000": ["work_wait"]}})


def test_context_read_pages_catalog_and_unicode_body_without_changing_version():
    body = "🧩設計" * 150
    documents = [ContextDocument(id=f"brief-{index}", title="Design context", content=body) for index in range(7)]
    tool = ContextPack(documents).tool()
    first = tool.handler(agent_id="a000", args={})
    second = tool.handler(agent_id="a000", args={"offset": first["next_offset"]})
    assert [item["id"] for page in (first, second) for item in page["documents"]] == [doc.id for doc in documents]
    assert second["next_offset"] is None
    pages = []
    offset = 0
    while offset is not None:
        result = tool.handler(agent_id="a000", args={"id": documents[0].id, "offset": offset})
        assert result["sha256"] == documents[0].metadata()["sha256"]
        pages.append(result["content"])
        offset = result["next_offset"]
    assert "".join(pages) == body


def test_context_documents_validate_their_study_audience_and_ids():
    note = {"id": "brief", "title": "Project brief", "content": "Write a draft."}
    with pytest.raises(ValueError, match="IDs must be unique"):
        resolve_run_config({"experiment": "mobile_planner", "context_documents": [note, note]})
    with pytest.raises(ValueError, match="Unknown agent in audience"):
        resolve_run_config({
            "experiment": "mobile_planner", "n_agents": 1,
            "context_documents": [{**note, "agents": ["a001"]}],
        })
    with pytest.raises(ValueError, match="require a teamwork study"):
        resolve_run_config({"experiment": "majority", "context_documents": [note]})


@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
@pytest.mark.parametrize("value,withheld", [("INPUT-amber", False), ("INPUT-indigo", False), ("INPUT-amber", True)])
def test_run_documents_drive_planner_via_an_authorized_teammate(tmp_path, scheduling, value, withheld):
    note = "notes/requirement.md"
    restricted = ContextDocument(id="requirement", title="Journal requirement", content=value, agents=[] if withheld else ["a000"])

    class Policy:
        name = "openai"
        default_model = "fixture"

        def __init__(self):
            self.steps = {}

        def available(self):
            return True

        async def complete(self, messages, *, model, max_tokens):
            agent = re.search(r"You are (a\d+)", messages[0].content)[1]
            prompt = messages[-1].content
            step = self.steps.get(agent, 0)
            self.steps[agent] = step + 1
            actions = [{"action": "pass"}]
            if step == 0:
                assert value not in prompt and f"Tool {CONTEXT_READ}:" in messages[0].content
                actions = [{"action": "tool", "tool": CONTEXT_READ, "args": {}}]
            elif step == 1:
                if agent == "a000" and not withheld:
                    assert '"id": "requirement"' in prompt
                else:
                    assert '"id": "requirement"' not in prompt
                if agent == "a001" or not withheld:
                    actions = [{"action": "tool", "tool": CONTEXT_READ, "args": {"id": "requirement"}}]
            elif agent == "a001" and step == 2:
                assert value not in prompt
                assert "Context document is unavailable for this agent" in prompt
                actions = [{"action": "tool", "tool": "fs_read", "args": {"scope": "shared", "path": note}}]
            elif step == (2 if agent == "a000" else 3) and value in prompt:
                path, content = note, value
                if agent == "a001":
                    path = DESIGN_FILE
                    content = SCHEMA_EXAMPLE.model_copy(update={
                        "journal": SCHEMA_EXAMPLE.journal.model_copy(update={"prompt": value}),
                    }).model_dump_json()
                ref = re.findall(r'"read_ref": "([^"]+)"', prompt)[-1]
                actions = [{"action": "tool", "tool": "fs_write", "uses": [ref], "args": {
                    "scope": "shared", "path": path, "content": content,
                }}]
            return CompletionResult(
                text=json.dumps({"actions": actions}), provider=self.name, model=model,
                input_tokens=20, output_tokens=10, latency_ms=1,
            )

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = Policy()
    manager = reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        response = client.post("/runs", json={
            "experiment": "mobile_planner", "provider": "openai", "model": "fixture",
            "scheduling": scheduling, "n_agents": 2, "rounds": 1, "concurrency": 1, "purpose": "work",
            "context_documents": [
                {"id": "brief", "title": "Project brief", "content": "Review the journal section."},
                restricted.model_dump(),
            ],
        })
        assert response.status_code == 200, response.text
        run_id = response.json()["id"]
        client.portal.call(wait_for_run, manager, run_id)
        record = client.get(f"/runs/{run_id}").json()
        assert value not in json.dumps(record)
        replay = client.get(f"/runs/{run_id}/replay").json()
        document_calls = [row["payload"] for row in replay["trace"]
                          if row["kind"] == "tool_call" and row["payload"].get("tool") == CONTEXT_READ]
        reads = [row for row in document_calls if (row["result"] or {}).get("read_ref")]
        manifest = replay["teamwork"]["context_documents"]
        assert value not in json.dumps(manifest)
        assert manifest[-1]["sha256"] == restricted.metadata()["sha256"]
        assert not any(value in json.dumps(row) for row in document_calls if row["agent_id"] == "a001")
        if withheld:
            assert record["stop_reason"] == "required_artifact_missing"
            assert reads == []
        else:
            assert record["status"] == "completed"
            assert len(reads) == 1 and reads[0]["agent_id"] == "a000"
            assert reads[0]["result"]["sha256"] == restricted.metadata()["sha256"]
            assert json.loads((manager.workspace_root / run_id / "shared" / DESIGN_FILE).read_text())["journal"]["prompt"] == value
            writes = [row["payload"] for row in replay["trace"] if row["kind"] == "file_write"]
            assert next(row for row in writes if row["path"] == note)["uses"] == [reads[0]["action_id"]]


async def wait_for_run(manager, run_id):
    if task := manager._tasks.get(run_id):
        await task


@pytest.mark.asyncio
@pytest.mark.parametrize("catalog_value", ["SEED-amber", "SEED-indigo", None])
async def test_shared_result_depends_on_a_teammates_mcp_input(tmp_path, monkeypatch, catalog_value):
    calls = []
    note = "notes/design-reference.md"

    class Client:
        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            return {"structuredContent": {"journal_prompt": catalog_value}}

    source = bind_read_only_tool(Client(), server="fixture", tool="design_context", description="Read a design requirement")
    tools = PlannerPlugin.extra_tools
    monkeypatch.setattr(PlannerPlugin, "extra_tools", lambda self: (*tools(self), source))

    class Policy:
        name = "openai"
        default_model = "fixture"

        def __init__(self):
            self.steps = {}

        def available(self):
            return True

        async def complete(self, messages, *, model, max_tokens):
            agent = re.search(r"You are (a\d+)", messages[0].content)[1]
            prompt = messages[-1].content
            step = self.steps.get(agent, 0)
            self.steps[agent] = step + 1
            actions = [{"action": "pass"}]
            if step == 0:
                actions = ([{"action": "tool", "tool": source.name, "args": {"use_case": "planner"}}]
                           if agent == "a000" and f"Tool {source.name}:" in messages[0].content
                           else [{"action": "tool", "tool": "fs_read", "args": {"scope": "shared", "path": note}}]
                           if agent == "a001" else actions)
            elif step == 1 and (value := re.search(r"SEED-[a-z]+", prompt)):
                read_ref = re.search(r'"read_ref": "([^"]+)"', prompt)[1]
                if agent == "a000":
                    path = note
                    content = value[0]
                else:
                    path = DESIGN_FILE
                    design = SCHEMA_EXAMPLE.model_copy(update={
                        "journal": SCHEMA_EXAMPLE.journal.model_copy(update={"prompt": value[0]}),
                    })
                    content = design.model_dump_json()
                actions = [{"action": "tool", "tool": "fs_write", "uses": [read_ref], "args": {
                    "scope": "shared", "path": path, "content": content,
                }}]
            return CompletionResult(
                text=json.dumps({"actions": actions}), provider=self.name, model=model,
                input_tokens=20, output_tokens=10, latency_ms=1,
            )

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = Policy()
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        run = await manager.start({
            "experiment": "mobile_planner", "provider": "openai", "model": "fixture",
            "n_agents": 2, "rounds": 1, "concurrency": 1, "scheduling": "rounds", "purpose": "work",
            "tool_permissions": {
                "a000": [source.name, "fs_write"] if catalog_value else ["fs_write"],
                "a001": ["fs_read", "fs_write"],
            },
        })
        await manager._tasks[run.id]
        replay = manager.replay(run.id)
        if catalog_value is None:
            assert replay["run"]["stop_reason"] == "required_artifact_missing"
            assert calls == []
            return
        assert replay["run"]["status"] == "completed"
        assert calls == [("design_context", {"use_case": "planner"})]
        artifact = manager.workspace_root / run.id / "shared" / DESIGN_FILE
        assert json.loads(artifact.read_text())["journal"]["prompt"] == catalog_value
        rows = [row["payload"] for row in replay["trace"] if row["kind"] == "tool_call"]
        reference = next(row for row in rows if row["tool"] == source.name)
        read = next(row for row in rows if row["tool"] == "fs_read")
        note_write, artifact_write = [row for row in rows if row["tool"] == "fs_write"]
        assert note_write["uses"] == [reference["action_id"]]
        assert artifact_write["uses"] == [read["action_id"]]
    finally:
        manager.close()


def test_long_capabilities_keep_every_identity_and_omit_disabled_tools(tmp_path):
    agent = state("a000")
    skill = Skill("last-skill", "7", "Inspect the output.", "PRIVATE SKILL BODY")
    swarm = SwarmHarness(SwarmSpace(tmp_path, [agent.id]), [agent], RunConfig(n_agents=1),
                         SimpleNamespace(skills=(skill,)))
    try:
        harness = swarm.harness(agent.id)
        msg = harness.with_environment([], omit_tools=("fs_write",))[0].content
        assert "Tool fs_write:" not in msg and "PRIVATE SKILL BODY" not in msg
        assert "Skill last-skill (7)" in msg
        assert all(f"Tool {name}:" in msg for name in harness.permissions - {"fs_write"})
        assert len(msg.split("Capabilities available to this agent:")[1]) <= 1800
    finally:
        swarm.close()
