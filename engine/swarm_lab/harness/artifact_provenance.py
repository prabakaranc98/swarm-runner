"""Verify the stored artifact bytes against the workspace ledger and producing action."""

from typing import Any

from swarm_lab.harness.types import TraceEntry
from swarm_lab.harness.workspace import SwarmSpace, Workspace

TRACE_RECAP_PATH = "trace-recap.md"


def _read(workspace: Workspace, path: str) -> tuple[str | None, dict[str, Any]]:
    try:
        content, identity = workspace.read_version(path)
    except (OSError, UnicodeError, ValueError):
        return None, {}
    return (content if content.strip() else None), identity


def artifact_source(
    space: SwarmSpace, path: str, traces: list[TraceEntry]
) -> tuple[str | None, dict[str, Any] | None]:
    content, identity = _read(space.shared, path)
    if not content or not identity.get("write_id"):
        return content, None
    row = space.shared.last_write(path)
    if row.get("agent_id") not in space.private:
        return content, None
    for entry in reversed(traces):
        event = entry.payload
        if (
            entry.kind == "file_write"
            and event.get("scope") == "shared"
            and event.get("path") == path
            and event.get("write_id") == identity["write_id"]
            and event.get("sha256") == identity["sha256"]
            and event.get("agent_id") == row.get("agent_id")
            and event.get("round") == row.get("round")
            and event.get("provider") in {"openai", "mistral", "anthropic"}
            and event.get("turn_id")
            and event.get("action_id")
        ):
            origin = _authored_source(event, traces, set(space.private))
            if not origin:
                return content, None
            return content, {
                "path": path,
                **identity,
                **{key: event.get(key) for key in ("agent_id", "round", "turn_id", "action_id", "provider", "source_write_id")},
                "source_author_id": origin["agent_id"],
                "source_action_id": origin["action_id"],
            }
    return content, None


def _authored_source(
    final: dict[str, Any], traces: list[TraceEntry], agent_ids: set[str]
) -> dict[str, Any] | None:
    """Follow a publish or file handoff back to an agent's successful fs_write."""
    digest = final.get("sha256")
    current = final
    by_id = {}
    for row in traces:
        detail = row.payload
        if (
            detail.get("sha256") != digest
            or not detail.get("action_id")
            or detail.get("provider") not in {"openai", "mistral", "anthropic"}
            or detail.get("agent_id", detail.get("from_agent")) not in agent_ids
        ):
            continue
        if row.kind == "file_write" and detail.get("write_id"):
            by_id[detail["write_id"]] = detail
        elif row.kind == "handoff" and detail.get("recipient_write_id"):
            by_id[detail["recipient_write_id"]] = detail
    visited = set()
    while current.get("tool") != "fs_write":
        source_id = current.get("source_write_id")
        if source_id not in by_id or source_id in visited:
            return None
        visited.add(source_id)
        current = by_id[source_id]
    return current


def blog_artifacts(
    space: SwarmSpace, names: tuple[str, ...], traces: list[TraceEntry]
) -> dict[str, Any]:
    blog, provenance = None, None
    status = "missing"
    recap, recap_identity = _read(space.shared, TRACE_RECAP_PATH)
    if not recap_identity.get("write_id") or space.shared.last_author(TRACE_RECAP_PATH) != "trace":
        recap = None
    recap_path = TRACE_RECAP_PATH if recap else None
    for path in names:
        content, source = artifact_source(space, path, traces)
        if source:
            blog, provenance, status = content, source, "agent_authored"
            break
        if content and space.shared.last_author(path) == "trace" and not space.shared.last_write(path).get("write_id"):
            # Older runs stored the generated recap in blog.md, overwriting any draft.
            if not recap:
                recap, recap_path = content, path
        elif content:
            status = "unverified"
    return {
        "blog_markdown": blog,
        "blog_produced": provenance is not None,
        "blog_status": status,
        "blog_provenance": provenance,
        "trace_recap_markdown": recap,
        "trace_recap_path": recap_path,
    }
