"""Bounded working sets for phase prompts.

Full text stays in a durable file or trace. The prompt keeps a short excerpt,
the goal, the latest change notice, and any explicit error.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

LISTING_CHARS = 2200
TOOL_RESULT_CHARS = 1000
TURN_TOOL_CHARS = 6000
RECAP_CHARS = 1800
CRITIQUE_CHARS = 1200
HEARD_LINES = 8
HEARD_LINE_CHARS = 220
MENTOR_ARTIFACT_CHARS = 3500
MENTOR_BLOG_CHARS = 1800
PROMPT_CHARS = 12000
CUSTOM_NOTE_CHARS = 480
MAX_MEMORY_ENTRIES = 8


class ContextPolicy(BaseModel):
    """Working set limits in characters. Monetary and token admission remain separate."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    explicit_decisions: bool = Field(default=False, strict=True)
    pace_tokens: bool = False
    calls_per_turn: int | None = Field(default=None, ge=1, strict=True)
    final_barrier: bool = False
    focus_work: bool = False
    fresh_board: bool = False
    track_changes: bool = False
    response_round: bool = False
    project_board: bool = False
    share_trials: bool = False
    trial_snapshot: Literal["self", "neighbors", "team"] | None = None
    peer_critique: bool = False
    final_check: bool = False
    require_final_approval: bool = Field(default=False, strict=True)
    review_reference: str | None = Field(default=None, min_length=1, max_length=3000)
    retain_updates: bool = False
    # Tool name to an already visible private result field. Disabled by default.
    retain_results: dict[str, str] = Field(default_factory=dict, max_length=8)
    evidence_board: bool = False
    runtime_guide: bool = False
    recall_pages: bool = False
    message_chars: int = Field(default=HEARD_LINES * HEARD_LINE_CHARS, ge=256, le=6000)
    evidence_chars: int = Field(default=2200, ge=0, le=8000)
    excerpt_chars: int = Field(default=350, ge=0, le=1500)
    replay_updates: int = Field(default=1, ge=0, le=4)
    memory_entries: int = Field(default=3, ge=1, le=MAX_MEMORY_ENTRIES)


def turn_allowance(available: int, rounds_left: int, speakers: int) -> int:
    """Soft per-speaker target. Reallocate unused capacity at the next barrier."""
    if rounds_left < 1 or speakers < 1:
        raise ValueError("A budget allocation needs remaining rounds and active speakers")
    return max(0, available) // (rounds_left * speakers)


def should_yield_tokens(allowance: int | None, used: int, calls: int) -> bool:
    """A first call still goes through the global admission check. Estimate later calls from this turn."""
    return allowance is not None and calls > 0 and (allowance - used) * calls < used


def stale_result(result: dict, current: dict[str, str] | None) -> bool:
    path = result.get("path")
    return bool(current is not None and result.get("scope") == "shared" and result.get("write_id")
                and isinstance(path, str) and current.get(path) != result["write_id"])


def project_result(raw: str, current: dict[str, str] | None) -> tuple[str, bool]:
    """Keep error, tool and return data. The full action remains on the trace."""
    try:
        row = json.loads(raw)
    except ValueError:
        return raw, False
    if not isinstance(row, dict) or "ok" not in row:
        return raw, False
    visible, stale = feedback_record(row, current)
    return json.dumps(visible, ensure_ascii=stale), stale


def feedback_record(outcome: dict, current: dict[str, str] | None) -> tuple[dict, bool]:
    """Apply the same redactions to fresh feedback and historical observations."""
    row = outcome.copy()
    tried = row.pop("tried", None)
    if isinstance(tried, dict):
        row["tool"] = tried.get("tool") or tried.get("action")
        if tried.get("path"):
            row["path"] = tried["path"]
        args = tried.get("args") or {}
        if isinstance(args, dict) and not row.get("ok"):
            row["target"] = {k: args[k] for k in ("path", "scope", "offset") if k in args}
    row.pop("_effect_receipt", None)
    result = row.get("result")
    if isinstance(result, dict) and row.get("tool") == "context_focus":
        # Old checkpoints can contain a copy of the now-retired summary.
        row["result"] = {k: result[k] for k in ("mode", "journal_preserved", "sources_count") if k in result}
    if isinstance(result, dict) and row.get("tool") == "fs_write" and isinstance(result.get("wrote"), dict):
        result = result["wrote"]
    if isinstance(result, dict) and stale_result(result, current):
        return {"tool": row.get("tool"), "ok": True, "path": result["path"],
                "note": "Newer shared version available. Read it before using this file."}, True
    if row.get("ok") and isinstance(result, dict) and row.get("tool") in ("peer_check", "fs_write"):
        # The actor knows its own submission. Keep the receipt, not the repeated
        # evidence, hashes and old byte counts. The full result stays in the trace.
        row["result"] = {key: result[key] for key in ("path", "scope", "author", "version", "write_id",
                                                     "bytes", "verdict") if key in result}
    if row.get("ok") and row.get("public_message"):
        row["public_message"] = "Sent"
    return {k: v for k, v in row.items() if v is not None}, False


