"""Bounded working sets for phase prompts.

Full text stays in a durable file or trace. The prompt keeps a short excerpt,
the goal, the latest change notice, and any explicit error.
"""

from __future__ import annotations

import json
from typing import Any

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

KEEP_PREFIXES = (
    "Goal:",
    "Missing from shared context:",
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


def bound_heard(heard: list[str], *, durable: str = "run messages") -> list[str]:
    kept = heard[-HEARD_LINES:]
    bounded = [bound_text(line, HEARD_LINE_CHARS, durable=durable) if len(line) > HEARD_LINE_CHARS else line for line in kept]
    if len(heard) > HEARD_LINES:
        bounded.insert(0, f"Earlier teammate updates omitted. Full content: {durable}")
    return bounded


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


def bound_tool_result(text: str | None, *, durable: str) -> str:
    """Keep a head and a tail so a long read is not reduced to its opening only."""
    raw = text or ""
    error = tool_error(raw)
    keep = [f"Error: {error}"] if error else None
    if len(raw) <= TOOL_RESULT_CHARS:
        return bound_text(raw, TOOL_RESULT_CHARS, durable=durable, keep=keep)
    half = max(200, TOOL_RESULT_CHARS // 2)
    lines = []
    if error:
        lines.append(f"Error: {error}")
    lines.append(raw[:half].rstrip())
    lines.append("[truncated]")
    lines.append(raw[-half:].lstrip())
    if durable:
        lines.append(f"Full content: {durable}")
    return "\n".join(lines)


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
    for row in rows:
        path = str(row.get("path") or "")
        if path:
            latest[path] = row
    if not latest:
        return "Changed: none"
    bits = []
    for path, row in list(latest.items())[-limit:]:
        writer = row.get("agent_id") or "unknown"
        version = row.get("version") or row.get("round") or "?"
        bits.append(f"{path} v{version} by {writer}")
    return "Changed: " + "; ".join(bits)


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
