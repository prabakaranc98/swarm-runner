import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from swarm_lab.experiments.planner.app import PlannerDesign, Workflow, render_app
from swarm_lab.experiments.planner.plugin import DESIGN_FILE, SCHEMA_EXAMPLE, PlannerPlugin
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.mcp_tools import bind_read_only_tool
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.main import app, registry


@pytest.mark.parametrize("population,scheduling", [(1, "rounds"), (2, "independent"), (3, "rounds")])
def test_planner_completes_and_replays_a_runnable_app(tmp_path, population, scheduling):
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        response = client.post("/runs", json={
            "experiment": "mobile_planner", "provider": "mock", "n_agents": population,
            "scheduling": scheduling, "rounds": 2,
        })
        assert response.status_code == 200, response.json()
        identity = response.json()["id"]
        for _ in range(250):
            run = client.get(f"/runs/{identity}").json()
            if run["status"] not in {"queued", "running"}:
                break
            time.sleep(0.02)
        assert run["status"] == "completed", run.get("error")
        evidence = client.get(f"/runs/{identity}/replay").json()
        observation = evidence["teamwork"]
        assert observation["artifact_validation"]["ok"]
        assert all(fragment in observation["view_html"] for fragment in (
            'data-section="planning"', 'data-section="journal"', 'data-section="vision"', 'localStorage.setItem',
        ))
        assert observation["runtime"]["stages"]["finished"] == population * 2
        assert any(row["payload"].get("tool") == "validate_planner" for row in evidence["trace"])


def test_invalid_planner_has_no_preview_and_fails_artifact_gate(tmp_path):
    space = SwarmSpace(tmp_path, ["a000"])
    space.shared.write(DESIGN_FILE, '{"title": "A draft"}', agent_id="a000", round_index=1)
    plugin = PlannerPlugin()
    view = {}
    plugin.annotate_observation(space, view)
    assert not plugin.required_artifact_report(space)["ok"]
    assert not view["deck_produced"] and not view.get("view_html")


def test_agent_supplied_labels_are_rendered_as_text(tmp_path):
    space = SwarmSpace(tmp_path, ["a000"])
    dangerous_title = "<script>alert(1)</script>"
    spec = SCHEMA_EXAMPLE.model_copy(update={"title": dangerous_title})
    space.shared.write(DESIGN_FILE, spec.model_dump_json(), agent_id="a000", round_index=1)
    view = {}
    PlannerPlugin().annotate_observation(space, view)
    assert dangerous_title not in view["view_html"]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in view["view_html"]


def test_planner_preserves_the_original_json_format_and_storage_key():
    original = SCHEMA_EXAMPLE.model_dump(exclude={"workflow"})
    design = PlannerDesign.model_validate(original)
    rendered = render_app(design)
    assert 'data-start="planning" data-task-order="entry"' in rendered
    assert '"swarm-planner-v1:" + document.title' in rendered
    assert '<section id="vision-panel" class="panel vision" aria-labelledby="vision-heading" hidden>' in rendered
    assert 'id="vision-image" type="file"' in rendered
    assert 'id="backup-file" type="file"' in rendered
    assert 'id="backup-download"' in rendered


def test_planner_workflow_options_change_the_rendered_controls():
    workflow = Workflow(
        start_section="vision", task_order="deadline",
        journal_cues=['What did you learn about "rest"?'],
        vision_groups=['Care & community', '<img onerror="alert(1)">'],
    )
    rendered = render_app(SCHEMA_EXAMPLE.model_copy(update={"workflow": workflow}))
    assert 'data-start="vision" data-task-order="deadline"' in rendered
    assert '<section id="vision-panel" class="panel vision" aria-labelledby="vision-heading">' in rendered
    assert 'data-cue="What did you learn about &quot;rest&quot;?"' in rendered
    assert "<option>Care &amp; community</option>" in rendered
    assert '<img onerror="alert(1)">' not in rendered
    with pytest.raises(ValidationError, match="distinct names"):
        Workflow(vision_groups=["Care", "care"])


