from __future__ import annotations

from typing import Any

from swarm_lab.harness.types import AgentState
from swarm_lab.harness.workspace import Workspace

MEMORY_FILE = "memory/journal.md"
JOURNAL_LIMIT = 6000

ROUTINE = (
    "said still here",
    "said watching",
    "said i am reading",
    "said i am checking",
    "said the shared notes cover",
)


def ensure_memory_file(workspace: Workspace, agent_id: str) -> str:
    """Create the durable markdown memory file if it is missing."""
    try:
        return workspace.read(MEMORY_FILE)
    except FileNotFoundError:
        text = (
            f"# Memory for {agent_id}\n\n"
            "Notes that stay after the short active memory.\n\n"
            "## Journal\n"
        )
        workspace.write(MEMORY_FILE, text, agent_id=agent_id, round_index=0)
        return text


def read_memory_file(workspace: Workspace, agent_id: str) -> str:
    return ensure_memory_file(workspace, agent_id)


def update_memory_file(
    workspace: Workspace,
    agent_id: str,
    note: str,
    *,
    round_index: int,
) -> str:
    """Append a note to the markdown memory file. Older lines stay in the file."""
    current = ensure_memory_file(workspace, agent_id).rstrip()
    cleaned = " ".join(note.split())
    if not cleaned:
        return current + "\n"
    line = f"- Round {round_index}: {cleaned}"
    if current.endswith(line):
        return current + "\n"
    updated = _compact_journal(current + "\n" + line + "\n")
    workspace.write(MEMORY_FILE, updated, agent_id=agent_id, round_index=round_index)
    return updated


def _compact_journal(text: str) -> str:
    """Keep the journal readable. Older lines collapse into one summary."""
    if len(text) <= JOURNAL_LIMIT:
        return text if text.endswith("\n") else text + "\n"
    lines = text.splitlines()
    header = [line for line in lines if not line.startswith("- Round ")][:8]
    notes = [line for line in lines if line.startswith("- Round ")]
    kept = notes[-40:]
    dropped = max(0, len(notes) - len(kept))
    summary = f"- Round summary: compressed {dropped} older notes."
    return "\n".join([*header, "", "## Earlier", summary, "", "## Journal", *kept, ""])


def note_memory(agent: AgentState, note: str, limit: int) -> None:
    """Keep a working memory. Compress older routine notes instead of only appending."""
    cleaned = " ".join(note.split())
    if not cleaned:
        return
    if agent.memory and agent.memory[-1] == cleaned:
        return
    agent.memory.append(cleaned)
    if len(agent.memory) <= limit:
        return
    compress_memory(agent, limit)


def compress_memory(agent: AgentState, limit: int) -> dict[str, Any]:
    """Keep the goal and important observations. Drop or compress the rest."""
    head = [item for item in agent.memory[:1] if item]
    important: list[str] = []
    routine: list[str] = []
    for item in agent.memory[1:]:
        lower = item.lower()
        if any(marker in lower for marker in ROUTINE):
            routine.append(item)
            continue
        if any(
            marker in lower
            for marker in ("wrote", "search", "handoff", "disagree", "review", "failed", "meeting", "summary:")
        ):
            important.append(item)
        else:
            routine.append(item)
    kept = important[-(max(1, limit - 2)) :]
    dropped = routine + important[: max(0, len(important) - len(kept))]
    summary = _summarize(kept, dropped)
    agent.memory = (head + [f"summary: {summary}"] + kept)[-limit:]
    return {
        "summary": summary,
        "kept": list(agent.memory),
        "dropped": dropped[-8:],
    }


def consolidate_memory(agent: AgentState, limit: int, *, round_index: int, phase: str) -> dict[str, Any]:
    """Quiet pass: review memory and write a shorter summary of what mattered."""
    before = list(agent.memory)
    result = compress_memory(agent, limit)
    summary = (
        f"After {phase} round {round_index}, I kept {len(result['kept'])} notes. "
        f"{result['summary']}"
    )
    # The summary replaces the compressed line so the quiet pass is visible.
    if agent.memory and agent.memory[0].startswith("shared goal"):
        agent.memory = [agent.memory[0], f"summary: {summary}", *agent.memory[2:]][:limit]
    else:
        agent.memory = [f"summary: {summary}", *agent.memory[1:]][:limit]
    return {
        "round": round_index,
        "phase": phase,
        "agent_id": agent.id,
        "summary": summary,
        "before": before[-6:],
        "memory": list(agent.memory),
        "dropped": result["dropped"],
    }


def _summarize(kept: list[str], dropped: list[str]) -> str:
    if not kept and not dropped:
        return "Nothing important happened yet."
    highlights = "; ".join(kept[-3:]) if kept else "no durable observation"
    if dropped:
        return f"{highlights}. Compressed {len(dropped)} routine notes."
    return highlights
