from __future__ import annotations

from collections import defaultdict
from typing import Any

from swarm_lab.harness.types import SwarmMessage, TraceEntry


def shared_activity(observation: dict[str, Any]) -> dict[str, Any]:
    """Recompute public contributions instead of exporting private activity totals."""
    paths = defaultdict(set)
    for row in _shared_writers(observation):
        for actor in row.get("writes") or [row.get("last_writer")]:
            if actor:
                paths[actor].add(row["path"])
    work = []
    for row in observation.get("work_split") or []:
        actor = row.get("agent_id")
        if actor:
            public = {"agent_id": actor}
            # An already projected checkpoint carries only public counts.
            # Legacy files_written includes private activity and is never reused.
            count = len(paths[actor]) if "writers" in observation else row.get("shared_file_count")
            if type(count) is int and count > 0:
                public["shared_file_count"] = count
            work.append(public)
    return {"work_split": work}


def _shared_writers(observation: dict[str, Any]) -> list[dict[str, Any]]:
    # An unscoped historical path cannot prove publication. Never infer scope from its name.
    return [row for row in observation.get("writers") or [] if row.get("scope") == "shared"]


def build_run_recap(
    *,
    observation: dict[str, Any],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    agents: list[Any],
) -> str:
    """Short factual recap the blog phase can read. No invented events."""
    lines = ["What the traces show so far:"]
    work = shared_activity(observation)["work_split"]
    if work:
        lines.append("Observed work:")
        for row in work:
            if count := row.get("shared_file_count"):
                lines.append(f"- {row['agent_id']}: contributed to {count} shared file(s).")
    writers = _shared_writers(observation)
    if writers:
        lines.append("Who wrote which file:")
        for row in writers[:24]:
            lines.append(f"- {row.get('path')}: last writer {row.get('last_writer')}")
    if observation.get("deck_produced"):
        lines.append("A presentation was produced.")
    else:
        lines.append("No presentation file was found.")
    lines.append(f"Agents: {len(agents)}.")
    return "\n".join(lines)


def trace_recap_markdown(
    *,
    observation: dict[str, Any],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    agents: list[Any],
    prompt_condition: str,
) -> str:
    """Generate an observer recap from recorded events, separate from the agent-authored blog."""
    writers = _shared_writers(observation)
    lines = [
        "# Generated trace recap",
        "",
        "The harness summarizes shared files here. Private work and handoff activity stay in the operator trace.",
    ]
    lines.extend(["", "Participating agents: " + ", ".join(a.id for a in agents)])
    lines.extend(["", "## How we planned", ""])
    if prompt_condition == "explicit":
        lines.append(
            "The prompt asked us to coordinate and divide the work, without naming jobs."
        )
    else:
        lines.append(
            "The prompt only hinted that a finished shared result was useful."
        )
    lines.extend(["", "## How work was distributed", ""])
    if writers:
        for row in writers[:16]:
            lines.append(f"- {row.get('path')} last written by {row.get('last_writer')}")
    else:
        lines.append("No shared file writes were recorded.")
    lines.extend(["", "## What emerged", ""])
    if observation.get("deck_produced"):
        lines.append("A presentation was produced from the shared slides.")
    else:
        lines.append("No presentation file was found.")
    # A broadcast on a sparse graph may still reach only a neighborhood.
    roster = {agent.id for agent in agents}
    broadcasts = sum(
        1 for message in messages
        if message.sender in roster and message.recipients
        and set(message.recipients) == roster - {message.sender}
    )
    lines.append(f"The run stored {broadcasts} messages addressed to the entire swarm.")
    lines.append("")
    return "\n".join(lines)
