import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.experiments.catalog import EXPERIMENT_IDS, STARTER_EXPERIMENT_IDS
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.harness.agents import build_agents
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.types import SCALE_PRESETS
from swarm_lab.main import app, registry


def _wait_for_terminal(client: TestClient, run_id: str, timeout: float = 20.0) -> dict:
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


def test_status_and_catalog_list_experiments(client: TestClient) -> None:
    status = client.get("/status")
    assert status.status_code == 200
    assert status.json()["experiments_ready"] is True

    catalog = client.get("/experiments")
    assert catalog.status_code == 200
    body = catalog.json()
    assert body["ready"] is True
    assert body["scale_presets"] == list(SCALE_PRESETS)
    ids = [item["id"] for item in body["experiments"]]
    assert ids == [*EXPERIMENT_IDS, "mobile_planner", "product_3d", "fuel_economy", "storyboard", "newsletter", "curriculum_2027", "dispatch_search", "startup_studio", "calendar_studio"]
    for item in body["experiments"]:
        assert [preset["n_agents"] for preset in item["presets"]] == list(SCALE_PRESETS)

    detail = client.get("/experiments/naming_game")
    assert detail.status_code == 200
    assert detail.json()["id"] == "naming_game"
    assert client.get("/experiments/not-a-study").status_code == 404


def test_large_n_presets_are_cheap_short_and_budgeted() -> None:
    for experiment in STARTER_EXPERIMENT_IDS:
        config = resolve_run_config(
            StartRunRequest(experiment=experiment, preset=100, provider="mock")
        )
        assert config.n_agents == 100
        assert config.max_message_chars <= 80
        assert config.max_tokens <= 40
        assert config.budget_usd <= 0.40
        assert config.budget_tokens <= 160_000
        assert config.history_limit <= 4
        live = resolve_run_config(
            StartRunRequest(experiment=experiment, preset=50, provider="openai")
        )
        assert live.model is None
        assert live.budget_usd <= 0.50
        assert live.max_message_chars <= 120


def test_preset_mismatch_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/runs",
        json={"experiment": "majority", "preset": 8, "n_agents": 20, "provider": "mock"},
    )
    assert response.status_code == 400
    assert "preset and n_agents" in response.json()["detail"]


@pytest.mark.parametrize("experiment", list(STARTER_EXPERIMENT_IDS))
@pytest.mark.parametrize("preset", [3, 8])
def test_mock_experiment_presets_run_and_replay(
    client: TestClient, experiment: str, preset: int
) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": experiment,
            "preset": preset,
            "provider": "mock",
            "seed": 11,
        },
    )
    assert started.status_code == 200
    record = started.json()
    assert record["config"]["experiment"] == experiment
    assert record["config"]["n_agents"] == preset
    assert record["config"]["provider"] == "mock"
    finished = _wait_for_terminal(client, record["id"])
    assert finished["status"] in {"completed", "budget_exhausted"}
    assert finished["metrics"]["message_volume"] > 0
    assert finished["budget"]["cost_usd"] == 0.0
    replay = client.get(f"/runs/{record['id']}/replay")
    assert replay.status_code == 200
    body = replay.json()
    assert body["run"]["config"]["experiment"] == experiment
    assert body["messages"]
    assert body["agents"]
    kinds = {event["kind"] for event in body["events"]}
    assert {"run_started", "prompt", "reply", "message"} <= kinds


def test_naming_game_can_form_a_convention(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "naming_game",
            "preset": 8,
            "provider": "mock",
            "seed": 4,
            "rounds": 10,
        },
    )
    finished = _wait_for_terminal(client, started.json()["id"])
    metrics = finished["metrics"]
    assert metrics["convention_winner"]
    replay = client.get(f"/runs/{started.json()['id']}/replay").json()
    start_names = {agent["stance"] for agent in replay["snapshots"][0]["agents"]}
    end_names = {agent["stance"] for agent in replay["agents"]}
    assert len(end_names) <= len(start_names)
    prompt = next(event for event in replay["events"] if event["kind"] == "prompt")
    system = prompt["payload"]["messages"][0]["content"]
    user = prompt["payload"]["messages"][1]["content"]
    assert "unmarked object" in user
    assert "exactly two lines" not in system
    assert "STANCE:" not in system
    assert "MESSAGE:" not in system
    assert "ordinary speech" in system
    assert all("STANCE:" not in message["text"] for message in replay["messages"])
    assert all("MESSAGE:" not in message["text"] for message in replay["messages"])


