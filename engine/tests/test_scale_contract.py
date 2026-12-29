from fastapi.testclient import TestClient

from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.teamwork import parse_action, parse_turn
from swarm_lab.harness.trace import HEAR_SAMPLE, TraceLog
from swarm_lab.harness.tools import run_tool
from swarm_lab.harness.workspace import Workspace
from swarm_lab.main import app, registry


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
    assert set(swarm.harnesses) == {"a000", "a001", "a002"}
    assert swarm.execution["interaction"] == ["shared context", "messages", "meetings", "handoffs"]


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
