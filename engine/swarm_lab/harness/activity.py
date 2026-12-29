"""Run-page observability: who did what, talk over time, and work duration."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from swarm_lab.harness.types import AgentState, SwarmMessage, TraceEntry


def observe_activity(
    agents: list[AgentState],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    return {
        "work_graph": work_graph(agents, traces, messages),
        "communication_over_time": communication_over_time(agents, messages, traces),
        "agent_work_time": agent_work_time(agents, traces, messages),
    }


def work_graph(
    agents: list[AgentState],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    nodes: dict[str, dict[str, str]] = {
        agent.id: {"id": agent.id, "kind": "agent", "label": agent.id} for agent in agents
    }
    edge_counts: dict[tuple[str, str, str], int] = defaultdict(int)

    def node(node_id: str, kind: str, label: str) -> None:
        nodes.setdefault(node_id, {"id": node_id, "kind": kind, "label": label})

    def edge(source: str, target: str, kind: str) -> None:
        if source and target:
            edge_counts[(source, target, kind)] += 1

    for entry in traces:
        payload = entry.payload
        agent_id = str(payload.get("agent_id") or payload.get("sender") or payload.get("caller") or "")
        if entry.kind == "tool_call" and agent_id:
            tool = str(payload.get("tool") or "tool")
            node_id = f"tool:{tool}"
            node(node_id, "tool", tool)
            edge(agent_id, node_id, "used")
        elif entry.kind == "file_write" and agent_id:
            path = str(payload.get("path") or "file")
            if path.endswith("memory/journal.md"):
                continue
            node_id = f"file:{path}"
            node(node_id, "file", path)
            edge(agent_id, node_id, "wrote")
        elif entry.kind == "meeting":
            caller = str(payload.get("caller") or "")
            for attendee in payload.get("attendees") or []:
                edge(caller, str(attendee), "met")
        elif entry.kind == "handoff":
            edge(str(payload.get("from_agent") or payload.get("sender") or ""), str(payload.get("to_agent") or payload.get("to") or ""), "handed_off")

    for message in messages:
        for recipient in message.recipients[:8]:
            edge(message.sender, recipient, "said")

    return {
        "nodes": list(nodes.values()),
        "edges": [
            {"from": source, "to": target, "kind": kind, "count": count}
            for (source, target, kind), count in sorted(edge_counts.items())
        ],
    }


def communication_over_time(
    agents: list[AgentState],
    messages: list[SwarmMessage],
    traces: list[TraceEntry],
) -> dict[str, Any]:
    rounds: dict[int, dict[str, Any]] = {}

    def bucket(round_index: int) -> dict[str, Any]:
        if round_index not in rounds:
            rounds[round_index] = {
                "round": round_index,
                "messages": 0,
                "meetings": 0,
                "handoffs": 0,
                "speakers": set(),
                "edges": defaultdict(int),
            }
        return rounds[round_index]

    for message in messages:
        row = bucket(message.round)
        row["messages"] += 1
        row["speakers"].add(message.sender)
        for recipient in message.recipients[:8]:
            row["edges"][(message.sender, recipient)] += 1

    for entry in traces:
        round_index = entry.payload.get("round")
        if not isinstance(round_index, int):
            continue
        if entry.kind == "meeting":
            bucket(round_index)["meetings"] += 1
        elif entry.kind == "handoff":
            bucket(round_index)["handoffs"] += 1

    series = []
    for round_index in sorted(rounds):
        row = rounds[round_index]
        series.append(
            {
                "round": round_index,
                "messages": row["messages"],
                "meetings": row["meetings"],
                "handoffs": row["handoffs"],
                "speakers": sorted(row["speakers"]),
                "edges": [
                    {"from": source, "to": target, "count": count}
                    for (source, target), count in sorted(row["edges"].items())
                ],
            }
        )
    return {
        "agents": [agent.id for agent in agents],
        "rounds": series,
    }


def agent_work_time(
    agents: list[AgentState],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    timed: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    fallback: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    source = "turn"

    for entry in traces:
        agent_id = str(entry.payload.get("agent_id") or "")
        round_index = entry.payload.get("round")
        duration = entry.payload.get("duration_ms")
        if entry.kind == "work_time" and agent_id and isinstance(round_index, int) and isinstance(duration, (int, float)):
            timed[agent_id][round_index] += float(duration)
        elif entry.kind == "tool_call" and agent_id and isinstance(round_index, int):
            latency = entry.payload.get("latency_ms")
            if isinstance(latency, (int, float)):
                fallback[agent_id][round_index] += float(latency)

    if not any(timed.values()):
        source = "latency"
        for message in messages:
            fallback[message.sender][message.round] += float(message.latency_ms or 0)
        timed = fallback

    rows = []
    for agent in agents:
        by_round = [
            {"round": round_index, "duration_ms": round(duration, 2)}
            for round_index, duration in sorted(timed[agent.id].items())
        ]
        total = round(sum(item["duration_ms"] for item in by_round), 2)
        rows.append(
            {
                "agent_id": agent.id,
                "duration_ms": total,
                "rounds": by_round,
            }
        )
    return {"source": source, "agents": rows}
