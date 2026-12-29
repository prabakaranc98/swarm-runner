import time

from fastapi.testclient import TestClient

from swarm_lab.harness.kit import default_kit
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.main import app, registry


def _wait(client: TestClient, run_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in {"completed", "stopped", "failed", "budget_exhausted"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def test_inspect_artifact_opens_the_rendered_deck(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write(
        "slides.md",
        "---\nmarp: true\n---\n\n# Shared draft\n\nA claim with a source.\n",
        agent_id="a000",
        round_index=1,
    )
    kit = default_kit()
    outcome = kit.run(
        "inspect_artifact",
        space=space,
        workspace=space.shared,
        agent_id="a000",
        round_index=1,
        args={"path": "slides.md"},
        live_search=False,
        search_fn=None,
    )
    assert outcome["ok"] is True
    assert outcome["result"]["rendered_path"] == "deck.html"
    assert "Shared draft" in outcome["result"]["rendered_excerpt"]


def test_mock_capstone_reads_shared_files_and_skips_duplicate_writes(tmp_path) -> None:
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        started = client.post(
            "/runs",
            json={
                "experiment": "capstone_roundup",
                "provider": "mock",
                "seed": 7,
                "prompt_condition": "implicit",
            },
        )
        assert started.status_code == 200
        finished = _wait(client, started.json()["id"])
        assert finished["status"] == "completed"
        replay = client.get(f"/runs/{started.json()['id']}/replay").json()
        coordination = replay["teamwork"]["coordination"]
        assert coordination["shared_reads"] > 0
        assert coordination["duplicate_writes"] == 0
        assert coordination["skipped_duplicate_writes"] > 0
        assert coordination["drafts"] > 0
        kinds = {entry["kind"] for entry in replay["trace"]}
        assert "draft" in kinds
        reads = [
            entry
            for entry in replay["trace"]
            if entry["kind"] == "tool_call"
            and entry["payload"].get("tool") == "fs_read"
            and entry["payload"].get("scope") == "shared"
        ]
        assert reads
        assert all(agent["role"] == "teammate" for agent in replay["agents"])


def test_mock_lunchbox_skips_duplicate_shared_writes(tmp_path) -> None:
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
        finished = _wait(client, started.json()["id"])
        assert finished["status"] == "completed"
        replay = client.get(f"/runs/{started.json()['id']}/replay").json()
        coordination = replay["teamwork"]["coordination"]
        assert coordination["duplicate_writes"] == 0
        assert coordination["shared_reads"] > 0
        assert replay["teamwork"]["deck_produced"] is True
