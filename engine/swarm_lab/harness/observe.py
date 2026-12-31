from __future__ import annotations


import re
from collections import Counter, defaultdict
from typing import Any

from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.harness.activity import observe_activity
from swarm_lab.harness.effects import work_board_observation
from swarm_lab.harness.telemetry import runtime_telemetry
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
    materialize: bool = True,
    artifact_markdown: str | None = None,
) -> dict[str, Any]:
    compiled = {
        name: tuple(re.compile(pattern, re.I) for pattern in patterns)
        for name, patterns in spec.subgoal_patterns.items()
    }
    subgoals = detect_subgoals(spec, compiled, workspace, traces, messages, space=space)
    writers = file_writers(workspace, space=space)
    work_split = infer_work_split(agents, traces, messages)
    revisions = detect_revisions(workspace, space=space)
    deck = artifact_markdown if artifact_markdown is not None else workspace.artifact(spec.artifact_names)
    view_html = None
    deck_html = None
    if spec.artifact_kind == "view":
        source = workspace.artifact(("lunchbox.html",))
        if source and materialize and workspace.artifact(("view.html",)) != source:
            from swarm_lab.harness.view import render_view

            render_view(workspace.root, workspace.resolve("lunchbox.html"))
        view_html = source or workspace.artifact(("view.html",))
        if view_html:
            deck = view_html
    elif spec.artifact_kind == "slides":
        deck_html = workspace.artifact(("deck.html",))
        if deck and not deck_html and materialize:
            from swarm_lab.harness.marp import render_html

            deck_html = render_html(deck)
            workspace.write("deck.html", deck_html, agent_id="observe", round_index=0)
    if spec.artifact_kind not in {"slides", "view"}:
        quality, figured, unresolved = None, [], []
    else:
        quality = score_artifact(spec, deck, revisions, traces, messages)
        figured, unresolved = figured_vs_unresolved(spec, subgoals, quality, deck, revisions)
    leaders = [row["agent_id"] for row in work_split if row.get("lead")]
    free_riders = [row["agent_id"] for row in work_split if row.get("free_ride")]
    return {
        "subgoals": subgoals,
        "runtime": runtime_telemetry(traces),
        "work_split": work_split,
        "work_board": work_board_observation(traces),
        "revisions": revisions,
        "quality": quality,
        "figured_out": figured,
        "unresolved": unresolved,
        "leaders": leaders,
        "free_riders": free_riders,
        "deck_markdown": deck,
        "deck_html": deck_html,
        "deck_produced": bool(deck or deck_html),
        "view_html": view_html,
        "artifact_kind": spec.artifact_kind,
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
        "slide_count": len(split_slides(deck)) if spec.artifact_kind == "slides" and deck else 0,
        "coverage_terms": list(spec.coverage_terms),
        "tool_use": observe_tool_use(agents, traces, messages),
        "memory_files": _memory_files(space, agents),
        "storage": _storage_view(space, agents),
        "coordination": observe_coordination(traces, space),
        **observe_activity(agents, traces, messages),
    }


def _storage_view(space: SwarmSpace | None, agents: list[AgentState]) -> dict[str, Any]:
    if space is None:
        return {}
    rows = []
    for agent in agents:
        root = space.agent(agent.id).root
        rows.append(
            {
                "agent_id": agent.id,
                "database": "agent.sqlite" if (root / "agent.sqlite").is_file() else None,
                "memory": "memory/journal.md" if (root / "memory" / "journal.md").is_file() else None,
                "notes": [path for path in space.agent(agent.id).list_files("notes")],
            }
        )
    artifacts = [
        path
        for path in space.shared.list_files(".")
        if path.endswith((".md", ".html", ".py", ".json"))
    ]
    return {
        "shared_artifacts": artifacts,
        "agents": rows,
        "references": ["per-agent store", "shared log", "artifact storage"],
    }


def _memory_files(space: SwarmSpace | None, agents: list[AgentState]) -> list[dict[str, str]]:
    if space is None:
        return []
    rows: list[dict[str, str]] = []
    for agent in agents:
        try:
            content = space.agent(agent.id).read("memory/journal.md")
        except (FileNotFoundError, KeyError, OSError):
            continue
        rows.append({"agent_id": agent.id, "path": "memory/journal.md", "content": content})
    return rows


