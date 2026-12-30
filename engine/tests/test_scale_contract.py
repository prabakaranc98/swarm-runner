import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.agent_store import AgentStore
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.topologies import neighbor_map, neighbors_for_agent
from swarm_lab.harness.teamwork import parse_action, parse_turn
from swarm_lab.harness.trace import HEAR_SAMPLE, TraceLog
from swarm_lab.harness.tools import run_tool
from swarm_lab.harness.workspace import Workspace
from swarm_lab.main import app, registry
from swarm_lab.harness.types import AgentState, RunConfig, RunRecord, SwarmMessage


def test_ordinary_braces_stay_in_speech() -> None:
    action = parse_action("See {this} brace and keep talking.")
    assert action["action"] == "say"
    assert "{this}" in action["text"]


def test_live_turn_can_carry_several_actions() -> None:
    turn = parse_turn(
        'I will read memory, then search. {"reasoning":"Need the journal first.","actions":[{"action":"tool","tool":"memory_read","args":{}},{"action":"tool","tool":"web_search","args":{"query":"AI 2026"}}]}'
    )
    assert turn["reasoning"] == "Need the journal first."
    assert [item["tool"] for item in turn["actions"]] == ["memory_read", "web_search"]


def test_tool_kit_is_pluggable_and_permissions_apply(tmp_path) -> None:
    from swarm_lab.harness.kit import ToolSpec, default_kit, permissions_for
    from swarm_lab.harness.types import RunConfig
    from swarm_lab.harness.workspace import SwarmSpace

    kit = default_kit()
    kit.register(
        ToolSpec(
            name="note_count",
            handler=lambda **kwargs: {"notes": len(kwargs["workspace"].list_files("notes"))},
        )
    )
    space = SwarmSpace(tmp_path / "run", ["a000"])
    allowed = kit.run(
        "note_count",
        space=space,
        workspace=space.agent("a000"),
        agent_id="a000",
        round_index=1,
        args={},
        live_search=False,
        search_fn=None,
    )
    assert allowed["ok"] is True
    config = RunConfig(tool_permissions={"a000": ["fs_read"]})
    denied = kit.run(
        "bash",
        space=space,
        workspace=space.agent("a000"),
        agent_id="a000",
        round_index=1,
        args={"command": "ls"},
        live_search=False,
        search_fn=None,
        permissions=permissions_for(config, "a000", kit),
    )
    assert denied["ok"] is False
    assert "not permitted" in denied["error"]


def test_primitives_feed_the_agent_harness_and_swarm(tmp_path) -> None:
    from swarm_lab.harness.agent_harness import AgentHarness
    from swarm_lab.harness.primitives import MCP_ADAPTER, default_kit
    from swarm_lab.harness.swarm_harness import SwarmHarness
    from swarm_lab.harness.types import AgentState, RunConfig
    from swarm_lab.harness.workspace import SwarmSpace
    from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin

    assert MCP_ADAPTER is None
    kit = default_kit()
    assert "fs_write" in kit.names()
    space = SwarmSpace(tmp_path / "agent", ["a000"])
    harness = AgentHarness("a000", space, kit=kit)
    assert harness.environment.kit is kit
    config = RunConfig(experiment="lunchbox_design", n_agents=3)
    agents = [
        AgentState(id="a000", role="teammate", private_goal="fit", incentive="shared", stance="", payoff=0, messages_sent=0, memory=[]),
        AgentState(id="a001", role="teammate", private_goal="lid", incentive="shared", stance="", payoff=0, messages_sent=0, memory=[]),
        AgentState(id="a002", role="teammate", private_goal="wash", incentive="shared", stance="", payoff=0, messages_sent=0, memory=[]),
    ]
    swarm = SwarmHarness(SwarmSpace(tmp_path / "swarm", [agent.id for agent in agents]), agents, config, LunchboxPlugin())
    try:
        assert set(swarm.environments()) == {"a000", "a001", "a002"}
        assert not swarm.harnesses
        assert swarm.execution["interaction"] == ["shared context", "messages", "meetings", "handoffs"]
        assert not (tmp_path / "swarm" / "agents").exists()
        swarm.space.shared.write("brief.md", "Shared brief.", agent_id="a000", round_index=1)
        swarm.space.handoff_file("a000", "a002", "brief.md", round_index=1)
        assert not swarm.harnesses
        receiver = swarm.harness("a002")
        assert receiver.private.read("brief.md") == "Shared brief."
        assert not receiver.describe()["database_initialized"]
    finally:
        harness.close()
        swarm.close()


