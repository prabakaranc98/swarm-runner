"""Shared-write rules, claims, and compact turn context for the swarm harness.

Agents can reserve work, must read a shared version before they overwrite it,
and see author, version, and open claims. These rules are not roles.
"""

from __future__ import annotations

from typing import Any

from swarm_lab.harness.workspace import SwarmSpace

RENDERED_NAMES = ("deck.html", "view.html")
ARTIFACT_HINTS = (
    "slides.md",
    "deck.md",
    "presentation.md",
    "lunchbox.html",
    "view.html",
    "design.md",
    "draft.md",
    "outcome.md",
    "circle.md",
    "ledger.md",
    "mechanism.md",
    "blog.md",
)
SHORT_GOAL = 280


def last_writer(space: SwarmSpace, path: str) -> str | None:
    writer = None
    for row in space.shared.ledger():
        if str(row.get("path") or "") == path:
            writer = str(row.get("agent_id") or "") or writer
    return writer


def shared_text(space: SwarmSpace, path: str) -> str | None:
    try:
        return space.shared.read(path, limit=0)
    except (FileNotFoundError, KeyError, OSError, ValueError):
        return None


def artifact_paths(extra: tuple[str, ...] | list[str] | None = None) -> tuple[str, ...]:
    names = list(ARTIFACT_HINTS)
    for name in extra or ():
        if name not in names:
            names.append(name)
    return tuple(names)


def open_claims_text(space: SwarmSpace) -> str:
    claims = space.open_claims()
    if not claims:
        return "- (no open claims)"
    return "\n".join(
        f"- {item['key']} claimed by {item['agent_id']}"
        + (f" [ref:{item['claim_ref']}]" if item.get("claim_ref") else "")
        for item in claims
    )


def short_goal(goal: str) -> str:
    text = " ".join((goal or "").split())
    if len(text) <= SHORT_GOAL:
        return text
    return text[: SHORT_GOAL - 1].rstrip() + "…"


def deliverable_notice(status: dict, names: tuple[str, ...], *, last_main_turn: bool) -> str:
    path = status.get("path")
    if status["state"] == "present":
        return f"Shared deliverable: {path or 'The draft'} passes the submission check."
    detail = short_goal(status.get("detail") or "")
    if status["state"] == "missing":
        files = path or ", ".join(names)
        notice = f"Missing from shared context: {files}. {detail}".rstrip()
    else:
        notice = f"Shared deliverable: {path or 'The draft'} needs changes. {detail}".rstrip()
    if last_main_turn:
        notice += " This is your last assigned main turn."
    return notice


def compact_listing(
    space: SwarmSpace,
    agent_id: str,
    *,
    goal: str = "",
    artifacts: tuple[str, ...] | list[str] | None = None,
    include_work: bool = False,
) -> str:
    parts = []
    if goal:
        parts.append(f"Goal: {short_goal(goal)}")
    if include_work and space.work_board is not None:
        work = space.work_board.preview(agent_id)
        if work:
            parts.append(work)
    parts.append("Open claims:")
    parts.append(open_claims_text(space))
    handed = list(getattr(space, "received", {}).get(agent_id) or [])
    if handed:
        parts.append("Handed to you:")
        for item in handed[-4:]:
            path = item.get("path") or ""
            sender = item.get("from_agent") or "a teammate"
            excerpt = " ".join(str(item.get("excerpt") or "").split())
            line = f"- {path} from {sender}. It is in your private workspace."
            if item.get("handoff_id"):
                line += f" [ref:{item['handoff_id']}]"
            if excerpt:
                line += f" Excerpt: {excerpt[:240]}"
            parts.append(line)
    shared_files = set(space.shared.list_files("."))
    missing = [name for name in (artifacts or ()) if name and name not in shared_files]
    if missing:
        parts.append(
            "Missing from shared context: "
            + ", ".join(missing)
            + ". Do not read a missing file again. Write or publish it when the notes are ready."
        )
    parts.append(space.combined_listing(agent_id))
    return "\n".join(parts)


def read_shared_brief(space: SwarmSpace, *, file_limit: int = 8, excerpt: int = 700) -> dict[str, Any]:
    """Shared listing with author and version. File bodies stay out of the prompt."""
    files = space.shared.list_files(".")
    searches = list(getattr(space, "searches", []) or [])[-4:]
    lines = ["Shared files:"]
    if not files:
        lines.append("- (shared context is empty)")
    for path in files:
        writer = last_writer(space, path)
        version = space.shared.version(path)
        bit = f"- {path} (version {version}"
        if writer:
            bit += f", author {writer}"
        bit += ")"
        lines.append(bit)
    if searches:
        lines.append("Recent shared searches:")
        for item in searches:
            lines.append(f"- {item.get('agent_id')}: {item.get('query')}")
    return {
        "files": files,
        "reads": [],
        "searches": searches,
        "text": "\n".join(lines),
        "file_limit": file_limit,
        "excerpt": excerpt,
    }


def incoming_shared_text(space: SwarmSpace, agent_id: str, tool: str, args: dict[str, Any]) -> str | None:
    path = str(args.get("path") or "")
    if tool == "fs_write":
        return str(args.get("content") or "")
    if tool == "publish" and path:
        try:
            return space.agent(agent_id).read(path, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            return shared_text(space, path)
    return None


def duplicate_teammate_write(
    space: SwarmSpace,
    agent_id: str,
    path: str,
    incoming: str | None,
) -> dict[str, Any] | None:
    """Skip a write that would republish a teammate's unchanged file."""
    if not path or incoming is None:
        return None
    existing = shared_text(space, path)
    if existing is None:
        return None
    writer = last_writer(space, path)
    if writer and writer != agent_id and incoming == existing:
        return {
            "skipped": True,
            "path": path,
            "reason": f"{path} was already published by {writer}",
            "read": existing[:400],
            "writer": writer,
        }
    return None


def stale_shared_write(space: SwarmSpace, agent_id: str, path: str) -> str | None:
    """Refuse a shared overwrite of a version this agent has not read."""
    if not path:
        return None
    if shared_text(space, path) is None:
        return None
    version = space.shared.version(path)
    seen = space.seen_version(agent_id, path)
    writer = last_writer(space, path) or "unknown"
    if seen != version:
        return (
            f"{path} is version {version} by {writer}. "
            f"Read that version before writing over it."
        )
    return None