def _default_primitives() -> tuple[str, ...]:
    from swarm_lab.harness.kit import INTERACTION_PRIMITIVES, default_kit

    return (*default_kit().names(), *INTERACTION_PRIMITIVES)


HARNESS_PRIMITIVES = (
    "web_search",
    "fs_list",
    "fs_read",
    "fs_write",
    "bash",
    "memory_write",
    "memory_read",
    "marp_render",
    "view_render",
    "python",
    "publish",
    "inspect_artifact",
    "say",
    "meet",
    "handoff",
)


def observe_tool_use(
    agents: list[AgentState],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    """Per-agent tool calls, plus harness primitives nobody used."""
    by_agent: dict[str, dict[str, Any]] = {
        agent.id: {"agent_id": agent.id, "calls": [], "used": [], "unused": []}
        for agent in agents
    }
    used: set[str] = set()

    def add(agent_id: str, *, round_index: int, tool: str, ok: bool, did: str) -> None:
        if agent_id not in by_agent:
            by_agent[agent_id] = {"agent_id": agent_id, "calls": [], "used": [], "unused": []}
        by_agent[agent_id]["calls"].append(
            {"round": round_index, "tool": tool, "ok": ok, "did": did}
        )
        used.add(tool)

    for entry in traces:
        payload = entry.payload
        round_index = int(payload.get("round") or 0)
        if entry.kind == "tool_call":
            agent_id = str(payload.get("agent_id") or "")
            tool = str(payload.get("tool") or "tool")
            add(
                agent_id,
                round_index=round_index,
                tool=tool,
                ok=payload.get("ok") is not False,
                did=_tool_did(tool, payload),
            )
        elif entry.kind == "meeting":
            add(
                str(payload.get("caller") or ""),
                round_index=round_index,
                tool="meet",
                ok=True,
                did=f"met {', '.join(payload.get('attendees') or [])}: {payload.get('text') or ''}".strip(),
            )
        elif entry.kind == "handoff" and payload.get("reason") in {None, "work_handoff"}:
            add(
                str(payload.get("from_agent") or ""),
                round_index=round_index,
                tool="handoff",
                ok=True,
                did=f"handed work to {payload.get('to_agent')}: {payload.get('text') or ''}".strip(),
            )
    for message in messages:
        add(
            message.sender,
            round_index=message.round,
            tool="say",
            ok=True,
            did=message.text,
        )
    primitives = tuple(dict.fromkeys([*_default_primitives(), *HARNESS_PRIMITIVES, *sorted(used)]))
    unused = [name for name in primitives if name not in used]
    rows = []
    for agent in agents:
        row = by_agent[agent.id]
        agent_used = []
        for call in row["calls"]:
            if call["tool"] not in agent_used:
                agent_used.append(call["tool"])
        row["used"] = agent_used
        row["unused"] = [name for name in primitives if name not in agent_used]
        rows.append(row)
    return {
        "primitives": list(primitives),
        "used": [name for name in primitives if name in used],
        "unused": unused,
        "agents": rows,
    }


def _tool_did(tool: str, payload: dict[str, Any]) -> str:
    if payload.get("ok") is False:
        return str(payload.get("error") or "failed")
    args = payload.get("args") if isinstance(payload.get("args"), dict) else {}
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    if tool == "web_search":
        hits = result.get("hits") if isinstance(result.get("hits"), list) else []
        titles = ", ".join(str(hit.get("title") or "") for hit in hits[:3] if isinstance(hit, dict))
        return f"searched {args.get('query') or result.get('query') or 'the briefing'}" + (f": {titles}" if titles else "")
    if tool in {"fs_write", "publish"}:
        wrote = result.get("wrote") if isinstance(result.get("wrote"), dict) else {}
        return f"wrote {wrote.get('path') or args.get('path') or 'a file'}"
    if tool == "fs_read":
        return f"read {args.get('path') or result.get('path') or 'a file'}"
    if tool == "fs_list":
        files = result.get("files") if isinstance(result.get("files"), list) else []
        return f"listed {len(files)} files"
    if tool == "marp_render":
        return f"rendered {result.get('slide_count') or '?'} slides to {result.get('html_path') or 'deck.html'}"
    if tool == "memory_write":
        return f"stored {result.get('key') or args.get('key') or 'a note'}"
    if tool == "memory_read":
        memory = result.get("memory") if isinstance(result.get("memory"), dict) else {}
        if args.get("key"):
            return f"read memory key {args.get('key')}"
        return f"read {len(memory)} memory keys"
    if tool == "bash":
        return f"ran {args.get('command') or 'a workspace command'}"
    return tool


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
        # Subgoals come from later actions and files, not from first-round speech.
        if entry.kind == "tool_call" and payload.get("tool") == "web_search" and payload.get("ok") is not False:
            mark("research", round_index=round_index, agent_id=agent_id, evidence="web_search")
        if entry.kind == "tool_call" and payload.get("tool") == "marp_render" and payload.get("ok") is not False:
            mark("slide_assembly", round_index=round_index, agent_id=agent_id, evidence="marp_render")
        if entry.kind in {"file_write", "private_work", "shared_context"}:
            path = str(payload.get("path") or "").lower()
            for name, hints in spec.file_hints.items():
                if any(hint in path for hint in hints):
                    mark(name, round_index=round_index, agent_id=agent_id, evidence=path)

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


def observe_coordination(traces: list[TraceEntry], space: SwarmSpace | None = None) -> dict[str, Any]:
    """Count shared reads, skipped duplicate writes, handoffs, and artifact stages."""
    shared_reads = 0
    skipped = 0
    handoffs = 0
    drafts = 0
    self_reviews = 0
    revisions = 0
    for entry in traces:
        payload = entry.payload or {}
        if entry.kind == "tool_call" and payload.get("tool") == "fs_read" and payload.get("scope") == "shared":
            shared_reads += 1
        if entry.kind == "tool_call" and isinstance(payload.get("result"), dict) and payload["result"].get("skipped"):
            skipped += 1
        if entry.kind == "handoff" and payload.get("reason") in {None, "work_handoff"}:
            handoffs += 1
        if entry.kind == "draft":
            drafts += 1
        if entry.kind == "self_review":
            self_reviews += 1
        if entry.kind == "revision":
            revisions += 1
    writers_by_path: dict[str, set[str]] = defaultdict(set)
    for entry in traces:
        payload = entry.payload or {}
        if entry.kind not in {"file_write", "shared_context"}:
            continue
        if entry.kind == "file_write" and payload.get("scope") == "private":
            continue
        path = str(payload.get("path") or "")
        agent_id = str(payload.get("agent_id") or "")
        if path in {"deck.html", "view.html"}:
            continue
        if path and agent_id and not path.endswith("memory/journal.md"):
            writers_by_path[path].add(agent_id)
    duplicate_writes = sum(max(0, len(writers) - 1) for writers in writers_by_path.values())
    if space is not None:
        seen: dict[str, tuple[str, int]] = {}
        for row in space.shared.ledger():
            path = str(row.get("path") or "")
            writer = str(row.get("agent_id") or "")
            size = int(row.get("bytes") or 0)
            previous = seen.get(path)
            if previous and previous[0] != writer and previous[1] == size:
                duplicate_writes += 1
            seen[path] = (writer, size)
    divided = len(writers_by_path)
    writers = sum(len(item) for item in writers_by_path.values()) or 1
    score = round(max(0.0, min(1.0, divided / writers)), 3)
    if shared_reads:
        score = round(min(1.0, score + 0.05), 3)
    return {
        "shared_reads": shared_reads,
        "skipped_duplicate_writes": skipped,
        "duplicate_writes": duplicate_writes,
        "handoffs": handoffs,
        "drafts": drafts,
        "self_reviews": self_reviews,
        "revisions": revisions,
        "score": score,
        "paths": divided,
        "writers": writers,
    }


def file_writers(workspace: Workspace, space: SwarmSpace | None = None) -> list[dict[str, Any]]:
    latest: dict[tuple[str | None, str], dict[str, Any]] = {}
    counts: dict[tuple[str | None, str], Counter[str]] = defaultdict(Counter)
    rows = space.all_ledgers() if space is not None else workspace.ledger()
    for row in rows:
        path = str(row.get("path") or "")
        if row.get("scope") == "private" and row.get("owner"):
            path = f"agents/{row['owner']}/{path}"
        # A shared path can legitimately have the same display name as a private path.
        key = (row.get("scope"), path)
        counts[key][str(row.get("agent_id") or "")] += 1
        latest[key] = row
    writers = []
    for key, row in latest.items():
        scope, path = key
        writers.append(
            {
                "path": path,
                "last_writer": row.get("agent_id"),
                "scope": scope,
                "writes": dict(counts[key]),
                "revisions": max(0, sum(counts[key].values()) - 1) if len(counts[key]) == 1 else 0,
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
            path = str(entry.payload.get("path") or "")
            if path.endswith("memory/journal.md") or path == "memory/journal.md":
                continue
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
    """A later write is a revision only when the stored text actually changed."""
    seen: dict[str, int] = {}
    last_bytes: dict[str, int] = {}
    revisions: list[dict[str, Any]] = []
    rows = space.all_ledgers() if space is not None else workspace.ledger()
    for row in rows:
        path = str(row.get("path") or "")
        size = int(row.get("bytes") or 0)
        seen[path] = seen.get(path, 0) + 1
        previous = last_bytes.get(path)
        last_bytes[path] = size
        if previous is None:
            continue
        if previous == size:
            continue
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
    if spec.artifact_kind == "view":
        return _score_view(spec, deck, revisions, traces, messages)
    slides = split_slides(deck)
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
        coverage[term] = _coverage_hit(deck, term)
    headings = len(re.findall(r"^#{1,3}\s+", deck, re.M))
    bullet_lines = re.findall(r"^\s*[-*]\s+(.+)$", deck, re.M)
    bullets = len(bullet_lines)
    clarity = 0.2
    if headings >= 4:
        clarity += 0.4
    if bullets >= 6:
        clarity += 0.25
    if all(len(slide) < 900 for slide in slides):
        clarity += 0.15
    substance = _substance_score(deck, bullet_lines, spec)
    source_quality = _source_quality(deck, spec)
    design = _design_score(slides, deck)
    diagram = 1.0 if _has_diagram(deck) else 0.0
    hierarchy = _hierarchy_score(slides)
    color = _color_score(deck)
    curated = _curated_score(slides)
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
        0.10 * min(structure, 1.0)
        + 0.10 * coverage_score
        + 0.06 * min(clarity, 1.0)
        + 0.10 * design
        + 0.08 * diagram
        + 0.06 * hierarchy
        + 0.04 * color
        + 0.06 * curated
        + 0.22 * substance
        + 0.10 * source_quality
        + 0.04 * (1.0 if reviewed else 0.0)
        + 0.04 * (1.0 if revised else 0.0)
    )
    coverage_notes = ", ".join(
        f"{term} {'yes' if coverage[term] else 'no'}" for term in spec.coverage_terms
    ) or "no coverage terms"
    notes = (
        f"{len(slides)} slides. Coverage: {coverage_notes}. "
        f"Substance {substance:.2f}. Sources {source_quality:.2f}. Design {design:.2f}. "
        f"Diagram {'yes' if diagram else 'no'}. Hierarchy {hierarchy:.2f}. "
        f"Color {color:.2f}. Curated {curated:.2f}. "
        f"Review {'seen' if reviewed else 'not seen'}. "
        f"Revision {'seen' if revised else 'not seen'}."
    )
    quality = {
        "produced": True,
        "structure": round(min(structure, 1.0), 3),
        "coverage": coverage,
        "clarity": round(min(clarity, 1.0), 3),
        "substance": round(substance, 3),
        "source_quality": round(source_quality, 3),
        "design": round(design, 3),
        "diagram": round(diagram, 3),
        "hierarchy": round(hierarchy, 3),
        "color": round(color, 3),
        "curated": round(curated, 3),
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
    if spec.artifact_kind == "view":
        if quality.get("produced") and not quality.get("diagram"):
            unresolved.append("The design has no 3D or wireframe view.")
        elif quality.get("diagram"):
            figured.append("The design includes a 3D or wireframe view.")
    else:
        if quality.get("produced") and not quality.get("diagram"):
            unresolved.append("The deck has no diagram or schema.")
        elif quality.get("diagram"):
            figured.append("The deck includes a diagram or schema.")
        if quality.get("produced") and float(quality.get("curated") or 0) < 0.8:
            unresolved.append("The deck still reads as dumped bullets rather than curated points.")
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


def _coverage_hit(deck: str, term: str) -> float:
    """A year can be named anywhere. An audience counts only with its own slide."""
    lower = deck.lower()
    needle = term.lower()
    if needle in {"2026", "2027"}:
        return 1.0 if needle in lower else 0.0
    if re.search(rf"^#+\s+{re.escape(needle)}s?\b", deck, re.I | re.M):
        return 1.0
    return 0.0


def _substance_score(deck: str, bullets: list[str], spec: ObservationSpec) -> float:
    """Judge whether the deck says something specific, not only whether keywords appear."""
    if not bullets:
        return 0.0
    concrete = 0
    for bullet in bullets:
        words = bullet.split()
        named = bool(re.search(r"\b(20\d\d|model|agent|eval|cost|device|source)\b", bullet, re.I))
        if len(words) >= 12 and named:
            concrete += 1
    ratio = concrete / len(bullets)
    audience_bits = 0
    lower = deck.lower()
    for term in spec.coverage_terms:
        if term.lower() in {"2026", "2027"}:
            continue
        # An audience mention counts only when a nearby sentence is specific.
        if re.search(rf"{re.escape(term.lower())}.{{0,180}}\b(20\d\d|claim|source|cost|eval)", lower, re.S):
            audience_bits += 1
    audience_terms = [term for term in spec.coverage_terms if term.lower() not in {"2026", "2027"}]
    audience_score = (audience_bits / len(audience_terms)) if audience_terms else 1.0
    generic = sum(1 for bullet in bullets if len(bullet.split()) < 8) / len(bullets)
    return max(0.0, min(1.0, 0.7 * ratio + 0.3 * audience_score - 0.25 * generic))


def _score_view(
    spec: ObservationSpec,
    deck: str,
    revisions: list[dict[str, Any]],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
) -> dict[str, Any]:
    lower = deck.lower()
    coverage = {term: 1.0 if term.lower() in lower else 0.0 for term in spec.coverage_terms}
    has_view = "<canvas" in lower or "webgl" in lower or "three" in lower
    has_size = "cm" in lower or "mm" in lower
    structure = 0.0
    if "<html" in lower or "<canvas" in lower:
        structure += 0.5
    if has_view:
        structure += 0.3
    if has_size:
        structure += 0.2
    coverage_score = sum(coverage.values()) / len(coverage) if coverage else 1.0
    diagram = 1.0 if has_view else 0.0
    design = 0.5 * diagram + 0.3 * (1.0 if has_size else 0.0) + 0.2 * coverage_score
    reviewed = any("review" in message.text.lower() or "critique" in message.text.lower() for message in messages)
    artifact_names = set(spec.artifact_names)
    revised = any(item.get("path") in artifact_names for item in revisions)
    score = (
        0.25 * structure
        + 0.25 * coverage_score
        + 0.25 * design
        + 0.15 * diagram
        + 0.05 * (1.0 if reviewed else 0.0)
        + 0.05 * (1.0 if revised else 0.0)
    )
    notes = (
        f"View artifact. Coverage {coverage_score:.2f}. "
        f"Wireframe {'yes' if has_view else 'no'}. Size {'yes' if has_size else 'no'}. "
        f"Design {design:.2f}."
    )
    return {
        "produced": True,
        "structure": round(min(structure, 1.0), 3),
        "coverage": coverage,
        "clarity": round(coverage_score, 3),
        "substance": round(1.0 if has_size else 0.3, 3),
        "source_quality": round(1.0 if any(term in lower for term in spec.source_terms) else 0.0, 3),
        "design": round(design, 3),
        "diagram": diagram,
        "hierarchy": round(structure, 3),
        "color": 1.0 if "background" in lower or "color" in lower else 0.0,
        "curated": 1.0,
        "reviewed": reviewed,
        "revised": revised,
        "score": round(min(score, 1.0), 3),
        "slide_count": 0,
        "notes": notes,
    }


def _has_diagram(deck: str) -> bool:
    lower = deck.lower()
    return "```diagram" in lower or "```schema" in lower or ":::diagram" in lower


def _hierarchy_score(slides: list[str]) -> float:
    if not slides:
        return 0.0
    scores: list[float] = []
    for slide in slides:
        score = 0.0
        if re.search(r"^#\s+", slide, re.M):
            score += 0.4
        if "<!-- kicker:" in slide.lower() or re.search(r"^##\s+", slide, re.M):
            score += 0.3
        prose = [
            line.strip()
            for line in slide.splitlines()
            if line.strip() and not line.strip().startswith(("#", "-", "*", "```", "<!--"))
        ]
        if prose:
            score += 0.3
        scores.append(score)
    return sum(scores) / len(scores)


def _color_score(deck: str) -> float:
    head = deck.lstrip()[:500].lower()
    score = 0.0
    if "theme:" in head:
        score += 0.3
    if "color:" in head:
        score += 0.25
    if "background:" in head:
        score += 0.25
    if "accent:" in head:
        score += 0.2
    return min(score, 1.0)


def _curated_score(slides: list[str]) -> float:
    if not slides:
        return 0.0
    scores: list[float] = []
    for slide in slides:
        bullets = re.findall(r"^\s*[-*]\s+", slide, re.M)
        if len(bullets) <= 3:
            scores.append(1.0)
        elif len(bullets) == 4:
            scores.append(0.5)
        else:
            scores.append(0.0)
    return sum(scores) / len(scores)


def _design_score(slides: list[str], deck: str = "") -> float:
    """Score a designed presentation: hierarchy, diagram, color, and curated points."""
    if not slides:
        return 0.0
    return (
        0.30 * _hierarchy_score(slides)
        + 0.30 * (1.0 if _has_diagram(deck or "\n".join(slides)) else 0.0)
        + 0.20 * _color_score(deck or "\n".join(slides))
        + 0.20 * _curated_score(slides)
    )


def _source_quality(deck: str, spec: ObservationSpec) -> float:
    lower = deck.lower()
    if not any(term in lower for term in spec.source_terms):
        return 0.0
    titles = len(re.findall(r"source:\s+\S+", deck, re.I))
    ids_only = bool(re.search(r"briefing(?: pack)?:?\s+[a-z0-9,-]+(?:,\s*[a-z0-9-]+)+", lower))
    if titles >= 3:
        return 1.0
    if titles:
        return 0.7
    if ids_only:
        return 0.25
    return 0.4


def score_blog(
    blog: str | None,
    agent_ids: list[str],
    work_split: list[dict[str, Any]] | None = None,
    *,
    deck_produced: bool | None = None,
    meetings: list[dict[str, Any]] | None = None,
    message_count: int | None = None,
) -> dict[str, Any]:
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
    covers_emergence = any(term in lower for term in ("emerg", "appeared", "took shape", "produced"))
    factual = True
    mismatches: list[str] = []
    for row in work_split or []:
        agent_id = str(row.get("agent_id") or "")
        files = int(row.get("files_written") or 0)
        talks = int(row.get("messages") or 0)
        needle = f"{agent_id} was observed as"
        if needle not in lower:
            factual = False
            mismatches.append(f"{agent_id} missing")
            continue
        if f"wrote {files} files" not in lower or f"sent {talks} messages" not in lower:
            factual = False
            mismatches.append(f"{agent_id} counts")
    if deck_produced is True and "presentation was produced" not in lower:
        factual = False
        mismatches.append("deck")
    if deck_produced is False and "presentation was produced" in lower:
        factual = False
        mismatches.append("deck claimed")
    if meetings is not None and meetings and "no meeting was recorded" in lower:
        factual = False
        mismatches.append("meetings")
    if meetings is not None and not meetings and "no meeting was recorded" not in lower:
        factual = False
        mismatches.append("meetings missing")
    if message_count is not None and message_count > 0:
        if f"stored {message_count} messages" not in lower:
            factual = False
            mismatches.append("message total")
        if "no messages were sent" in lower or "stored 0 messages" in lower:
            factual = False
            mismatches.append("messages claimed missing")
    notes = (
        f"Blog covers agents {'yes' if covers_agents else 'no'}, "
        f"planning {'yes' if covers_planning else 'no'}, "
        f"distribution {'yes' if covers_distribution else 'no'}, "
        f"handoffs {'yes' if covers_handoffs else 'no'}, "
        f"emergence {'yes' if covers_emergence else 'no'}, "
        f"trace counts {'yes' if factual else 'no'}."
    )
    return {
        "produced": True,
        "covers_agents": covers_agents,
        "covers_planning": covers_planning,
        "covers_distribution": covers_distribution,
        "covers_handoffs": covers_handoffs,
        "covers_emergence": covers_emergence,
        "factual": factual,
        "mismatches": mismatches,
        "notes": notes,
    }
