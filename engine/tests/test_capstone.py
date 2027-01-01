import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.registry import TEAMWORK_EXPERIMENT_IDS, is_teamwork_experiment
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.harness.agents import build_agents
from swarm_lab.harness.disposition import observe_dispositions
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.tools import run_tool
from swarm_lab.harness.types import SwarmMessage, TraceEntry
from swarm_lab.harness.workspace import Workspace
from swarm_lab.main import app, registry


def _wait_for_terminal(client: TestClient, run_id: str, timeout: float = 60.0) -> dict:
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


def test_capstone_is_a_teamwork_plugin() -> None:
    assert "capstone_roundup" in TEAMWORK_EXPERIMENT_IDS
    assert is_teamwork_experiment("capstone_roundup")
    assert not is_teamwork_experiment("naming_game")
    config = resolve_run_config(StartRunRequest(experiment="capstone_roundup", provider="mock"))
    assert config.n_agents == 10
    assert config.prompt_condition == "implicit"
    assert config.roles is None
    agents = build_agents(config)
    assert len(agents) == 10
    assert all(agent.role == "teammate" for agent in agents)


def test_mock_capstone_produces_deck_traces_and_dispositions(client: TestClient) -> None:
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
    record = started.json()
    assert record["config"]["n_agents"] == 10
    assert record["config"]["prompt_condition"] == "implicit"
    finished = _wait_for_terminal(client, record["id"])
    assert finished["status"] == "completed"
    assert finished["metrics"]["task_success"] is True
    assert finished["budget"]["cost_usd"] == 0.0

    replay = client.get(f"/runs/{record['id']}/replay").json()
    teamwork = replay["teamwork"]
    assert teamwork["deck_produced"] is True
    assert teamwork["deck_markdown"]
    assert "2026" in teamwork["deck_markdown"]
    assert "2027" in teamwork["deck_markdown"]
    assert "marp:" in teamwork["deck_markdown"]
    kinds = {entry["kind"] for entry in replay["trace"]}
    assert {"communication", "tool_call", "file_write", "meeting", "private_work", "shared_context"} <= kinds
    started_event = next(event for event in replay["events"] if event["kind"] == "run_started")
    assert started_event["payload"]["parallel"] is True
    assert started_event["payload"]["private"]
    assert started_event["payload"]["shared"]
    assert any(entry["payload"].get("tool") == "web_search" for entry in replay["trace"] if entry["kind"] == "tool_call")
    writers = {row["path"]: row["last_writer"] for row in teamwork["writers"]}
    assert "slides.md" in writers
    assert all(agent["role"] == "teammate" for agent in replay["snapshots"][0]["agents"])
    started_event = next(event for event in replay["events"] if event["kind"] == "run_started")
    system_prompts = started_event["payload"]["system_prompts"]
    assert all("nothing else" not in text for text in system_prompts.values())
    assert all("private workspace" in text for text in system_prompts.values())
    assert all("shared context" in text for text in system_prompts.values())
    assert all("students, researchers, builders, and investors" in text for text in system_prompts.values())
    assert all("designed artifact" in text for text in system_prompts.values())
    assert all("narrative voice" not in text.lower() for text in system_prompts.values())
    assert all("Keep replies short" not in text for text in system_prompts.values())
    assert "students, researchers, builders, and investors" in (teamwork.get("common_goal") or "").lower()
    assert all("STANCE:" not in message["text"] for message in replay["messages"])

    subgoals = {item["subgoal"]: item for item in teamwork["subgoals"]}
    assert subgoals["research"]["started_by"]
    assert subgoals["slide_assembly"]["started_by"]
    assert teamwork["quality"]["produced"] is True
    assert teamwork["quality"]["coverage_2026"] == 1.0
    assert teamwork["quality"]["coverage_2027"] == 1.0

    dispositions = teamwork["dispositions"]
    assert len(dispositions["agents"]) == 10
    first = dispositions["agents"][0]
    assert first["initial"]["source"] == "system_prompt"
    assert first["initial"]["taste"]["label"]
    assert first["timeline"][0]["trigger"] == "initial"
    assert dispositions["summary"]
    assert "shifted" in dispositions and "stayed_fixed" in dispositions
    assert dispositions["shifted"]
    assert isinstance(dispositions["stayed_fixed"], list)
    labels = {row["initial"]["taste"]["label"] for row in dispositions["agents"]}
    assert labels
    assert all("narrative voice" not in (row["initial"].get("prompt_excerpt") or "").lower() for row in dispositions["agents"])
    assert any(row["timeline"] for row in dispositions["agents"])
    assert all(row["initial"]["prompt_excerpt"] for row in dispositions["agents"])

    analysis = _wait_for_analysis(client, record["id"])
    assert analysis["source"] == "mock"
    assert analysis["organization"]
    assert analysis["leadership"]
    assert analysis["presentation"]
    assert analysis["subgoals"]
    assert analysis["dispositions"]["agents"]
    assert analysis["figured_out"]
    assert teamwork["blog_produced"] is False
    assert teamwork["blog_markdown"] is None
    assert teamwork["blog_status"] == "missing"
    assert teamwork["trace_recap_path"] == "trace-recap.md"
    recap = teamwork["trace_recap_markdown"].lower()
    assert recap.startswith("# generated trace recap")
    assert "a000" in recap and "a009" in recap
    assert "plan" in recap
    assert "handoff" in recap
    assert "emerg" in recap
    assert any(event["kind"] == "follow_up_started" for event in replay["events"])
    assert teamwork["mentor_rounds"]
    assert len(teamwork["mentor_rounds"]) == 2
    first = teamwork["mentor_rounds"][0]
    assert first["critique"]
    assert "mentor" in first["critique"].lower() or "critique" in first["critique"].lower()
    assert first["responders"]
    assert first["changes"]["quality"]
    assert "student" in (teamwork["deck_markdown"] or "").lower()
    assert "investor" in (teamwork["deck_markdown"] or "").lower()
    assert any(entry["kind"] == "mentor_critique" for entry in replay["trace"])
    assert teamwork["analysis_levels"]["critique"]
    reasoning = [entry for entry in replay["trace"] if entry["kind"] == "reasoning"]
    assert reasoning
    assert all(entry["payload"].get("reasoning") for entry in reasoning)
    assert all("intent" in entry["payload"] and "outcome" in entry["payload"] for entry in reasoning)
    assert any(event["kind"] == "prompt" for event in replay["events"])
    assert any(event["kind"] == "reply" for event in replay["events"])
    assert any(entry["kind"] == "memory" for entry in replay["trace"])
    assert teamwork["memory"]["summaries"]
    assert "presentation was produced" in recap
    models = teamwork["agent_models"]
    assert list(models.values()).count("gpt-6-sol") == 2
    assert list(models.values()).count("gpt-6-luna") == 8
    assert all(agent["role"] == "teammate" for agent in replay["agents"])
    critiques = [entry for entry in replay["trace"] if entry["kind"] == "mentor_critique"]
    assert critiques
    assert all(int(entry["payload"]["round"]) > 8 for entry in critiques)
    assert teamwork["quality"]["substance"] > 0.4
    assert teamwork["quality"]["design"] > 0.4
    assert teamwork["quality"]["diagram"] == 1.0
    assert teamwork["quality"]["hierarchy"] > 0.6
    assert teamwork["quality"]["color"] > 0.6
    assert teamwork["quality"]["curated"] > 0.8
    assert "```diagram" in (teamwork["deck_markdown"] or "")
    assert "accent:" in (teamwork["deck_markdown"] or "")
    assert "<!-- kicker:" in (teamwork["deck_markdown"] or "")
    assert "Design" in teamwork["quality"]["notes"]
    assert len(replay["messages"]) > 0
    roster = {agent["id"] for agent in replay["agents"]}
    public = sum(set(m["recipients"]) == roster - {m["sender"]} for m in replay["messages"])
    assert f"stored {public} messages addressed to the entire swarm" in recap
    research = next(item for item in teamwork["subgoals"] if item["subgoal"] == "research")
    assert research["evidence"] == "web_search" or "research" in str(research["evidence"])
    tools = {entry["payload"].get("tool") for entry in replay["trace"] if entry["kind"] == "tool_call"}
    assert "memory_write" in tools
    assert "memory_read" in tools
    assert teamwork["tool_use"]["agents"]
    assert "memory_write" in teamwork["tool_use"]["used"]
    assert "memory_read" in teamwork["tool_use"]["used"]
    memory_files = teamwork.get("memory_files") or []
    assert len(memory_files) == 10
    assert all(row["path"] == "memory/journal.md" and "Round" in row["content"] for row in memory_files)
    journal_writes = [
        entry
        for entry in replay["trace"]
        if entry["kind"] == "file_write" and entry["payload"].get("path") == "memory/journal.md"
    ]
    assert journal_writes
    assert any(entry["payload"].get("revision") for entry in journal_writes)


