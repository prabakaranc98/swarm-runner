import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.harness.analysis import mock_analyze, parse_llm_analysis
from swarm_lab.harness.engine import SwarmEngine
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunConfig, RunRecord
from swarm_lab.main import app, registry
from swarm_lab.providers.registry import ProviderRegistry


def _wait_for_terminal(client: TestClient, run_id: str, timeout: float = 12.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/runs/{run_id}")
        assert response.status_code == 200
        body = response.json()
        if body["status"] in {"completed", "stopped", "failed", "budget_exhausted"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def _wait_for_analysis(client: TestClient, run_id: str, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/runs/{run_id}/analysis")
        assert response.status_code == 200
        body = response.json()
        if body.get("analysis"):
            return body["analysis"]
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not produce analysis")


@pytest.fixture
def client(tmp_path):
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as test_client:
        yield test_client


def test_mock_run_records_trace_and_analysis(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "naming_game",
            "preset": 8,
            "provider": "mock",
            "seed": 7,
            "rounds": 4,
            "speak_policy": "round_robin",
        },
    )
    assert started.status_code == 200
    run_id = started.json()["id"]
    finished = _wait_for_terminal(client, run_id)
    assert finished["status"] == "completed"

    trace = client.get(f"/runs/{run_id}/trace")
    assert trace.status_code == 200
    body = trace.json()
    kinds = {entry["kind"] for entry in body["trace"]}
    assert kinds == {"communication", "handoff", "interaction"}
    assert body["counts"]["communication"] > 0
    assert body["counts"]["interaction"] > 0
    first_comm = next(entry for entry in body["trace"] if entry["kind"] == "communication")
    assert first_comm["payload"]["sender"]
    assert first_comm["payload"]["recipients"]
    assert first_comm["payload"]["text"]

    analysis = _wait_for_analysis(client, run_id)
    assert analysis["source"] == "mock"
    assert analysis["provider"] == "mock"
    assert analysis["summary"]
    assert analysis["findings"]
    assert 0.0 <= analysis["score"] <= 1.0
    assert analysis["trace_counts"]["communication"] == body["counts"]["communication"]

    replay = client.get(f"/runs/{run_id}/replay").json()
    assert replay["trace"]
    assert replay["analysis"]["source"] == "mock"
    fetched = client.get(f"/runs/{run_id}").json()
    assert fetched["analysis"]["summary"] == analysis["summary"]


def test_round_robin_records_turn_handoffs(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "n_agents": 4,
            "topology": "ring",
            "incentive": "shared",
            "provider": "mock",
            "seed": 3,
            "rounds": 4,
            "speak_policy": "round_robin",
        },
    )
    run_id = started.json()["id"]
    _wait_for_terminal(client, run_id)
    handoffs = [
        entry
        for entry in client.get(f"/runs/{run_id}/trace").json()["trace"]
        if entry["kind"] == "handoff" and entry["payload"].get("reason") == "speak_turn"
    ]
    assert handoffs
    assert handoffs[0]["payload"]["from_agent"] != handoffs[0]["payload"]["to_agent"]


def test_public_goods_share_is_a_handoff(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "public_goods",
            "preset": 8,
            "provider": "mock",
            "seed": 9,
            "incentive": "shared",
            "rounds": 3,
        },
    )
    run_id = started.json()["id"]
    _wait_for_terminal(client, run_id)
    shares = [
        entry
        for entry in client.get(f"/runs/{run_id}/trace").json()["trace"]
        if entry["kind"] == "handoff" and entry["payload"].get("reason") == "shared_finding"
    ]
    assert shares


def test_mock_analysis_is_deterministic() -> None:
    digest = {
        "config": {
            "experiment": "majority",
            "n_agents": 8,
            "topology": "ring",
            "incentive": "shared",
        },
        "metrics": {
            "consensus_time": 3,
            "convention_winner": None,
            "polarization": 0.1,
            "free_riding": 0.0,
            "task_success": True,
            "unique_stances": 1,
            "rounds_completed": 4,
            "mean_payoff": 1.0,
        },
        "trace_counts": {
            "communication": 32,
            "handoff": 6,
            "interaction": 64,
            "influenced": 10,
        },
    }
    first = mock_analyze(digest)
    second = mock_analyze(digest)
    assert first.summary == second.summary
    assert first.findings == second.findings
    assert first.score == second.score
    assert first.source == "mock"


def test_llm_analysis_parser_reads_json() -> None:
    digest = {
        "config": {"experiment": "generic", "n_agents": 3, "topology": "ring", "incentive": "shared"},
        "metrics": {"task_success": False, "polarization": 0.5, "free_riding": 0.0, "rounds_completed": 2},
        "trace_counts": {"communication": 6, "handoff": 1, "interaction": 12, "influenced": 2},
    }
    parsed = parse_llm_analysis(
        """```json
        {"summary": "Agents slowly aligned.", "communication": "Ring talk.", "handoffs": "One stance handoff.", "interactions": "Two listeners moved.", "agent_performance": "Partial success.", "findings": ["Ring limited reach."], "score": 0.61}
        ```""",
        provider="openai",
        model="gpt-6-luna",
        digest=digest,
    )
    assert parsed.source == "llm"
    assert parsed.summary == "Agents slowly aligned."
    assert parsed.score == 0.61
    assert parsed.findings == ["Ring limited reach."]


def test_reanalyze_and_missing_run(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={"n_agents": 3, "provider": "mock", "seed": 1, "rounds": 2},
    )
    run_id = started.json()["id"]
    _wait_for_terminal(client, run_id)
    first = _wait_for_analysis(client, run_id)
    again = client.post(f"/runs/{run_id}/analyze")
    assert again.status_code == 200
    assert again.json()["analysis"]["source"] == "mock"
    assert again.json()["analysis"]["trace_counts"] == first["trace_counts"]
    assert client.get("/runs/missing/trace").status_code == 404
    assert client.get("/runs/missing/analysis").status_code == 404
    assert client.post("/runs/missing/analyze").status_code == 404


@pytest.mark.asyncio
async def test_direct_engine_writes_traces(tmp_path) -> None:
    store = RunStore(tmp_path / "direct.sqlite")
    engine = SwarmEngine(store, ProviderRegistry())
    config = RunConfig(n_agents=5, topology="ring", incentive="shared", rounds=2, seed=4)
    store.create_run(
        RunRecord(
            id="direct",
            status="running",
            config=config,
            created_at="now",
        )
    )
    status, _metrics = await engine.run("direct", config, should_stop=lambda: False)
    assert status == "completed"
    traces = store.list_traces("direct")
    assert any(entry.kind == "communication" for entry in traces)
    assert any(entry.kind == "interaction" for entry in traces)
    store.close()
