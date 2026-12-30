from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.telemetry import runtime_telemetry
from swarm_lab.harness.types import RunRecord, SwarmEvent, TraceEntry
from swarm_lab.main import app
from swarm_lab.providers.registry import ProviderRegistry


def test_telemetry_preserves_outcomes_and_measures_overlap():
    events = [
        ("a", "queued", None, 0), ("b", "queued", None, 0),
        ("a", "started", None, 0), ("b", "started", None, 0),
        ("a", "finished", "pass", 5), ("b", "finished", "denied", 15),
    ]
    traces = [TraceEntry(seq=index, run_id="r", ts="t", kind="agent_turn", payload={
        "agent_id": identity, "assignment_id": f"main.1.{identity}", "stage": stage,
        "outcome": outcome, "queue_ms": 2, "duration_ms": duration,
    }) for index, (identity, stage, outcome, duration) in enumerate(events)]
    summary = runtime_telemetry(traces)
    assert summary["outcomes"] == {"pass": 1, "denied": 1}
    assert summary["agents_started"] == 2
    assert summary["peak_active_turns"] == 2 and summary["active_turns"] == 0
    assert summary["median_turn_ms"] == 10
    assert summary["median_queue_ms"] == 2


def test_legacy_missing_telemetry_is_not_a_zero_measurement():
    assert runtime_telemetry([])["recorded"] is False
    assert "outcomes" not in runtime_telemetry([])


def test_dashboard_projects_skipped_phases_and_pages_the_selected_round(tmp_path):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    store = reset_run_manager(tmp_path / "runs.sqlite", registry).store
    config = resolve_run_config({
        "experiment": "capstone_roundup", "provider": "mock", "scheduling": "independent",
        "n_agents": 2, "rounds": 2, "blog_rounds": 1, "mentor_enabled": True, "mentor_critique_rounds": 1,
    })
    store.create_run(RunRecord(id="r", status="failed", config=config, created_at="t"))
    store.create_run(RunRecord(id="legacy", status="completed", config=config, created_at="t"))
    events = [
        ("round_started", {"round": 1}),
        ("round_ended", {"round": 2}),
        ("downstream_skipped", {"skipped": ["blog", "mentor", "mentor_revision"], "reason": "required_artifact_missing"}),
    ]
    for seq, (kind, payload) in enumerate(events, 1):
        store.append_event(SwarmEvent(seq=seq, kind=kind, payload=payload, run_id="r", ts="t"))
    entries = [
        ("communication", {"round": 1}), ("tool_call", {"round": 2}), ("communication", {"round": 2}),
        ("tool_call", {"round": 1}), ("tool_call", {"round": 2}), ("tool_call", {}),
    ]
    for seq, (kind, payload) in enumerate(entries, 1):
        store.append_trace(TraceEntry(seq=seq, kind=kind, payload=payload, run_id="r", ts="t"))
    with TestClient(app) as client:
        assert client.get("/runs/legacy/replay?view=dashboard").json()["phases"] == []
        result = client.get("/runs/r/replay?view=dashboard").json()
        assert result["events"] == []
        assert [(item["id"], item["state"], item["completed"]) for item in result["phases"]] == [
            ("main", "complete", 2), ("blog", "skipped", 0), ("mentor.1", "skipped", 0),
        ]
        assert result["phases"][1]["skip_reason"] == "required_artifact_missing"
        trace = client.get("/runs/r/trace?round=2&kind=tool_call&limit=1&offset=1").json()
        assert trace["counts"] == {"tool_call": 2, "communication": 1}
        assert [entry["seq"] for entry in trace["trace"]] == [5]
        assert [entry["seq"] for entry in client.get("/runs/r/trace?round=0").json()["trace"]] == [6]
        assert client.get("/runs/r/trace?round=-1").status_code == 422


def test_trace_filters_late_agent_activity_and_pages_only_visible_records(tmp_path):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    store = reset_run_manager(tmp_path / "runs.sqlite", registry).store
    config = resolve_run_config({"experiment": "lunchbox_design", "provider": "mock"})
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))

    def append(seq, kind, **payload):
        store.append_trace(TraceEntry(seq=seq, kind=kind, payload=payload, run_id="r", ts="t"))

    append(1, "tool_call", agent_id="a005", round=1, tool="fs_read")
    for seq in range(2, 802):
        append(seq, "tool_call", agent_id="a004", round=6, tool="fs_list")
    append(802, "tool_call", agent_id="a005", round=6, tool="check_packout")
    append(803, "reasoning", agent_id="a005", round=6)
    append(804, "memory", agent_id="a005", round=6, summary="Packing sizes reviewed")
    append(805, "handoff", from_agent="a005", to_agent="a004", round=6)
    append(806, "communication", sender="a004", recipients=["a005"], round=6)
    append(807, "meeting", caller="a005", attendees=["a004"], round=6)
    append(808, "tool_call", agent_id="a005", round=7, tool="publish")

    with TestClient(app) as client:
        query = "/runs/r/trace?actor=a005&round=6&include_reasoning=false"
        first = client.get(query + "&limit=2").json()
        assert first["counts"] == {"tool_call": 1, "memory": 1, "handoff": 1, "meeting": 1}
        assert [row["seq"] for row in first["trace"]] == [802, 804]
        page = client.get(query + "&limit=2&offset=2").json()
        assert [row["seq"] for row in page["trace"]] == [805, 807]
        cumulative = client.get("/runs/r/trace?actor=a005&through_round=6&kind=tool_call").json()
        assert [row["seq"] for row in cumulative["trace"]] == [1, 802]
        assert cumulative["counts"]["tool_call"] == 2
        assert client.get(query + "&through_round=6").status_code == 422