def test_majority_committed_minority_holds(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "majority",
            "preset": 8,
            "provider": "mock",
            "seed": 5,
            "committed_fraction": 0.25,
            "rounds": 6,
        },
    )
    finished = _wait_for_terminal(client, started.json()["id"])
    assert finished["status"] == "completed"
    replay = client.get(f"/runs/{started.json()['id']}/replay").json()
    committed = [agent for agent in replay["agents"] if agent["role"] == "committed"]
    assert len(committed) == 2
    assert all(agent["stance"] == "beta" for agent in committed)
    opinions = {agent["stance"] for agent in replay["agents"]}
    assert opinions <= {"alpha", "beta"}


def test_public_goods_individual_reward_free_rides_more(client: TestClient) -> None:
    shared = client.post(
        "/runs",
        json={
            "experiment": "public_goods",
            "preset": 8,
            "provider": "mock",
            "seed": 9,
            "incentive": "shared",
            "rounds": 4,
        },
    )
    individual = client.post(
        "/runs",
        json={
            "experiment": "public_goods",
            "preset": 8,
            "provider": "mock",
            "seed": 9,
            "incentive": "individual",
            "rounds": 4,
        },
    )
    shared_done = _wait_for_terminal(client, shared.json()["id"])
    individual_done = _wait_for_terminal(client, individual.json()["id"])
    assert shared_done["config"]["target"]
    assert individual_done["metrics"]["free_riding"] > shared_done["metrics"]["free_riding"]
    shared_replay = client.get(f"/runs/{shared.json()['id']}/replay").json()
    individual_replay = client.get(f"/runs/{individual.json()['id']}/replay").json()
    assert any("SHARE" in message["text"] for message in shared_replay["messages"])
    assert any("WITHHOLD" in message["text"] for message in individual_replay["messages"])


def test_competing_incentives_neighbor_and_global(client: TestClient) -> None:
    neighbor = client.post(
        "/runs",
        json={
            "experiment": "competing_incentives",
            "preset": 8,
            "provider": "mock",
            "seed": 2,
            "topology": "ring",
            "rounds": 4,
        },
    )
    global_run = client.post(
        "/runs",
        json={
            "experiment": "competing_incentives",
            "preset": 8,
            "provider": "mock",
            "seed": 2,
            "topology": "fully_connected",
            "rounds": 4,
        },
    )
    neighbor_done = _wait_for_terminal(client, neighbor.json()["id"])
    global_done = _wait_for_terminal(client, global_run.json()["id"])
    assert neighbor_done["config"]["incentive"] == "competing"
    assert global_done["config"]["topology"] == "fully_connected"
    neighbor_agents = client.get(f"/runs/{neighbor.json()['id']}/replay").json()["agents"]
    camps = {agent["private_goal"] for agent in neighbor_agents}
    assert camps == {"alpha", "beta"}
    assert neighbor_done["metrics"]["message_volume"] > 0
    neighbor_replay = client.get(f"/runs/{neighbor.json()['id']}/replay").json()
    global_replay = client.get(f"/runs/{global_run.json()['id']}/replay").json()
    assert all(len(message["recipients"]) == 2 for message in neighbor_replay["messages"])
    assert all(len(message["recipients"]) == 7 for message in global_replay["messages"])