@pytest.mark.parametrize(("population", "scheduling", "speak_policy", "started_count", "planned"), [
    (100, "rounds", "round_robin", 2, 2),
    (100, "independent", "round_robin", 2, 2),
    (100, "independent", "random_subset", 34, 66),
    (100, "independent", "all", 100, 200),
    (1000, "independent", "round_robin", 2, 2),
])
def test_teamwork_only_opens_private_stores_for_executing_agents(
    tmp_path, monkeypatch, population, scheduling, speak_policy, started_count, planned,
) -> None:
    open_stores = set()
    peak = 0
    connect = AgentStore._connection_locked
    disconnect = AgentStore._disconnect_locked

    def tracked_connect(store):
        nonlocal peak
        connection = connect(store)
        open_stores.add(store.path)
        peak = max(peak, len(open_stores))
        return connection

    def tracked_disconnect(store):
        disconnect(store)
        open_stores.discard(store.path)

    monkeypatch.setattr(AgentStore, "_connection_locked", tracked_connect)
    monkeypatch.setattr(AgentStore, "_disconnect_locked", tracked_disconnect)
    manager = reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        response = client.post("/runs", json={
            "experiment": "mobile_planner", "provider": "mock", "n_agents": population,
            "scheduling": scheduling, "speak_policy": speak_policy,
            "rounds": 2, "concurrency": 4, "mentor_enabled": False,
        })
        assert response.status_code == 200, response.text
        run_id = response.json()["id"]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            record = client.get(f"/runs/{run_id}").json()
            if record["status"] not in {"queued", "running"}:
                break
            time.sleep(0.025)
        assert record["status"] == "completed", record.get("error")
        replay = client.get(f"/runs/{run_id}/replay").json()
        initial = next(event["payload"] for event in replay["events"] if event["kind"] == "run_started")
        assert len(initial["environments"]) == population
        assert not any(entry["database_initialized"] for entry in initial["environments"].values())
        runtime = client.get(f"/runs/{run_id}/runtime").json()["runtime"]
        assert runtime["agents_started"] == started_count
        agents_root = manager.workspace_root / run_id / "agents"
        assert len(list(agents_root.iterdir())) == started_count
        assert len(list(agents_root.glob("*/agent.sqlite"))) == started_count
        assert len(list(agents_root.glob("*/memory/journal.md"))) == started_count
        assert 0 < peak <= 4
        assert runtime["stages"]["finished"] == planned
        if scheduling == "independent":
            execution = replay["teamwork"]["execution"]
            assert execution["main_turns_planned"] == planned
            assert execution["main_slots_omitted"] == 2 * population - planned
            assert runtime["stages"].get("skipped", 0) == 0
            activations = ActivationStore(agents_root.parent / "activations.sqlite", read_only=True)
            try:
                history = activations.history(run_id, limit=1000)
                assert sum(row["state"] == "reserved" for row in history) == planned
                assert activations.status(run_id) == {"finished": population}
            finally:
                activations.close()
        assert not open_stores
        if population == 1000:
            summary = client.get(f"/runs/{run_id}/replay?view=summary")
            dashboard = client.get(f"/runs/{run_id}/replay?view=dashboard")
            data = dashboard.json()
            assert data["view"] == "dashboard" and "capstone" not in data
            assert len(data["agents"]) == 1000 and data["agents"][-1]["id"] == "a999"
            assert data["snapshots"] == []
            assert data["snapshot_summaries"] == [
                {"round": row["round"], "unique_stances": len({agent["stance"] for agent in row["agents"]})}
                for row in replay["snapshots"]
            ]
            assert data["teamwork"]["execution"]["main_slots_omitted"] == 1998
            assert data["teamwork"]["view_html"] == replay["teamwork"]["view_html"]
            assert "system_prompts" in summary.json()["teamwork"]
            assert len(dashboard.content) * 2 < len(summary.content)


