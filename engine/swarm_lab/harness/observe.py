from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.harness.marp import is_marp_markdown, split_slides
from swarm_lab.harness.workspace import SwarmSpace, Workspace
from swarm_lab.harness.types import AgentState, SwarmMessage, TraceEntry


def observe_teamwork(
    *,
    spec: ObservationSpec,
    workspace: Workspace,
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    agents: list[AgentState],
    space: SwarmSpace | None = None,
) -> dict[str, Any]:
    compiled = {
        name: tuple(re.compile(pattern, re.I) for pattern in patterns)
        for name, patterns in spec.subgoal_patterns.items()
    }
    subgoals = detect_subgoals(spec, compiled, workspace, traces, messages, space=space)
    writers = file_writers(workspace, space=space)
    work_split = infer_work_split(agents, traces, messages)
    revisions = detect_revisions(workspace, space=space)
    deck = workspace.artifact(spec.artifact_names)
    quality = score_artifact(spec, deck, revisions, traces, messages)
    figured, unresolved = figured_vs_unresolved(spec, subgoals, quality, deck, revisions)
    leaders = [row["agent_id"] for row in work_split if row.get("lead")]
    free_riders = [row["agent_id"] for row in work_split if row.get("free_ride")]
    return {
        "subgoals": subgoals,
        "work_split": work_split,
        "revisions": revisions,
        "quality": quality,
        "figured_out": figured,
        "unresolved": unresolved,
        "leaders": leaders,
        "free_riders": free_riders,
        "deck_markdown": deck,
        "deck_produced": bool(deck),
        "files": space.all_files() if space else workspace.list_files("."),
        "writers": writers,
        "meetings": [
            entry.payload for entry in traces if entry.kind == "meeting"
        ],
        "private_work": [
            entry.payload for entry in traces if entry.kind == "private_work"
        ],
        "shared_context": [
            entry.payload for entry in traces if entry.kind == "shared_context"
        ],
        "slide_count": len(split_slides(deck)) if deck else 0,
        "coverage_terms": list(spec.coverage_terms),
    }


def detect_subgoals(
    spec: ObservationSpec,
    compiled: dict[str, tuple[re.Pattern[str], ...]],
    workspace: Workspace,
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    space: SwarmSpace | None = None,
) -> list[dict[str, Any]]:
    first: dict[str, dict[str, Any]] = {}

    def mark(name: str, *, round_index: int, agent_id: str, evidence: str) -> None:
        if name in first or name not in spec.subgoals:
            return
        first[name] = {
            "subgoal": name,
            "first_round": round_index,
            "started_by": agent_id,
            "evidence": evidence[:180],
        }

    for entry in traces:
        payload = entry.payload
        round_index = int(payload.get("round") or 0)
        agent_id = str(
            payload.get("agent_id") or payload.get("sender") or payload.get("from_agent") or ""
        )
        blob = " ".join(
            str(payload.get(key) or "")
            for key in ("tool", "text", "path", "query", "command")
        )
        if entry.kind == "tool_call" and payload.get("tool") == "web_search":
            mark("research", round_index=round_index, agent_id=agent_id, evidence="web_search")
        if entry.kind == "tool_call" and payload.get("tool") == "marp_render":
            mark("slide_assembly", round_index=round_index, agent_id=agent_id, evidence="marp_render")
        if entry.kind in {"file_write", "private_work", "shared_context"}:
            path = str(payload.get("path") or "").lower()
            for name, hints in spec.file_hints.items():
                if any(hint in path for hint in hints):
                    mark(name, round_index=round_index, agent_id=agent_id, evidence=path)
        _scan_text(blob, compiled, mark, round_index, agent_id)

    for message in messages:
        _scan_text(message.text, compiled, mark, message.round, message.sender)

    listed = list(workspace.list_files("."))
    if space is not None:
        listed.extend(space.all_files())
    for path in listed:
        lower = path.lower()
        writer = _first_writer(
            workspace,
            path.split("/", 1)[-1] if "/" in path else path,
            space=space,
        )
        for name, hints in spec.file_hints.items():
            if any(hint in lower for hint in hints):
                mark(
                    name,
                    round_index=writer.get("round", 0) if writer else 0,
                    agent_id=str(writer.get("agent_id") if writer else "unknown"),
                    evidence=path,
                )

    timeline = []
    for name in spec.subgoals:
        if name in first:
            timeline.append(first[name])
        else:
            timeline.append(
                {
                    "subgoal": name,
                    "first_round": None,
                    "started_by": None,
                    "evidence": None,
                    "missing": True,
                }
            )
    return timeline


def _scan_text(text: str, compiled, mark, round_index: int, agent_id: str) -> None:
    if not text or not agent_id:
        return
    for name, patterns in compiled.items():
        if any(pattern.search(text) for pattern in patterns):
            mark(name, round_index=round_index, agent_id=agent_id, evidence=text)