def test_large_n_mock_naming_game_completes(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={"experiment": "naming_game", "preset": 100, "provider": "mock", "seed": 1},
    )
    assert started.status_code == 200
    config = started.json()["config"]
    assert config["n_agents"] == 100
    assert config["max_message_chars"] == 80
    assert config["budget_usd"] == 0.40
    finished = _wait_for_terminal(client, started.json()["id"], timeout=40.0)
    assert finished["status"] == "completed"
    assert finished["metrics"]["rounds_completed"] >= 1
    replay = client.get(f"/runs/{started.json()['id']}/replay").json()
    assert all(len(message["text"]) <= 80 for message in replay["messages"])
    assert len(replay["agents"]) == 100


def test_estimate_does_not_start_a_run(client: TestClient) -> None:
    before = client.get("/runs").json()["runs"]
    response = client.post(
        "/runs/estimate",
        json={
            "experiment": "naming_game",
            "preset": 8,
            "provider": "openai",
            "seed": 7,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["live"] is True
    assert body["estimate"]["estimated_calls"] == 48
    assert body["estimate"]["estimated_usd"] > 0
    assert body["estimate"]["model"] == "gpt-6-luna"
    if body["provider_ready"]:
        assert not body.get("reason")
    else:
        assert "OPENAI_API_KEY" in (body["reason"] or "")
    after = client.get("/runs").json()["runs"]
    assert len(after) == len(before)


def test_notes_are_saved_with_the_run(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={"experiment": "majority", "preset": 3, "provider": "mock", "seed": 1},
    )
    run_id = started.json()["id"]
    _wait_for_terminal(client, run_id)
    saved = client.post(
        f"/runs/{run_id}/notes",
        json={"notes": "  Majority locked in by round 3.  "},
    )
    assert saved.status_code == 200
    assert saved.json()["notes"] == "Majority locked in by round 3."
    fetched = client.get(f"/runs/{run_id}").json()
    assert fetched["notes"] == "Majority locked in by round 3."
    replay = client.get(f"/runs/{run_id}/replay").json()
    assert replay["run"]["notes"] == "Majority locked in by round 3."
    missing = client.post("/runs/not-a-run/notes", json={"notes": "nope"})
    assert missing.status_code == 404


def test_experiment_agents_match_study_setup() -> None:
    naming = build_agents(resolve_run_config(StartRunRequest(experiment="naming_game", preset=3)))
    assert all(agent.role == "namer" for agent in naming)
    majority = build_agents(
        resolve_run_config(
            StartRunRequest(experiment="majority", preset=8, committed_fraction=0.25)
        )
    )
    assert sum(1 for agent in majority if agent.role == "committed") == 2
    goods = build_agents(resolve_run_config(StartRunRequest(experiment="public_goods", preset=3, seed=3)))
    assert all(agent.memory[0].startswith("private clue is ") for agent in goods)
    competing = build_agents(
        resolve_run_config(StartRunRequest(experiment="competing_incentives", preset=8))
    )
    assert {agent.private_goal for agent in competing} == {"alpha", "beta"}


def test_explicit_decision_does_not_change_when_quoting_another_option():
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.agents import build_agents
    from swarm_lab.harness.policy import build_prompt, parse_agent_reply

    config = resolve_run_config(dict(experiment="public_goods", provider="anthropic", model="claude-sonnet-5-6",
                                     n_agents=5, context_policy=dict(explicit_decisions=True)))
    agent = build_agents(config)[0]
    prompt = build_prompt(agent=agent, config=config, round_index=1, neighbors=[], heard=[])
    assert '"stance"' in prompt[0].content and "most common guess" in prompt[1].content
    text = '{"stance":"ember","message":"My clue was flint."}'
    parsed = parse_agent_reply(text, config.vocabulary, "flint", config)
    assert (parsed.stance, parsed.message, parsed.source) == ("ember", "My clue was flint.", "explicit")
    for invalid in [text[:-1], text.replace("ember", "unknown"), '{"stance":"flint",' + text[1:],
                    text[:-1] + ',"private":"hidden"}', "I choose ember."]:
        invalid = parse_agent_reply(invalid, config.vocabulary, "cobalt", config)
        assert (invalid.source, invalid.stance, invalid.message) == ("invalid_decision", "cobalt", "")