KEEP_PREFIXES = (
    "Goal:",
    "Missing from shared context:",
    "Shared deliverable:",
    "Changed:",
    "Error:",
    "Full ",
)


def bound_text(text: str | None, limit: int, *, durable: str, keep: list[str] | None = None) -> str:
    """Return a bounded excerpt and point at the durable full content."""
    raw = text or ""
    required = _required_lines(raw, keep)
    pointer = f"Full content: {durable}"
    if len(raw) <= limit and all(line in raw for line in required):
        if pointer not in raw and durable:
            return raw if not raw else f"{raw}\n{pointer}"
        return raw
    reserved = required + ([pointer] if durable else [])
    reserved_size = sum(len(line) + 1 for line in reserved) + 24
    body_budget = max(0, limit - reserved_size)
    body = raw[:body_budget].rstrip()
    lines = [line for line in required if line not in body]
    if body:
        lines.append(body)
    if durable and pointer not in lines:
        lines.append(pointer)
    lines.append("[truncated]")
    bounded = "\n".join(lines)
    if len(bounded) > limit + 80:
        bounded = bounded[: limit + 80]
    return bounded


def bound_heard(heard: list[str], *, durable: str = "run messages", budget: int = HEARD_LINES * HEARD_LINE_CHARS) -> list[str]:
    kept = heard[-HEARD_LINES:]
    if any(line.startswith("[ref:msg-") for line in kept):
        # Pack whole messages into the existing budget. The turn cursor retries
        # those left out. Avoid spending 220 characters on eight cut-off claims.
        remaining = budget
        bounded = []
        for line in reversed(kept):
            if len(line) <= remaining:
                bounded.append(line)
                remaining -= len(line)
            elif not bounded:
                bounded.append(line[:remaining - 32] + "\n[truncated] See run messages.")
                break
        bounded.reverse()
    else:
        bounded = [bound_text(line, HEARD_LINE_CHARS, durable=durable) if len(line) > HEARD_LINE_CHARS else line for line in kept]
    if len(heard) > len(bounded):
        bounded.insert(0, f"Earlier teammate updates omitted. Full content: {durable}")
    return bounded


def fit_mail(pending: tuple[tuple[int, str], ...], board: list[str], budget: int):
    """Reserve a contiguous prefix for durable mail. Keep remaining board updates in order."""
    if not pending:
        return (), board
    page = []
    for seq, line in pending:
        if len(page) == HEARD_LINES or len(line) > budget:
            break
        page.append((seq, line))
        budget -= len(line) + 1
    remaining = []
    for line in reversed(board):
        if len(remaining) + len(page) >= HEARD_LINES or len(line) > budget:
            break
        remaining.append(line)
        budget -= len(line) + 1
    return tuple(page), [*(line for _, line in page), *reversed(remaining)]