def test_mentor_can_be_turned_off_and_mistral_mix_stays_mock(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "capstone_roundup",
            "provider": "mock",
            "seed": 11,
            "prompt_condition": "implicit",
            "mentor_enabled": False,
            "model_mix": "luna_sol_mistral",
            "lead_id": "a000",
            "secondary_incentives": {"a001": "speak_less"},
        },
    )
    assert started.status_code == 200
    finished = _wait_for_terminal(client, started.json()["id"])
    assert finished["status"] == "completed"
    replay = client.get(f"/runs/{started.json()['id']}/replay").json()
    teamwork = replay["teamwork"]
    assert teamwork["mentor_enabled"] is False
    assert not teamwork.get("mentor_rounds")
    models = list(teamwork["agent_models"].values())
    assert models.count("gpt-6-luna") == 7
    assert models.count("gpt-6-sol") == 2
    assert models.count("mistral-small-latest") == 1
    assert all(agent["role"] == "teammate" for agent in replay["agents"])
    assert not teamwork["blog_produced"] and teamwork["trace_recap_markdown"]
    assert len(replay["messages"]) > 0
    assert teamwork["quality"]["diagram"] == 0.0
    assert "```diagram" not in (teamwork["deck_markdown"] or "")


def test_prompt_condition_and_mentor_change_the_mock_result(client: TestClient) -> None:
    def run(condition: str, mentor: bool) -> dict:
        started = client.post(
            "/runs",
            json={
                "experiment": "capstone_roundup",
                "provider": "mock",
                "seed": 9,
                "prompt_condition": condition,
                "mentor_enabled": mentor,
            },
        )
        assert started.status_code == 200
        finished = _wait_for_terminal(client, started.json()["id"])
        assert finished["status"] == "completed"
        return client.get(f"/runs/{started.json()['id']}/replay").json()

    implicit = run("implicit", True)
    explicit = run("explicit", True)
    without_mentor = run("implicit", False)
    implicit_meetings = len(implicit["teamwork"].get("meetings") or [])
    explicit_meetings = len(explicit["teamwork"].get("meetings") or [])
    implicit_handoffs = sum(1 for entry in implicit["trace"] if entry["kind"] == "handoff")
    explicit_handoffs = sum(1 for entry in explicit["trace"] if entry["kind"] == "handoff")
    assert explicit_meetings > implicit_meetings
    assert explicit_handoffs > implicit_handoffs
    assert "divided" in (explicit["teamwork"]["deck_markdown"] or "").lower()
    assert "divided" not in (implicit["teamwork"]["deck_markdown"] or "").lower()
    assert implicit["teamwork"]["quality"]["diagram"] == 1.0
    assert without_mentor["teamwork"]["quality"]["diagram"] == 0.0
    assert implicit["teamwork"]["quality"]["score"] > without_mentor["teamwork"]["quality"]["score"]
    assert implicit["teamwork"]["deck_markdown"] != without_mentor["teamwork"]["deck_markdown"]


