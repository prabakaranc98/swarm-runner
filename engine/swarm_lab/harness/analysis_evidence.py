"""Summarize teamwork receipts without treating them as evaluation results."""

from collections import Counter, defaultdict
from typing import Any

from swarm_lab.harness.context_documents import CONTEXT_READ
from swarm_lab.harness.types import AnalysisFact, AnalysisTraceRef, TraceEntry

TEAMWORK_EVIDENCE_VERSION = 1


def peer_file_evidence(traces: list[TraceEntry], observation: dict[str, Any]) -> AnalysisFact:
    """Join a prior peer file version, the reader's receipt, and a write citing it."""
    artifacts = [
        observation.get("artifact_identity"),
        observation.get("design_note_identity"),
        *(observation.get("artifact_versions") or ()),
    ]
    final_versions = {
        (item["write_id"], item["sha256"], item["path"])
        for item in artifacts
        if item and all(item.get(key) for key in ("write_id", "sha256", "path"))
    }
    writes: dict[str, TraceEntry] = {}
    copies: dict[str, TraceEntry] = {}
    reads: dict[tuple[str, str], tuple[TraceEntry, TraceEntry]] = {}
    counts: Counter[str] = Counter()
    examples: list[list[AnalysisTraceRef]] = []
    for entry in traces:
        row = entry.payload
        agent = row.get("agent_id")
        if entry.kind == "handoff" and row.get("reason") == "work_handoff":
            if copy_id := row.get("recipient_write_id"):
                copies[copy_id] = entry
            continue
        if entry.kind == "tool_call" and row.get("tool") == "fs_read" and row.get("ok") is True:
            result = row.get("result")
            if not isinstance(result, dict) or not (ref := result.get("read_ref")) or ref != row.get("action_id"):
                continue
            source_id = result.get("write_id")
            if row.get("scope") == "shared":
                source = writes.get(source_id)
                peer = source.payload.get("agent_id") if source and source.payload.get("scope") == "shared" else None
            elif row.get("scope") == "private":
                source = copies.get(source_id)
                peer = source.payload.get("from_agent") if source and source.payload.get("to_agent") == agent else None
            else:
                continue
            if agent and peer and peer != agent and result.get("sha256") and result["sha256"] == source.payload.get("sha256"):
                reads[agent, ref] = (source, entry)
            continue
        if entry.kind != "file_write" or not (write_id := row.get("write_id")):
            continue
        if row.get("scope") == "shared" and agent and row.get("sha256") and row.get("path"):
            match = next((reads[agent, ref] for ref in row.get("uses") or () if (agent, ref) in reads), None)
            draft = writes.get(row.get("source_write_id")) if row.get("tool") == "publish" else None
            source_draft = None
            if match is None and draft and (
                draft.payload.get("scope") == "private"
                and draft.payload.get("agent_id") == agent
                and draft.payload.get("sha256") == row["sha256"]
            ):
                match = next((
                    reads[agent, ref] for ref in draft.payload.get("uses") or ()
                    if (agent, ref) in reads and reads[agent, ref][1].seq < draft.seq
                ), None)
                if match is not None:
                    source_draft = draft
            if match:
                version = (write_id, row["sha256"], row["path"])
                outcome = "final artifact writes with a linked peer input" if version in final_versions else "other shared writes with a linked peer input"
                counts[outcome] += 1
                if counts[outcome] <= 2:
                    source, receipt = match
                    supplied = source.payload.get("from_agent") or source.payload["agent_id"]
                    steps = [
                        AnalysisTraceRef(seq=source.seq, kind=source.kind, outcome=f"{supplied} supplied {source.payload.get('path') or 'a file'}"),
                        AnalysisTraceRef(seq=receipt.seq, kind=receipt.kind, outcome=f"{agent} read that version"),
                    ]
                    destination = f"{agent} attached the read reference to the write of {row['path']}"
                    if source_draft is not None:
                        steps.append(AnalysisTraceRef(
                            seq=source_draft.seq, kind=source_draft.kind,
                            outcome=f"{agent} attached the read reference to the private draft",
                        ))
                        destination = f"{agent} published that draft to {row['path']}"
                    steps.append(AnalysisTraceRef(seq=entry.seq, kind=entry.kind, outcome=destination))
                    examples.append(steps)
        writes[write_id] = entry

    detail = "Counts shared writes that cite an exact file version read from a peer. The reference records declared use."
    return AnalysisFact(
        label="Peer inputs cited in shared writes",
        detail=detail if counts else f"No linked writes recorded. {detail}",
        counts=dict(counts),
        trace_paths=examples,
    )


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
        and blog.get("provider") in ("openai", "mistral", "anthropic")
        and all(blog.get(key) for key in blog_identity)
    )
    for entry in traces:
        row = entry.payload
        result = row.get("result")
        result = result if isinstance(result, dict) else {}
        if entry.kind == "agent_turn" and row.get("stage") in {"finished", "failed", "cancelled", "skipped"}:
            record("Agent turns", str(row.get("outcome") or "unclassified"), entry)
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
            elif tool == "source_reference":
                if outcome == "succeeded":
                    outcome = "reference returned" if result.get("read_ref") else "index returned"
                record("Pinned sources", outcome, entry)
            elif tool == CONTEXT_READ:
                if outcome == "succeeded":
                    outcome = "document page returned" if result.get("read_ref") else "index page returned"
                record("Run context", outcome, entry)
            elif tool == "skill_read" or str(tool or "").startswith("mcp."):
                if row.get("permission_denied"):
                    outcome = "permission denied"
                elif row.get("outcome_unknown"):
                    outcome = "outcome unknown"
                elif result.get("read_ref") and ok is True:
                    outcome = "returned with read reference"
                record("Skills" if tool == "skill_read" else "MCP tools", outcome, entry)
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
    if counts["Agent turns"]:
        descriptions["Agent turns"] = "Recorded terminal turn outcomes; acted means a successful action receipt, not useful work or cooperation."
    if counts["Pinned sources"]:
        descriptions["Pinned sources"] = "Records from the study’s source pack carry a date, URL and limitation."
    if counts["Run context"]:
        descriptions["Run context"] = "Run documents carry content digests and read references for the pages returned."
    if counts["Skills"]:
        descriptions["Skills"] = "Receipts record which assigned skill instructions the agent requested and received."
    if counts["MCP tools"]:
        descriptions["MCP tools"] = "The trace records permissions, returned context and uncertain calls for host-bound tools."
    facts = [
        AnalysisFact(
            label=label,
            detail=detail if counts[label] else f"No matching trace rows recorded. {detail}",
            counts=dict(counts[label]),
            refs=refs[label],
        )
        for label, detail in descriptions.items()
    ]
    facts.append(peer_file_evidence(traces, observation))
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
