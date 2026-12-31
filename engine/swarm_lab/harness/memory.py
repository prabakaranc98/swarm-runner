from __future__ import annotations

import json
import re
from typing import Any

from swarm_lab.harness.types import AgentState
from swarm_lab.harness.workspace import Workspace

MEMORY_FILE = "memory/journal.md"
JOURNAL_LIMIT = 6000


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
    """Append to the private journal, compacting when it exceeds the character budget."""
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


def note_label(key: str) -> str:
    """Quote ambiguous labels while keeping existing simple keys readable."""
    key = " ".join(key.split())
    return "@key " + json.dumps(key, ensure_ascii=False) if ": " in key or key.startswith("@key ") else key


def _note_key(body: str) -> str | None:
    if body.startswith('@key "'):
        try:
            label, end = json.JSONDecoder().raw_decode(body, len("@key "))
            if body[end:].startswith(": "):
                return label.casefold()
        except ValueError:
            pass  # Legacy unquoted text
    label, sep, _ = body.partition(": ")
    return label.casefold() if sep else None


def current_note(text: str, key: str) -> str | None:
    """Look up an explicit key before matching incidental text or activity."""
    wanted = " ".join(key.split()).casefold()
    for line in reversed(text.splitlines()):
        if re.search(r" \[memory:[a-z0-9.]+\]$", line):
            if _note_key(re.sub(r"^- Round [0-9]+: ", "", line)) == wanted:
                return line
    return None


def record_tool_memory(agent, tick, tool, scope, path, ok, limit):
    """Reconcile the latest outcome of the same operation. History remains in the trace."""
    if tool in ("fs_write", "publish", "peer_check") and path and scope in ("shared", "private"):
        # Keep the private clue in slot zero. A different file, operation or scope
        # must never erase a failure. Treat paths as data, including spaces.
        key = f"{tool} {scope} {' '.join(path.split())}"
        if len(key) <= 160 and path == " ".join(path.split()):
            agent.memory[1:] = [note for note in agent.memory[1:]
                                if not (note.startswith("round ") and
                                        note.partition(": ")[2] in (key + " failed", key + " succeeded"))]
            note_memory(agent, f"round {tick}: {key} {'succeeded' if ok else 'failed'}", limit)
            return
    target = f" {scope} {path}" if path and len(path) <= 160 else ""
    note_memory(agent, f"round {tick}: tried {tool}{target}; {'ok' if ok else 'failed'}", limit)


def journal_selection(lines: list[str], limit: int, *, explicit_only: bool = False) -> list[str]:
    """Reserve space for the latest explicit notes. Keep one value per current key."""
    explicit, routine, seen = [], [], set()
    for line in reversed(lines):
        if line.startswith("- Round summary:"):
            continue
        body = re.sub(r"^- Round [0-9]+: ", "", line)
        if re.match(r"After \S+ round \d+, I kept \d+ notes\.", body) and "[memory:" not in body:
            continue
        if re.search(r" \[memory:[a-z0-9.]+\]$", body):
            key = ("note", _note_key(body) or body.casefold())
            bucket = explicit
        elif explicit_only:
            continue
        else:
            key = ("activity", body)
            bucket = routine
        if key not in seen:
            bucket.append(line)
            seen.add(key)
    return list(reversed((explicit + routine)[:limit]))


def _compact_journal(text: str) -> str:
    """Bound journal size even for long entries. Preserve chronological order on disk."""
    if len(text) <= JOURNAL_LIMIT:
        return text if text.endswith("\n") else text + "\n"
    lines = text.splitlines()
    header = text.split("## Journal", 1)[0].split("## Earlier", 1)[0].rstrip()[:300]
    header += "\n\n## Journal\n- Round summary: older activity compacted.\n"
    notes = [line for line in lines if line.startswith("- Round ")]
    remaining = JOURNAL_LIMIT - len(header)
    kept = set()
    for line in reversed(journal_selection(notes, len(notes))):
        if len(line) + 1 <= remaining:
            kept.add(line)
            remaining -= len(line) + 1
    ordered = []
    for line in reversed(notes):
        if line in kept:
            kept.remove(line)
            ordered.append(line)
    return header + "".join(line + "\n" for line in reversed(ordered))


def note_memory(agent: AgentState, note: str, limit: int) -> None:
    """Keep the seed and the most recent observations within the entry budget."""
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
    """Summarize for the audit log without putting a second copy into working memory."""
    # The seed is opaque study data. Discard generated summaries from old checkpoints.
    head = agent.memory[:1]
    observations = [item for item in agent.memory[1:] if not item.startswith("summary:")]
    cut = max(0, len(observations) - (limit - len(head)))
    dropped, kept = observations[:cut], observations[cut:]
    agent.memory = head + kept
    highlights = " · ".join(note[:180] for note in kept[-3:])
    return {
        "summary": f"Retained {len(kept)} observations, evicted {len(dropped)}. {highlights}".rstrip(),
        "kept": list(agent.memory),
        "dropped": dropped[-8:],
    }


def consolidate_memory(agent: AgentState, limit: int, *, round_index: int, phase: str) -> dict[str, Any]:
    """Record a bounded snapshot for operators without ranking the agent's language."""
    before = list(agent.memory)
    result = compress_memory(agent, limit)
    return {
        "round": round_index,
        "phase": phase,
        "agent_id": agent.id,
        "summary": f"After {phase} round {round_index}, I kept {len(result['kept'])} notes. {result['summary']}",
        "before": before[-6:],
        "memory": result["kept"],
        "dropped": result["dropped"],
    }