def test_explicit_condition_still_assigns_no_roles(client: TestClient) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": "capstone_roundup",
            "n_agents": 10,
            "provider": "mock",
            "seed": 3,
            "prompt_condition": "explicit",
        },
    )
    finished = _wait_for_terminal(client, started.json()["id"])
    assert finished["status"] == "completed"
    replay = client.get(f"/runs/{started.json()['id']}/replay").json()
    assert replay["run"]["config"]["prompt_condition"] == "explicit"
    assert all(agent["role"] == "teammate" for agent in replay["snapshots"][0]["agents"])
    prompt = next(
        event
        for event in replay["events"]
        if event["kind"] == "run_started"
    )
    system_prompts = prompt["payload"]["system_prompts"]
    assert any("Coordinate with the other agents" in text for text in system_prompts.values())
    assert all("role researcher" not in text.lower() for text in system_prompts.values())
    assert replay["teamwork"]["deck_produced"] is True
    assert replay["teamwork"]["quality"]["reviewed"] is True
    assert not replay["teamwork"]["blog_produced"]
    explicit_tools = {
        entry["payload"].get("tool") for entry in replay["trace"] if entry["kind"] == "tool_call"
    }
    assert "memory_write" in explicit_tools
    assert "memory_read" in explicit_tools


def test_disposition_measures_work_without_a_live_model() -> None:
    plugin = CapstonePlugin()
    config = resolve_run_config(StartRunRequest(experiment="capstone_roundup", provider="mock"))
    agents = plugin.build_agents(config)
    prompts = {agent.id: plugin.system_prompt(agent, config) for agent in agents}
    initial = [
        plugin.initial_disposition(agent, config, prompts[agent.id]) for agent in agents
    ]
    assert {row["taste"]["label"] for row in initial} == {"open"}
    traces = [
        TraceEntry(
            seq=1,
            run_id="demo",
            ts="t",
            kind="tool_call",
            payload={"round": 1, "agent_id": "a001", "tool": "web_search"},
        ),
        TraceEntry(
            seq=2,
            run_id="demo",
            ts="t",
            kind="file_write",
            payload={"round": 2, "agent_id": "a005", "path": "slides.md", "revision": False},
        ),
    ]
    messages = [
        SwarmMessage(
            id="m1",
            run_id="demo",
            round=1,
            sender="a008",
            recipients=["a000"],
            text="Still here if a gap opens.",
        )
    ]
    observed = observe_dispositions(
        agents=agents,
        config=config,
        prompts=prompts,
        traces=traces,
        messages=messages,
        initial=initial,
        spec=plugin.observation,
    )
    by_id = {row["agent_id"]: row for row in observed["agents"]}
    assert by_id["a001"]["timeline"][0]["trigger"] == "initial"
    assert by_id["a005"]["final"]["taste"]["label"] == "visual"
    assert by_id["a005"]["shifted"] is True
    assert "a005" in observed["shifted"]
    assert observed["summary"]


