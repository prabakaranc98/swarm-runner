import time

from fastapi.testclient import TestClient

from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin
from swarm_lab.experiments.registry import is_teamwork_experiment
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.main import app, registry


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
    assert len(goals) >= 4
    prompt = plugin.system_prompt(agents[0], config)
    assert "school kids" in prompt
    assert "own goal" in prompt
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
        prompts = next(
            event["payload"]["system_prompts"]
            for event in replay["events"]
            if event["kind"] == "run_started"
        )
        assert all("Nobody assigned you a job" in text or "no assigned" in text.lower() or "Nobody has been assigned" in text for text in prompts.values())
        goals = {agent["private_goal"] for agent in replay["agents"]}
        assert len(goals) >= 4