def latest_teammate_updates(
    heard: list[str], *, previous: dict[str, str] | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Keep distinct updates in delivery order, even if a peer sends twice between calls."""
    # Snapshots are bounded by the inbox. The previous cursor may still use sender keys.
    seen = set((previous or {}).values())
    current = list(dict.fromkeys(str(line) for line in heard if line))
    return [line for line in current if line not in seen], {str(i): line for i, line in enumerate(current)}


def summarize_memory(notes: list[str], *, limit: int = 4) -> list[str]:
    cleaned = [str(item).strip() for item in notes if str(item).strip()]
    return cleaned[-limit:] if limit > 0 else []


def tool_error(text: str | None) -> str | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if error:
            return str(error)
        if payload.get("ok") is False:
            return str(payload.get("error") or "tool failed")
    for line in raw.splitlines():
        if line.lower().startswith("error:"):
            return line.split(":", 1)[1].strip() or line
    return None


def fit_read_page(outcome, offset):
    """Return an intact, verifiable page for ordinary prompts, keeping original character offsets."""
    result = outcome.get("result")
    if not (outcome.get("ok") and isinstance(result, dict) and result.get("scope") == "shared"
            and result.get("content") and result.get("read_ref") and result.get("write_id")):
        return outcome

    def fits(row):
        return len(project_result(json.dumps(row), None)[0]) <= TOOL_RESULT_CHARS

    if fits(outcome):
        return outcome
    text = result["content"]
    if result.get("next_offset") is not None:
        text = text[:result["next_offset"] - offset]
    low, high, best = 1, min(len(text), TOOL_RESULT_CHARS), None
    while low <= high:
        size = (low + high) // 2
        page = {**result, "content": text[:size], "next_offset": offset + size}
        candidate = {**outcome, "result": page}
        if fits(candidate):
            best = candidate
            low = size + 1
        else:
            high = size - 1
    return best or outcome


def bound_tool_result(text: str | None, *, durable: str) -> str:
    """Keep a head and a tail so a long read is not reduced to its opening only."""
    raw = text or ""
    if len(raw) <= TOOL_RESULT_CHARS:
        return raw
    # Charge the diagnostic and pointer against the same bound as the excerpt.
    error = tool_error(raw)
    prefix = f"Error: {error[:TOOL_RESULT_CHARS // 4]}\n" if error else ""
    pointer = f"\nFull content: {durable[:TOOL_RESULT_CHARS // 4]}" if durable else ""
    marker = "\n[truncated]\n"
    room = TOOL_RESULT_CHARS - len(prefix + marker + pointer)
    head = room // 2
    return prefix + raw[:head].rstrip() + marker + raw[-(room - head):].lstrip() + pointer


def bound_turn_results(results: list[str], *, durable: str) -> str:
    """Keep every result from the current turn, each inside the tool-result bound."""
    if not results:
        return ""
    bounded = [bound_tool_result(item, durable=durable) for item in results]
    joined = "\n".join(bounded)
    if len(joined) <= TURN_TOOL_CHARS:
        return joined
    return bound_text(joined, TURN_TOOL_CHARS, durable=durable)


def change_notice(rows: list[dict[str, Any]], *, limit: int = 4) -> str:
    latest: dict[str, dict[str, Any]] = {}
    revisions: dict[str, int] = {}
    for row in rows:
        path = str(row.get("path") or "")
        if path:
            revisions[path] = revisions.get(path, 0) + 1
            latest.pop(path, None)
            latest[path] = row
    if not latest:
        return "Changed: none"
    bits = []
    for path, row in list(latest.items())[-limit:]:
        writer = row.get("agent_id") or "unknown"
        version = row.get("version") or revisions[path]
        bits.append(f"{path} v{version} by {writer}")
    return "Changed: " + "; ".join(bits)


def fit_messages(messages: list[Any], *, keep: list[str] | None = None, limit: int = PROMPT_CHARS) -> list[Any]:
    """Keep the assembled prompt inside PROMPT_CHARS without dropping task text.

    The system message, including an accepted custom goal or behavior, stays
    intact. Extra working-set text in later messages is shortened and pointed
    at the durable trace. If the required task text itself cannot fit, the
    call fails instead of silently dropping it.
    """
    if prompt_chars(messages) <= limit:
        return messages
    if not messages:
        return messages
    system = messages[0]
    system_text = str(getattr(system, "content", "") or "")
    if len(system_text) > limit:
        raise ValueError("system prompt exceeds the prompt bound; task text was not shortened")
    remaining = limit - len(system_text)
    fitted = [system]
    required = [line for line in (keep or []) if line]
    for message in messages[1:]:
        content = str(getattr(message, "content", "") or "")
        if len(content) <= remaining:
            fitted.append(message)
            remaining -= len(content)
            continue
        bounded = bound_text(content, max(remaining, 1), durable="run traces", keep=required)
        if len(bounded) > remaining:
            head = "\n".join(line for line in required if line in content)
            pointer = "Full content: run traces"
            tail_budget = remaining - len(head) - len(pointer) - 2
            if tail_budget < 0 or any(line not in content for line in required):
                raise ValueError("prompt bound cannot keep the required task text")
            bounded = "\n".join(part for part in (head, content[:tail_budget].rstrip(), pointer) if part)
        if len(bounded) > remaining:
            raise ValueError("prompt bound cannot keep the required task text")
        fitted.append(message.model_copy(update={"content": bounded}))
        remaining -= len(bounded)
    blob = "\n".join(str(getattr(item, "content", "") or "") for item in fitted)
    original = "\n".join(str(getattr(item, "content", "") or "") for item in messages)
    missing = [line for line in required if line in original and line not in blob]
    if missing or prompt_chars(fitted) > limit:
        raise ValueError("prompt bound cannot keep the required task text")
    if system_text not in blob:
        raise ValueError("system prompt exceeds the prompt bound; task text was not shortened")
    return fitted


def prompt_chars(messages: list[Any]) -> int:
    total = 0
    for item in messages:
        content = getattr(item, "content", None)
        if content is None and isinstance(item, dict):
            content = item.get("content")
        total += len(str(content or ""))
    return total


def _required_lines(text: str, keep: list[str] | None) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        if line.startswith(KEEP_PREFIXES):
            found.append(line)
    for line in keep or []:
        if line and line not in found:
            found.append(line)
    return found