def test_dashboard_reads_legacy_and_current_snapshots_at_the_selected_round(tmp_path):
    db = tmp_path / "runs.sqlite"
    first = AgentState(id="a000", role="voter", private_goal="choose", incentive="shared", stance="amber", memory=["Earlier note"])
    second = first.model_copy(update={"id": "a001", "stance": "blue"})
    original = [first.model_dump(), second.model_dump()]
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE agent_snapshots (run_id TEXT, round INTEGER, agents_json TEXT, PRIMARY KEY (run_id, round))")
        connection.execute("INSERT INTO agent_snapshots VALUES (?, ?, ?)", ("study", 0, json.dumps(original)))

    manager = reset_run_manager(db, registry)
    manager.store.create_run(RunRecord(id="study", status="completed", config=RunConfig(experiment="majority"), created_at="t"))
    manager.store.save_snapshot("study", 3, [first, second])
    updated = [first.model_copy(update={"memory": ["Later note"]}), second.model_copy(update={"stance": "amber", "memory": []})]
    manager.store.save_snapshot("study", 3, updated)
    with TestClient(app) as client:
        dashboard = client.get("/runs/study/replay?view=dashboard").json()
        assert dashboard["snapshots"] == []
        assert dashboard["snapshot_summaries"] == [
            {"round": 0, "unique_stances": 2}, {"round": 3, "unique_stances": 1},
        ]
        assert dashboard["agents"] == [agent.model_dump() for agent in updated]
        earlier = client.get("/runs/study/snapshot?round=2").json()["snapshot"]
        assert earlier == {"round": 0, "agents": original}
        latest = client.get("/runs/study/snapshot?round=100").json()["snapshot"]
        assert latest == {"round": 3, "agents": dashboard["agents"]}
        assert client.get("/runs/study/snapshot?round=-1").status_code == 422
        assert client.get("/runs/absent/snapshot?round=0").status_code == 404
        summary = client.get("/runs/study/replay?view=summary").json()
        assert summary["snapshots"] == [earlier, latest]


def test_message_replay_pages_and_routes_cover_the_full_history(tmp_path):
    db = tmp_path / "runs.sqlite"
    manager = reset_run_manager(db, registry)
    manager.store.create_run(RunRecord(id="study", status="running", config=RunConfig(experiment="majority"), created_at="t"))

    def post(id_, round_index, sender, recipients):
        manager.store.append_message(SwarmMessage(
            id=id_, run_id="study", round=round_index, sender=sender, recipients=recipients, text=f"message {id_}",
        ))

    post("first", 1, "a002", ["a001", "a003"])
    post("alone", 2, "a001", [])
    post("second", 1, "a002", ["a001", "a003"])
    post("third", 1, "a000", ["a003"])
    with sqlite3.connect(db) as connection:
        connection.execute("UPDATE messages SET recipient_count=NULL WHERE id='first'")

    with TestClient(app) as client:
        dashboard = client.get("/runs/study/replay?view=dashboard").json()
        assert dashboard["messages"] == []
        assert dashboard["message_summaries"] == [
            {"round": 1, "messages": 3, "deliveries": 5}, {"round": 2, "messages": 1, "deliveries": 0},
        ]
        routes = client.get("/runs/study/message-routes?round=1&limit=2").json()
        assert routes["route_count"] == 3
        assert routes["routes"] == [
            {"from": "a002", "to": "a001", "count": 2}, {"from": "a002", "to": "a003", "count": 2},
        ]
        assert client.get("/runs/study/message-routes?round=2").json()["routes"] == []
        assert client.get("/runs/study/message-routes?sender=a000").json()["routes"] == [
            {"from": "a000", "to": "a003", "count": 1},
        ]
        first_page = client.get("/runs/study/messages?round=1&limit=2").json()["messages"]
        assert [row["id"] for row in first_page] == ["first", "second"]
        post("later", 1, "a000", ["a002"])
        assert client.get("/runs/study/messages?round=1&limit=2").json()["messages"] == first_page
        second_page = client.get("/runs/study/messages?round=1&limit=2&offset=2").json()["messages"]
        assert [row["id"] for row in second_page] == ["third", "later"]
        samples = client.get("/runs/study/messages?sender=a002&recipient=a003&newest_first=true&limit=2").json()["messages"]
        assert [row["id"] for row in samples] == ["second", "first"]
        assert client.get("/runs/study/messages?recipient=a00").json()["messages"] == []
        assert client.get("/runs/study/messages?limit=101").status_code == 422
        assert client.get("/runs/absent/message-routes").status_code == 404
        assert len(client.get("/runs/study/replay?view=full").json()["messages"]) == 5


@pytest.mark.parametrize("topology", ["ring", "fully_connected", "broadcast_board", "random_pairs", "small_world"])
def test_point_to_point_routing_preserves_the_topology(topology):
    config = RunConfig(n_agents=11, topology=topology, seed=73)
    for tick in (1, 3):
        routes = neighbor_map(config, tick)
        assert {agent: neighbors_for_agent(config, tick, agent) for agent in routes} == routes
    if topology == "broadcast_board":
        config = RunConfig(n_agents=1000, topology=topology)
        peers = neighbors_for_agent(config, 1, "a500")
        assert len(peers) == 999 and peers[-1] == "a999" and "a500" not in peers


