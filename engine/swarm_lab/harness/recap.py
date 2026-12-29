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
    disagreements = [entry.payload for entry in traces if entry.kind == "interaction" and entry.payload.get("kind") == "disagreement"]
    if disagreements:
        lines.append("Disagreements:")
        for item in disagreements[:8]:
            lines.append(f"- round {item.get('round')}: {item.get('text')}")
    return "\n".join(lines)


def blog_from_trace(
    *,
    observation: dict[str, Any],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    agents: list[Any],
    prompt_condition: str,
) -> str:
    """Write the team blog from traces. Counts come from the run, not from a script."""
    work = observation.get("work_split") or []
    writers = observation.get("writers") or []
    meetings = [entry.payload for entry in traces if entry.kind == "meeting"]
    handoffs = [entry.payload for entry in traces if entry.kind == "handoff"]
    disagreements = [
        entry.payload
        for entry in traces
        if entry.kind == "interaction" and entry.payload.get("kind") == "disagreement"
    ]
    subgoals = [item for item in observation.get("subgoals") or [] if not item.get("missing")]
    lines = [
        "# How this team made the AI 2026–2027 deck",
        "",
        "We started with one shared goal and no assigned roles. "
        "This blog is written from the run traces: what each agent did, how we planned, "
        "how work was distributed, how we managed handoffs, and what emerged.",
        "",
        "## What each agent did",
        "",
    ]
    by_id = {row.get("agent_id"): row for row in work}
    talks_by_id: dict[str, int] = {}
    for message in messages:
        talks_by_id[message.sender] = talks_by_id.get(message.sender, 0) + 1
    for agent in agents:
        row = by_id.get(agent.id) or {}
        files = int(row.get("files_written") or 0)
        talks = talks_by_id.get(agent.id, int(row.get("messages") or 0))
        role = row.get("inferred_role") or "teammate"
        lines.append(
            f"- {agent.id} was observed as {role}, wrote {files} files, and sent {talks} messages."
        )
    lines.extend(["", "## How we planned", ""])
    if prompt_condition == "explicit":
        lines.append(
            "The prompt asked us to coordinate and divide the work, without naming jobs."
        )
    else:
        lines.append(
            "The prompt only hinted that a finished team result was useful."
        )
    if meetings:
        for item in meetings[:6]:
            attendees = ", ".join(item.get("attendees") or [])
            lines.append(
                f"- Round {item.get('round')}: {item.get('caller')} met {attendees}."
            )
    else:
        lines.append("No meeting was recorded.")
    lines.extend(["", "## How work was distributed", ""])
    if writers:
        for row in writers[:16]:
            lines.append(f"- {row.get('path')} last written by {row.get('last_writer')}")
    else:
        lines.append("No file writes were recorded.")
    lines.extend(["", "## How we managed handoffs", ""])
    if handoffs:
        for item in handoffs[:12]:
            lines.append(
                f"- {item.get('from_agent')} handed work to {item.get('to_agent')}: {item.get('text')}"
            )
    else:
        lines.append("No handoff was recorded.")
    lines.extend(["", "## What emerged", ""])
    if subgoals:
        for item in subgoals:
            lines.append(
                f"- {item.get('subgoal')} first appeared in round {item.get('first_round')} "
                f"via {item.get('started_by')}."
            )
    else:
        lines.append("No named subgoal was recorded from the traces.")
    if disagreements:
        lines.append("Disagreement showed up:")
        for item in disagreements[:6]:
            lines.append(f"- Round {item.get('round')}: {item.get('text')}")
    else:
        lines.append("No disagreement was recorded.")
    if observation.get("deck_produced"):
        lines.append("A presentation was produced from the shared slides.")
    else:
        lines.append("No presentation file was found.")
    lines.append(f"The run stored {len(messages)} messages.")
    lines.append("")
    return "\n".join(lines)
