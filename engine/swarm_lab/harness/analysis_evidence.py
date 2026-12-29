"""Summarize teamwork receipts without treating them as evaluation results."""

from collections import Counter, defaultdict
from typing import Any

from swarm_lab.harness.types import AnalysisFact, AnalysisTraceRef, TraceEntry


def teamwork_evidence(
    traces: list[TraceEntry], observation: dict[str, Any]
) -> list[AnalysisFact]:
    # Outcome totals cover all trace rows. Only reference samples are bounded.
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    refs: dict[str, list[AnalysisTraceRef]] = defaultdict(list)

    def record(group: str, outcome: str, entry: TraceEntry) -> None:
        counts[group][outcome] += 1
        if counts[group][outcome] <= 2:
            refs[group].append(AnalysisTraceRef(seq=entry.seq, kind=entry.kind, outcome=outcome))

    deliveries = []
    reads_by_version: dict[tuple[str, str], TraceEntry] = {}
    blog_matches = []
    blog = observation.get("blog_provenance") or {}
    blog_identity = ("write_id", "path", "sha256", "turn_id", "action_id", "provider", "agent_id")
    verified_blog_record = (
        observation.get("blog_status") == "agent_authored"
        and blog.get("provider") in ("openai", "mistral")
        and all(blog.get(key) for key in blog_identity)
    )
    for entry in traces:
        row = entry.payload
        result = row.get("result")
        result = result if isinstance(result, dict) else {}
        if entry.kind == "tool_call":
            ok = row.get("ok")
            outcome = "succeeded" if ok is True else "failed" if ok is False else "outcome not recorded"
            tool = row.get("tool")
            if tool == "fs_read":
                if row.get("scope") == "shared":
                    record("Shared reads", outcome, entry)
                reader, write_id = row.get("agent_id"), result.get("write_id")
                if outcome == "succeeded" and isinstance(reader, str) and isinstance(write_id, str) and write_id:
                    reads_by_version[reader, write_id] = entry
            elif tool == "web_search":
                if outcome == "succeeded":
                    hits = result.get("hits")
                    source = result.get("source")
                    if not isinstance(hits, list):
                        outcome = "results not recorded"
                    elif not hits:
                        outcome = "no hits"
                    elif source in ("web", "briefing"):
                        outcome = f"{source} hits returned"
                    else:
                        outcome = "hits with unknown origin"
                record("Search", outcome, entry)
            elif tool in ("memory_read", "memory_write"):
                if tool == "memory_read" and outcome == "succeeded":
                    outcome = "read with ref" if result.get("read_ref") else "read without ref"
                record("Memory tools", outcome if tool == "memory_read" else f"write: {outcome}", entry)
        elif entry.kind == "file_write" and row.get("scope") == "shared":
            record("Shared writes", "write recorded", entry)
            if verified_blog_record and all(row.get(key) == blog[key] for key in blog_identity):
                blog_matches.append(entry)
        elif entry.kind == "handoff" and row.get("reason") == "work_handoff":
            deliveries.append(entry)

    for entry in deliveries:
        row = entry.payload
        receiver, write_id = row.get("to_agent"), row.get("recipient_write_id")
        read = None
        if isinstance(receiver, str) and isinstance(write_id, str) and write_id:
            read = reads_by_version.get((receiver, write_id))
        if read is not None and read.seq > entry.seq:
            record("Work handoffs", "recipient read matched", entry)
            if counts["Work handoffs"]["recipient read matched"] <= 2:
                refs["Work handoffs"].append(AnalysisTraceRef(seq=read.seq, kind=read.kind, outcome="matching read"))
        else:
            record("Work handoffs", "no linked recipient read", entry)

    descriptions = {
        "Shared reads": "Tool receipts distinguish successful reads from failed attempts. A read does not prove reuse.",
        "Shared writes": "Shared file-write receipts do not establish authorship of the final result or division of work.",
        "Work handoffs": "A recipient read is linked only by the named recipient and copied write ID. Delivery alone is not uptake.",
        "Search": "Search hits report the tool's recorded origin; neither a hit nor a citation label verifies a claim.",
        "Memory tools": "Memory receipts and refs document access, not whether an agent applied the material.",
    }
    facts = [
        AnalysisFact(
            label=label,
            detail=detail if counts[label] else f"No matching trace rows recorded. {detail}",
            counts=dict(counts[label]),
            refs=refs[label],
        )
        for label, detail in descriptions.items()
    ]
    artifact = observation.get("deck_produced")
    identity = observation.get("artifact_identity") or {}
    identity_note = ""
    if identity.get("path") and identity.get("sha256"):
        identity_note = (
            f" Canonical {identity['path']} version {identity.get('version') or 0} "
            f"digest {identity['sha256'][:12]}."
        )
    facts.append(AnalysisFact(
        label="Shared result",
        detail=(
            "The stored observation reports an artifact present. This is not a quality check."
            + identity_note
            if artifact is True else "The stored observation reports no shared result."
            if artifact is False else "Artifact presence was not recorded."
        ),
        provenance=identity or None,
    ))
    if "blog_status" in observation or "blog_produced" in observation or observation.get("follow_up"):
        verified = bool(blog_matches)
        facts.append(AnalysisFact(
            label="Team blog",
            detail=(
                "The stored authorship check verified the written artifact. Its claims were not checked."
                if verified else "No team-authored blog was recorded."
                if observation.get("blog_status") == "missing" else "Blog authorship is unverified."
            ),
            provenance=blog if verified else None,
            refs=[
                AnalysisTraceRef(seq=entry.seq, kind=entry.kind, outcome="recorded blog write")
                for entry in blog_matches[:2]
            ] if verified else [],
        ))
    return facts