def test_workspace_bash_and_path_escape_are_blocked(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    blocked = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="bash",
        args={"command": "cat /etc/passwd"},
        live_search=False,
    )
    assert blocked["ok"] is False
    escape = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="fs_write",
        args={"path": "../outside.md", "content": "nope"},
        live_search=False,
    )
    assert escape["ok"] is False
    host = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="bash",
        args={"command": "python3 -c 'print(1)'"},
        live_search=False,
    )
    assert host["ok"] is False
    listed = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="bash",
        args={"command": "ls"},
        live_search=False,
    )
    assert listed["ok"] is True


def test_designed_deck_scores_above_a_bullet_dump() -> None:
    from swarm_lab.experiments.capstone.mock import SLIDES_REVISED
    from swarm_lab.experiments.capstone.plugin import CAPSTONE_OBSERVATION
    from swarm_lab.harness.mentor import mock_critique
    from swarm_lab.harness.observe import score_artifact

    dump = """---
marp: true
---

# AI in 2026 and 2027

- models
- agents
- policy
- science
- cost
- students
- researchers
- builders
- investors
- 2027 outlook
"""
    designed = score_artifact(CAPSTONE_OBSERVATION, SLIDES_REVISED, [], [], [])
    dumped = score_artifact(CAPSTONE_OBSERVATION, dump, [], [], [])
    assert designed["diagram"] == 1.0
    assert designed["hierarchy"] > dumped["hierarchy"]
    assert designed["color"] > dumped["color"]
    assert designed["curated"] > dumped["curated"]
    assert designed["design"] > dumped["design"]
    critique = mock_critique(critique_round=1, deck=dump, blog="handoff emerged")
    assert "visual explanation" in critique
    assert "designed artifact" in critique
    assert "selected points" in critique
    prompt = CapstonePlugin().system_prompt(
        build_agents(resolve_run_config(StartRunRequest(experiment="capstone_roundup", provider="mock")))[0],
        resolve_run_config(StartRunRequest(experiment="capstone_roundup", provider="mock")),
    )
    assert "kicker" not in prompt.lower()
    assert "at most three" not in prompt.lower()


@pytest.mark.parametrize(
    "experiment,artifact",
    [
        ("open_collective", "outcome.md"),
        ("social_meetup", "circle.md"),
        ("market_exchange", "ledger.md"),
        ("mechanism_vote", "mechanism.md"),
    ],
)
def test_swarm_runner_hosts_other_collective_studies(
    client: TestClient, experiment: str, artifact: str
) -> None:
    started = client.post(
        "/runs",
        json={
            "experiment": experiment,
            "provider": "mock",
            "seed": 5,
            "prompt_condition": "implicit",
        },
    )
    assert started.status_code == 200
    record = started.json()
    finished = _wait_for_terminal(client, record["id"])
    assert finished["status"] == "completed"
    replay = client.get(f"/runs/{record['id']}/replay").json()
    teamwork = replay["teamwork"]
    assert teamwork["deck_produced"] is True
    assert teamwork["deck_markdown"]
    writers = {row["path"] for row in teamwork["writers"]}
    assert artifact in writers or any(path.endswith(artifact) for path in writers)
    kinds = {entry["kind"] for entry in replay["trace"]}
    assert {"communication", "meeting", "private_work", "shared_context"} <= kinds
    assert all(agent["role"] == "teammate" for agent in replay["snapshots"][0]["agents"])
    started_event = next(event for event in replay["events"] if event["kind"] == "run_started")
    assert started_event["payload"]["parallel"] is True
    assert started_event["payload"]["private"]
