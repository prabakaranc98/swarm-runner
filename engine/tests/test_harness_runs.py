import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.harness.engine import SwarmEngine
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunConfig, RunRecord
from swarm_lab.main import app, registry
from swarm_lab.providers.registry import ProviderRegistry


def _wait_for_terminal(client: TestClient, run_id: str, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/runs/{run_id}")
        assert response.status_code == 200
        body = response.json()
        if body["status"] in {"completed", "stopped", "failed", "budget_exhausted"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


@pytest.fixture
def client(tmp_path):
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as test_client:
        yield test_client


def test_status_reports_harness_ready(client: TestClient) -> None:
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json()["harness_ready"] is True
    info = client.get("/harness")
    assert info.status_code == 200
    assert "small_world" in info.json()["topologies"]


def test_mock_run_start_and_replay(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "n_agents": 6,
            "topology": "ring",
            "incentive": "shared",
            "provider": "mock",
            "seed": 21,
            "rounds": 4,
        },
    )
    assert started.status_code == 200
    run_id = started.json()["id"]
    finished = _wait_for_terminal(client, run_id)
    assert finished["status"] == "completed"
    assert finished["metrics"]["message_volume"] > 0
    assert finished["metrics"]["tokens"] > 0
    assert finished["budget"]["cost_usd"] == 0.0

    replay = client.get(f"/runs/{run_id}/replay")
    assert replay.status_code == 200
    body = replay.json()
    kinds = {event["kind"] for event in body["events"]}
    assert {"run_started", "prompt", "reply", "message", "run_finished"} <= kinds
    assert body["messages"]
    first = body["messages"][0]
    assert first["sender"]
    assert first["recipients"]
    assert "tokens" in first
    assert body["snapshots"]
    assert body["agents"]


def test_seeded_mock_runs_are_reproducible(client: TestClient) -> None:
    payload = {
        "n_agents": 5,
        "topology": "fully_connected",
        "incentive": "shared",
        "provider": "mock",
        "seed": 99,
        "rounds": 3,
    }
    first_id = client.post("/runs", json=payload).json()["id"]
    second_id = client.post("/runs", json=payload).json()["id"]
    _wait_for_terminal(client, first_id)
    _wait_for_terminal(client, second_id)
    first = client.get(f"/runs/{first_id}/replay").json()
    second = client.get(f"/runs/{second_id}/replay").json()
    assert [agent["stance"] for agent in first["agents"]] == [
        agent["stance"] for agent in second["agents"]
    ]
    assert [message["text"] for message in first["messages"]] == [
        message["text"] for message in second["messages"]
    ]


def test_stop_run(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "n_agents": 40,
            "topology": "fully_connected",
            "incentive": "individual",
            "provider": "mock",
            "seed": 3,
            "rounds": 80,
            "concurrency": 4,
        },
    )
    run_id = started.json()["id"]
    stopped = client.post(f"/runs/{run_id}/stop")
    assert stopped.status_code == 200
    finished = _wait_for_terminal(client, run_id)
    assert finished["status"] == "stopped"
    assert finished["stop_reason"] == "stopped_by_user"
    assert finished["metrics"]["rounds_completed"] < 80
    replay = client.get(f"/runs/{run_id}/replay")
    assert replay.status_code == 200
    assert any(event["kind"] == "run_stopped" for event in replay.json()["events"])


def test_budget_exhaustion(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "n_agents": 4,
            "topology": "ring",
            "incentive": "shared",
            "provider": "mock",
            "seed": 5,
            "rounds": 8,
            "budget_tokens": 40,
        },
    )
    finished = _wait_for_terminal(client, started.json()["id"])
    assert finished["status"] == "budget_exhausted"
    assert finished["budget"]["exhausted"] is True


def test_message_length_and_history_limits(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "n_agents": 4,
            "topology": "broadcast_board",
            "incentive": "competing",
            "provider": "mock",
            "seed": 8,
            "rounds": 3,
            "max_message_chars": 18,
            "history_limit": 2,
        },
    )
    run_id = started.json()["id"]
    _wait_for_terminal(client, run_id)
    replay = client.get(f"/runs/{run_id}/replay").json()
    assert all(len(message["text"]) <= 18 for message in replay["messages"])
    later_prompts = [
        event
        for event in replay["events"]
        if event["kind"] == "prompt" and event["payload"]["round"] == 3
    ]
    assert later_prompts
    prompt_text = later_prompts[0]["payload"]["messages"][1]["content"]
    heard_lines = [line for line in prompt_text.splitlines() if line.startswith("- a")]
    assert len(heard_lines) <= 2


def test_live_provider_without_key_is_rejected(client: TestClient) -> None:
    status = client.get("/status").json()
    openai = next(provider for provider in status["providers"] if provider["name"] == "openai")
    response = client.post(
        "/runs",
        json={"n_agents": 3, "provider": "openai", "rounds": 1},
    )
    if not openai["available"]:
        assert response.status_code == 400
        assert "OPENAI_API_KEY" in response.json()["detail"]


def test_missing_run_is_404(client: TestClient) -> None:
    assert client.get("/runs/does-not-exist").status_code == 404
    assert client.get("/runs/does-not-exist/replay").status_code == 404
    assert client.post("/runs/does-not-exist/stop").status_code == 404


@pytest.mark.asyncio
async def test_engine_direct_mock_run(tmp_path) -> None:
    store = RunStore(tmp_path / "direct.sqlite")
    engine = SwarmEngine(store, ProviderRegistry())
    config = RunConfig(n_agents=8, topology="small_world", incentive="shared", rounds=3, seed=12)
    store.create_run(
        RunRecord(
            id="direct",
            status="running",
            config=config,
            created_at="now",
        )
    )
    status, metrics = await engine.run("direct", config, should_stop=lambda: False)
    assert status == "completed"
    assert metrics.rounds_completed == 3
    assert store.list_messages("direct")
    store.close()
