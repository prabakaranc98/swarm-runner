import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.lunchbox.mock import DESIGN
from swarm_lab.experiments.lunchbox.packout import assess_packout
from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin
from swarm_lab.experiments.lunchbox.references import REFERENCES
from swarm_lab.experiments.registry import is_teamwork_experiment
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.harness.manager import RunManager, reset_run_manager
from swarm_lab.harness.view import lunchbox_html, view_page
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.main import app, registry
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult


def _wait(client: TestClient, run_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in {"completed", "stopped", "failed", "budget_exhausted"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def test_lunchbox_is_a_teamwork_plugin() -> None:
    assert is_teamwork_experiment("lunchbox_design")
    config = resolve_run_config(StartRunRequest(experiment="lunchbox_design", provider="mock"))
    assert config.n_agents == 8
    plugin = LunchboxPlugin()
    agents = plugin.build_agents(config)
    assert all(agent.role == "teammate" for agent in agents)
    goals = {agent.private_goal for agent in agents}
    assert goals == {"shared team goal"}
    prompt = plugin.system_prompt(agents[0], config)
    assert "school kids" in prompt
    assert "Your own goal:" not in prompt
    assert "view_render" in prompt
    assert "python" in prompt
    assert "role designer" not in prompt.lower()


def test_mock_lunchbox_produces_a_wireframe_view(tmp_path) -> None:
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        started = client.post(
            "/runs",
            json={
                "experiment": "lunchbox_design",
                "provider": "mock",
                "seed": 4,
                "prompt_condition": "implicit",
            },
        )
        assert started.status_code == 200
        record = started.json()
        finished = _wait(client, record["id"])
        assert finished["status"] == "completed"
        replay = client.get(f"/runs/{record['id']}/replay").json()
        teamwork = replay["teamwork"]
        assert teamwork["deck_produced"] is True
        view = teamwork.get("view_html") or teamwork.get("deck_markdown") or ""
        assert "webgl" in view.lower() or "<canvas" in view.lower()
        assert "cm" in view.lower()
        assert teamwork["quality"]["diagram"] == 1.0
        assert all(agent["role"] == "teammate" for agent in replay["agents"])
        tools = {
            entry["payload"].get("tool")
            for entry in replay["trace"]
            if entry["kind"] == "tool_call"
        }
        assert "view_render" in tools
        assert "python" in tools
        assert "check_packout" in tools
        packout = teamwork["packout_fit"]
        assert packout["passed"]
        assert packout["items"][1]["rotated"]
        prompts = next(
            event["payload"]["system_prompts"]
            for event in replay["events"]
            if event["kind"] == "run_started"
        )
        assert all("Nobody assigned you a job" in text or "no assigned" in text.lower() or "Nobody has been assigned" in text for text in prompts.values())
        goals = {agent["private_goal"] for agent in replay["agents"]}
        assert goals == {"shared team goal"}


def test_lunchbox_requires_both_design_note_and_graphical_view(tmp_path) -> None:
    space = SwarmSpace(tmp_path, ["a000"])
    validate = LunchboxPlugin().required_artifact_report
    space.shared.write("design.md", "# Concept\nAn opening with one latch.", agent_id="a000", round_index=1)
    assert validate(space)["reason"] == "missing"
    space.shared.write("lunchbox.html", "<html>Prototype</html>", agent_id="a000", round_index=1)
    assert validate(space)["reason"] == "structure"
    space.shared.write("lunchbox.html", lunchbox_html(), agent_id="a000", round_index=2)
    assert validate(space)["ok"]


def test_lunchbox_preview_preserves_authored_view_and_flags_incomplete_design(tmp_path) -> None:
    space = SwarmSpace(tmp_path, ["a000"])
    plugin = LunchboxPlugin()
    authored = "<html><p>18 cm × 12 cm × 7 cm · 3 compartments</p><svg><text>Custom hinged lid</text></svg></html>"
    assert view_page("lunchbox.html", authored) == authored
    space.shared.write("lunchbox.html", authored, agent_id="a000", round_index=1)
    space.shared.write("design.md", "# Concept\nIt has a lid.", agent_id="a000", round_index=1)
    assert plugin.required_artifact_report(space)["ok"]
    observation = {}
    plugin.annotate_observation(space, observation)
    assert all(not check["met"] for check in observation["artifact_checks"])
    assert "Tray plan" in lunchbox_html()


def test_lunchbox_checks_match_dimensions_and_ignore_hidden_captions(tmp_path) -> None:
    space = SwarmSpace(tmp_path, ["a000"])
    plugin = LunchboxPlugin()
    note = "# Concept\n180 × 120 × 70 mm.\n\n## Validation\nOpening, cleaning and carrying."
    view = '<html><p>18 cm × 12 cm × 8 cm</p><!-- Tray plan --><svg /></html>'
    space.shared.write("design.md", note, agent_id="a000", round_index=1)
    space.shared.write("lunchbox.html", view, agent_id="a000", round_index=1)
    checks = {check["label"]: check["met"] for check in plugin.review_draft(space.shared)}
    assert not checks["Dimensioned form"]
    assert not checks["Tray plan"]
    assert not checks["Prototype checks"]
    space.shared.write("lunchbox.html", lunchbox_html(), agent_id="a000", round_index=2)
    checks = {check["label"]: check["met"] for check in plugin.review_draft(space.shared)}
    assert checks["Dimensioned form"]
    assert checks["Tray plan"]


def test_lunchbox_packout_measures_fit_and_clearance():
    packout = assess_packout(DESIGN)
    assert packout["passed"]
    assert packout["items"][0]["remaining_mm"] == (8, 12, 20)
    assert packout["items"][1]["remaining_mm"] == (4, 4, 17)
    assert packout["items"][1]["rotated"]

    too_large = assess_packout(DESIGN.replace("[100, 100, 35]", "[110, 110, 35]"))
    assert not too_large["passed"]
    assert too_large["items"][0]["remaining_mm"] == (-2, 2, 20)
    exact_fit = assess_packout(DESIGN.replace("[100, 100, 35]", "[108, 112, 55]"))
    assert not exact_fit["passed"]
    assert exact_fit["items"][0]["remaining_mm"] == (0, 0, 0)
    mismatched = assess_packout(DESIGN.replace("18 cm ×", "19 cm ×", 1))
    assert not mismatched["passed"]
    assert "differs" in mismatched["issues"][0]


@pytest.mark.parametrize(("search", "replacement", "issue"), [
    ("[111, 0]", "[107, 0]", "overlap"),
    ("[111, 0]", "[119, 0]", "outside the usable tray"),
    ('"bay": "fruit"', '"bay": "sandwich"', "at most one item"),
    ('"bay": "fruit"', '"bay": "unknown"', "unknown bay"),
])
def test_lunchbox_packout_rejects_invalid_layout(search, replacement, issue):
    report = assess_packout(DESIGN.replace(search, replacement))
    assert report["state"] == "invalid"
    assert any(issue in message for message in report["issues"])


class _DesignProvider:
    name = "openai"
    default_model = "fixture"

    def __init__(self):
        self.calls = 0
        self.source = REFERENCES[0]

    def available(self):
        return True

    async def complete(self, messages, *, model, max_tokens):
        self.calls += 1
        prompt = messages[-1].content
        assert "Return only JSON actions" in messages[0].content
        assert "Tool source_reference:" in messages[0].content
        if self.calls == 1:
            actions = [
                {"action": "tool", "tool": "source_reference", "args": {"id": self.source.id}},
            ]
        elif self.calls == 2:
            assert self.source.url in prompt
            ref = re.search(r'"read_ref": "([^"]+)"', prompt)[1]
            actions = [
                {"action": "tool", "tool": "fs_write", "uses": [ref, "fabricated"], "args": {
                    "path": "design.md", "scope": "shared",
                    "content": f"# Adjustable latch concept\n\n18 × 12 × 7 cm.\n\nCompare with a slide tab. Test with a range of hand sizes, informed by [Wen et al.]({self.source.url}).\n",
                }},
                {"action": "tool", "tool": "fs_write", "args": {
                    "path": "lunchbox.html", "scope": "shared",
                    "content": '<svg xmlns="http://www.w3.org/2000/svg"><title>Tray plan</title><rect width="48" height="32"/></svg>',
                }},
            ]
        elif self.calls == 3:
            assert "Shared draft gaps: Dimensioned form" in prompt
            assert "Prototype checks" in prompt
            actions = [{"action": "tool", "tool": "fs_read", "args": {"path": "lunchbox.html", "scope": "shared"}}]
        elif self.calls == 4:
            actions = [{"action": "tool", "tool": "fs_write", "args": {
                "path": "lunchbox.html", "scope": "shared", "content": lunchbox_html(),
            }}]
        else:
            gaps = prompt.split("Shared draft gaps: ", 1)[1].split(". Use review_artifact", 1)[0]
            assert set(gaps.split(", ")) == {
                "Opening and cleaning details", "Prototype checks", "Packout fit", "Three WebGL concepts",
            }
            actions = [{"action": "pass"}]
        return CompletionResult(
            text=json.dumps({"actions": actions}), provider=self.name, model=model,
            input_tokens=25, output_tokens=25, latency_ms=1,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
async def test_lunchbox_design_note_correlates_source_and_final_version(tmp_path, scheduling):
    providers = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    providers._providers["openai"] = _DesignProvider()
    manager = RunManager(tmp_path / "runs.sqlite", providers)
    try:
        started = await manager.start({
            "experiment": "lunchbox_design", "provider": "openai", "model": "fixture",
            "n_agents": 1, "rounds": 1, "scheduling": scheduling, "mentor_enabled": False,
        })
        await manager._tasks[started.id]
        replay = manager.replay(started.id)
        assert replay["run"]["status"] == "completed"
        stored = replay["teamwork"]
        assert next(check for check in stored["artifact_checks"] if check["label"] == "Dimensioned form")["met"]
        assert stored["artifact_checks"][-1]["detail"].startswith("1 of 1")
        assert "cited 1" in stored["artifact_checks"][-1]["detail"]
        assert not any(row["kind"] == "reasoning" for row in replay["trace"])
        write = next(
            row["payload"] for row in replay["trace"]
            if row["kind"] == "file_write" and row["payload"].get("path") == "design.md"
        )
        assert stored["design_note_identity"]["write_id"] == write["write_id"]
        assert len(write["uses"]) == 1 and "fabricated" not in write["uses"]

        path = manager.workspace_root / started.id / "shared" / "design.md"
        path.write_text(stored["design_note"] + "\nEdited afterward.\n", encoding="utf-8")
        changed = manager.replay(started.id, view="summary")["teamwork"]
        assert changed["identity_changed"] is True
        assert changed["artifact_checks"][-1]["met"] is True
        assert changed["current"]["artifact_checks"][-1]["met"] is False
    finally:
        manager.close()
