from __future__ import annotations

from typing import Any

from swarm_lab.harness.types import SwarmMessage, TraceEntry


def build_run_recap(
    *,
    observation: dict[str, Any],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    agents: list[Any],
) -> str:
    """Short factual recap the blog phase can read. No invented events."""
    lines = ["What the traces show so far:"]
    work = observation.get("work_split") or []
    if work:
        lines.append("Observed work:")
        for row in work:
            role = row.get("inferred_role") or "teammate"
            lines.append(
                f"- {row.get('agent_id')}: {role}, "
                f"{row.get('files_written') or 0} files, "
                f"{row.get('messages') or 0} messages"
            )
    writers = observation.get("writers") or []
    if writers:
        lines.append("Who wrote which file:")
        for row in writers[:24]:
            lines.append(f"- {row.get('path')}: last writer {row.get('last_writer')}")
    meetings = [entry.payload for entry in traces if entry.kind == "meeting"]
    if meetings:
        lines.append("Meetings:")
        for item in meetings[:8]:
            attendees = ", ".join(item.get("attendees") or [])
            lines.append(f"- {item.get('caller')} met {attendees}: {item.get('text')}")
    else:
        lines.append("Meetings: none recorded.")
    handoffs = [entry.payload for entry in traces if entry.kind == "handoff"]
    if handoffs:
        lines.append("Handoffs:")
        for item in handoffs[:12]:
            lines.append(
                f"- {item.get('from_agent')} -> {item.get('to_agent')}: {item.get('text')}"
            )
    else:
        lines.append("Handoffs: none recorded.")
    subgoals = observation.get("subgoals") or []
    appeared = [item for item in subgoals if not item.get("missing")]
    if appeared:
        lines.append("Subgoals that appeared:")
        for item in appeared:
            lines.append(
                f"- {item.get('subgoal')} first in round {item.get('first_round')} "
                f"via {item.get('started_by')}"
            )
    if observation.get("deck_produced"):
        lines.append("A presentation was produced.")
    else:
        lines.append("No presentation file was found.")
    if observation.get("leaders"):
        lines.append("Lead activity: " + ", ".join(observation["leaders"]))
    if observation.get("free_riders"):
        lines.append("Low activity: " + ", ".join(observation["free_riders"]))
    lines.append(f"Messages stored: {len(messages)}. Agents: {len(agents)}.")
    return "\n".join(lines)