def test_social_population_keeps_its_existing_limit():
    from swarm_lab.experiments.resolve import resolve_run_config

    with pytest.raises(ValueError, match="Social experiments support up to 100 agents"):
        resolve_run_config({"experiment": "majority", "n_agents": 101})


def test_memory_tools_use_the_journal(tmp_path) -> None:
    workspace = Workspace(tmp_path / "a000")
    written = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="memory_write",
        args={"key": "plan", "value": "search 2026 first"},
        live_search=False,
    )
    assert written["ok"] is True
    read = run_tool(
        workspace,
        agent_id="a000",
        round_index=1,
        tool="memory_read",
        args={},
        live_search=False,
    )
    assert "search 2026 first" in str(read["result"]["memory"])
    assert (tmp_path / "a000" / "memory" / "journal.md").is_file()
    assert not (tmp_path / "a000" / ".memory" / "a000.json").exists()


def test_broadcast_hear_traces_are_sampled(tmp_path) -> None:
    from swarm_lab.harness.store import RunStore

    store = RunStore(tmp_path / "runs.sqlite")
    trace = TraceLog(store, "scale")
    recipients = [f"a{index:03d}" for index in range(1, 40)]
    trace.hear_delivery(
        round_index=1,
        sender="a000",
        recipients=recipients,
        text="hello",
        stance=None,
    )
    rows = store.list_traces("scale")
    assert len(rows) == 1
    assert rows[0].payload["sampled"] is True
    assert rows[0].payload["recipient_count"] == 39
    assert len(rows[0].payload["recipients"]) == HEAR_SAMPLE
    store.close()


def test_summary_replay_omits_the_full_trace(tmp_path) -> None:
    reset_run_manager(tmp_path / "runs.sqlite", registry)
    with TestClient(app) as client:
        started = client.post(
            "/runs",
            json={
                "experiment": "capstone_roundup",
                "provider": "mock",
                "seed": 3,
                "n_agents": 3,
                "mentor_enabled": False,
            },
        )
        run_id = started.json()["id"]
        for _ in range(200):
            body = client.get(f"/runs/{run_id}").json()
            if body["status"] in {"completed", "failed", "budget_exhausted", "stopped"}:
                break
        summary = client.get(f"/runs/{run_id}/replay?view=summary").json()
        full = client.get(f"/runs/{run_id}/replay").json()
        assert summary["view"] == "summary"
        assert summary["trace"] == []
        assert summary["trace_counts"]["reasoning"] > 0
        assert summary["trace_counts"]["memory"] > 0
        assert full["trace"]
        page = client.get(f"/runs/{run_id}/trace?kind=reasoning&limit=5").json()
        assert page["trace"]
        assert all(entry["kind"] == "reasoning" for entry in page["trace"])
        assert full["teamwork"]["deck_html"]
        assert "<html" in full["teamwork"]["deck_html"].lower()
        storage = full["teamwork"]["storage"]
        assert storage["agents"]
        assert all(row["database"] == "agent.sqlite" and row["memory"] == "memory/journal.md" for row in storage["agents"])
        assert "slides.md" in storage["shared_artifacts"] or "deck.html" in storage["shared_artifacts"]
        started = next(event for event in full["events"] if event["kind"] == "run_started")
        assert started["payload"]["storage"]["references"] == ["per-agent store", "shared log", "artifact storage"]
        assert started["payload"]["execution"]["interaction"] == ["shared context", "messages", "meetings", "handoffs"]
        assert started["payload"]["environments"]["a000"]["parts"] == [
            "workspace",
            "private database",
            "markdown memory",
            "tool permissions",
        ]
        assert "fs_write" in started["payload"]["tool_kit"]
        assert full["teamwork"]["work_graph"]["nodes"]
        assert full["teamwork"]["work_graph"]["edges"]
        assert full["teamwork"]["communication_over_time"]["rounds"]
        assert full["teamwork"]["agent_work_time"]["agents"]
        assert all(row["duration_ms"] >= 0 for row in full["teamwork"]["agent_work_time"]["agents"])
        assert full["trace_counts"]["work_time"] > 0
        analysis = client.get(f"/runs/{run_id}/analysis").json()["analysis"]
        assert analysis["trace_counts"]["reasoning"] > 0
        assert analysis["trace_counts"]["memory"] > 0
        assert any("reasoning" in item.lower() for item in analysis["findings"])
        assert any("Tools used" in item for item in analysis["findings"])