def test_mcp_timeout_leaves_a_reviewable_effect_receipt(tmp_path, monkeypatch):
    class Client:
        async def call_tool(self, name, arguments):
            await asyncio.Event().wait()

    tool = bind_read_only_tool(Client(), server="fixtures", tool="patterns", description="Find patterns", timeout=.01)
    tools = PlannerPlugin.extra_tools
    script = PlannerPlugin.mock_plan

    def plan(self, agent_index, config, round_index, context=None):
        steps = script(self, agent_index, config, round_index, context)
        if round_index == 1:
            return [{"action": "tool", "tool": tool.name, "args": {}}, *steps]
        return steps

    monkeypatch.setattr(PlannerPlugin, "extra_tools", lambda self: (*tools(self), tool))
    monkeypatch.setattr(PlannerPlugin, "mock_plan", plan)
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        started = client.post("/runs", json={
            "experiment": "mobile_planner", "provider": "mock", "n_agents": 1, "rounds": 1,
            "tool_permissions": {"a000": [tool.name, "fs_write", "validate_planner", "publish"]},
        })
        started.raise_for_status()
        run_id = started.json()["id"]
        for _ in range(150):
            record = client.get(f"/runs/{run_id}").json()
            if record["status"] not in {"queued", "running"}:
                break
            time.sleep(.02)
        assert record["status"] == "completed", record.get("error")
        [unresolved] = client.get(f"/runs/{run_id}/effects?unresolved=true").json()["effects"]
        assert (unresolved["operation"], unresolved["effect"], unresolved["state"]) == (tool.name, "network_read", "unknown")
        assert unresolved["receipt"]["ok"] is False


def test_run_capability_grants_reach_the_registered_tools_and_trace(tmp_path, monkeypatch):
    calls = []

    class Client:
        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            return {"structuredContent": {"prompt_from_catalog": "Compare today with yesterday."}}

    tool = bind_read_only_tool(Client(), server="fixtures", tool="patterns", description="Find patterns")
    tools = PlannerPlugin.extra_tools
    script = PlannerPlugin.mock_plan

    def plan(self, agent_index, config, round_index, context=None):
        shared_content = self.spec.mock_artifact
        read = {"action": "tool", "tool": tool.name, "args": {"case": "planner"}}
        skill = {"action": "tool", "tool": "skill_read", "args": {"name": "mobile-planner-design"}}
        if agent_index == 0:
            return [read, skill, *script(self, agent_index, config, round_index, context)]
        duplicate = {"action": "tool", "tool": "fs_write", "args": {
            "path": DESIGN_FILE, "scope": "shared", "content": shared_content,
        }}
        return [read, skill, duplicate]

    monkeypatch.setattr(PlannerPlugin, "extra_tools", lambda self: (*tools(self), tool))
    monkeypatch.setattr(PlannerPlugin, "mock_plan", plan)
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        catalog = client.get("/experiments/mobile_planner").json()
        listed = next(spec for spec in catalog["tools"] if spec["name"] == tool.name)
        assert listed["default_enabled"] is False
        started = client.post("/runs", json={
            "experiment": "mobile_planner", "provider": "mock", "n_agents": 2,
            "rounds": 1, "concurrency": 1, "scheduling": "rounds",
            "tool_permissions": {"a000": [tool.name, "skill_read", "fs_write", "validate_planner", "publish"], "a001": []},
            "agent_skills": {"a001": []},
        })
        started.raise_for_status()
        run_id = started.json()["id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            record = client.get(f"/runs/{run_id}").json()
            if record["status"] not in {"queued", "running"}:
                break
            time.sleep(.02)
        assert record["status"] == "completed", record.get("error")
        assert calls == [("patterns", {"case": "planner"})]
        replay = client.get(f"/runs/{run_id}/replay").json()
        rows = [entry["payload"] for entry in replay["trace"] if entry["kind"] == "tool_call"]
        assert [row["tool"] for row in rows if row.get("permission_denied")] == [tool.name, "skill_read", "fs_write"]
        for name in (tool.name, "skill_read"):
            passed = next(row for row in rows if row["tool"] == name and row["agent_id"] == "a000")
            assert passed["result"]["read_ref"] == passed["action_id"]
        assert replay["teamwork"]["environments"]["a001"]["permissions"] == []
        assert replay["teamwork"]["environments"]["a001"]["skills"] == []
        facts = {fact["label"]: fact["counts"] for fact in replay["analysis"]["evidence"]}
        for label in ("Skills", "MCP tools"):
            assert facts[label] == {"permission denied": 1, "returned with read reference": 1}