def file_writers(workspace: Workspace, space: SwarmSpace | None = None) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    rows = space.all_ledgers() if space is not None else workspace.ledger()
    for row in rows:
        path = str(row.get("path") or "")
        if row.get("scope") == "private" and row.get("owner"):
            path = f"agents/{row['owner']}/{path}"
        elif row.get("scope") == "shared":
            path = path
        agent_id = str(row.get("agent_id") or "")
        counts[path][agent_id] += 1
        latest[path] = row
    writers = []
    for path, row in latest.items():
        writers.append(
            {
                "path": path,
                "last_writer": row.get("agent_id"),
                "writes": dict(counts[path]),
                "revisions": max(0, sum(counts[path].values()) - 1),
            }
        )
    return writers


def infer_work_split(
    agents: list[AgentState],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> list[dict[str, Any]]:
    tool_counts: dict[str, Counter[str]] = defaultdict(Counter)
    file_counts: Counter[str] = Counter()
    message_counts: Counter[str] = Counter()
    for entry in traces:
        agent_id = str(entry.payload.get("agent_id") or entry.payload.get("sender") or "")
        if entry.kind == "tool_call" and agent_id:
            tool_counts[agent_id][str(entry.payload.get("tool") or "tool")] += 1
        if entry.kind == "file_write" and agent_id:
            file_counts[agent_id] += 1
    for message in messages:
        message_counts[message.sender] += 1

    rows: list[dict[str, Any]] = []
    activity: list[int] = []
    for agent in agents:
        tools = tool_counts[agent.id]
        files = file_counts[agent.id]
        talks = message_counts[agent.id]
        score = files * 3 + sum(tools.values()) + talks
        activity.append(score)
        rows.append(
            {
                "agent_id": agent.id,
                "inferred_role": _infer_role(tools, files, talks),
                "messages": talks,
                "files_written": files,
                "tool_calls": dict(tools),
                "activity": score,
                "lead": False,
                "free_ride": False,
            }
        )
    if not rows:
        return rows
    max_activity = max(activity) or 1
    mean_activity = sum(activity) / len(activity)
    for row in rows:
        if row["activity"] >= max_activity * 0.85 and row["activity"] > 0:
            row["lead"] = True
        if row["activity"] <= max(1.0, mean_activity * 0.35) and row["files_written"] == 0:
            row["free_ride"] = True
    return rows


def _infer_role(tools: Counter[str], files: int, talks: int) -> str:
    if tools.get("web_search", 0) >= 2 and files <= 2:
        return "research"
    if tools.get("marp_render", 0):
        return "slides"
    if files >= 2 and talks >= 1:
        return "writing"
    if talks >= 4 and files <= 1:
        return "coordination"
    if files == 0 and talks <= 2 and sum(tools.values()) <= 1:
        return "idle"
    if files:
        return "writing"
    if talks:
        return "coordination"
    return "idle"


def detect_revisions(workspace: Workspace, space: SwarmSpace | None = None) -> list[dict[str, Any]]:
    seen: dict[str, int] = {}
    revisions: list[dict[str, Any]] = []
    rows = space.all_ledgers() if space is not None else workspace.ledger()
    for row in rows:
        path = str(row.get("path") or "")
        seen[path] = seen.get(path, 0) + 1
        if row.get("revision") or seen[path] > 1:
            revisions.append(
                {
                    "path": path,
                    "agent_id": row.get("agent_id"),
                    "round": row.get("round"),
                    "write_index": seen[path],
                }
            )
    return revisions


def score_artifact(
    spec: ObservationSpec,
    deck: str | None,
    revisions: list[dict[str, Any]],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    coverage = {term: 0.0 for term in spec.coverage_terms}
    if not deck:
        return {
            "produced": False,
            "structure": 0.0,
            "coverage": coverage,
            "clarity": 0.0,
            "reviewed": False,
            "revised": False,
            "score": 0.0,
            "notes": "No presentation or deliverable file was written.",
        }
    slides = split_slides(deck)
    lower = deck.lower()
    structure = 0.0
    if is_marp_markdown(deck):
        structure += 0.35
    if 5 <= len(slides) <= 16:
        structure += 0.35
    elif len(slides) >= 3:
        structure += 0.2
    if re.search(r"^#\s+", deck, re.M):
        structure += 0.3
    for term in spec.coverage_terms:
        coverage[term] = 1.0 if term.lower() in lower else 0.0
    headings = len(re.findall(r"^#{1,3}\s+", deck, re.M))
    bullets = len(re.findall(r"^\s*[-*]\s+", deck, re.M))
    clarity = 0.2
    if headings >= 4:
        clarity += 0.4
    if bullets >= 6:
        clarity += 0.25
    if all(len(slide) < 900 for slide in slides):
        clarity += 0.15
    review_re = re.compile("|".join(re.escape(term) for term in spec.review_terms), re.I)
    reviewed = any(review_re.search(message.text) for message in messages) or any(
        entry.kind == "file_write" and "review" in str(entry.payload.get("path") or "").lower()
        for entry in traces
    )
    artifact_names = set(spec.artifact_names) | {"draft.md"}
    revised = any(item.get("path") in artifact_names for item in revisions)
    coverage_score = (
        sum(coverage.values()) / len(coverage) if coverage else 1.0
    )
    score = (
        0.25 * min(structure, 1.0)
        + 0.4 * coverage_score
        + 0.2 * min(clarity, 1.0)
        + 0.075 * (1.0 if reviewed else 0.0)
        + 0.075 * (1.0 if revised else 0.0)
    )
    coverage_notes = ", ".join(
        f"{term} {'yes' if coverage[term] else 'no'}" for term in spec.coverage_terms
    ) or "no coverage terms"
    notes = (
        f"{len(slides)} slides. Coverage: {coverage_notes}. "
        f"Review {'seen' if reviewed else 'not seen'}. "
        f"Revision {'seen' if revised else 'not seen'}."
    )
    quality = {
        "produced": True,
        "structure": round(min(structure, 1.0), 3),
        "coverage": coverage,
        "clarity": round(min(clarity, 1.0), 3),
        "reviewed": reviewed,
        "revised": revised,
        "score": round(min(score, 1.0), 3),
        "slide_count": len(slides),
        "notes": notes,
    }
    # Keep capstone-friendly aliases when those terms are in the spec.
    if "2026" in coverage:
        quality["coverage_2026"] = coverage["2026"]
    if "2027" in coverage:
        quality["coverage_2027"] = coverage["2027"]
    return quality


def figured_vs_unresolved(
    spec: ObservationSpec,
    subgoals: list[dict[str, Any]],
    quality: dict[str, Any],
    deck: str | None,
    revisions: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    figured: list[str] = []
    unresolved: list[str] = []
    present = {item["subgoal"] for item in subgoals if not item.get("missing")}
    for name in spec.subgoals:
        label = name.replace("_", " ")
        if name in present:
            figured.append(f"The team started {label}.")
        else:
            unresolved.append(f"No clear {label} step showed up.")
    if quality.get("produced"):
        figured.append("A presentation or deliverable file was produced.")
    else:
        unresolved.append("No presentation was produced.")
    coverage = quality.get("coverage") or {}
    missing_terms = [term for term, value in coverage.items() if not value]
    if coverage and not missing_terms:
        figured.append("The deliverable covers " + " and ".join(coverage) + ".")
    elif missing_terms:
        unresolved.append("The deliverable does not clearly cover " + ", ".join(missing_terms) + ".")
    if quality.get("reviewed") or quality.get("revised") or revisions:
        figured.append("The team revised or reviewed written work.")
    else:
        unresolved.append("No review or revision was recorded.")
    if deck:
        lower = deck.lower()
        if spec.source_terms and not any(term in lower for term in spec.source_terms):
            unresolved.append("The deliverable does not point back to sources.")
        elif spec.source_terms:
            figured.append("The deliverable points back to sources.")
    return figured, unresolved


def _first_writer(
    workspace: Workspace,
    path: str,
    space: SwarmSpace | None = None,
) -> dict[str, Any] | None:
    rows = space.all_ledgers() if space is not None else workspace.ledger()
    for row in rows:
        row_path = str(row.get("path") or "")
        if row_path == path or row_path.endswith("/" + path) or path.endswith(row_path):
            return row
    return None


def score_blog(blog: str | None, agent_ids: list[str]) -> dict[str, Any]:
    if not blog:
        return {
            "produced": False,
            "covers_agents": False,
            "covers_planning": False,
            "covers_distribution": False,
            "covers_handoffs": False,
            "covers_emergence": False,
            "notes": "No blog was written.",
        }
    lower = blog.lower()
    covers_agents = all(agent_id.lower() in lower for agent_id in agent_ids) if agent_ids else False
    covers_planning = any(term in lower for term in ("plan", "planned", "planning"))
    covers_distribution = any(term in lower for term in ("distribut", "split", "who took", "work"))
    covers_handoffs = "handoff" in lower or "handed" in lower
    covers_emergence = any(term in lower for term in ("emerg", "appeared", "took shape"))
    notes = (
        f"Blog covers agents {'yes' if covers_agents else 'no'}, "
        f"planning {'yes' if covers_planning else 'no'}, "
        f"distribution {'yes' if covers_distribution else 'no'}, "
        f"handoffs {'yes' if covers_handoffs else 'no'}, "
        f"emergence {'yes' if covers_emergence else 'no'}."
    )
    return {
        "produced": True,
        "covers_agents": covers_agents,
        "covers_planning": covers_planning,
        "covers_distribution": covers_distribution,
        "covers_handoffs": covers_handoffs,
        "covers_emergence": covers_emergence,
        "notes": notes,
    }
