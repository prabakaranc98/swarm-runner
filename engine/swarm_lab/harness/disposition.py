from __future__ import annotations

import re
from typing import Any

from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage, TraceEntry

# Shared measures. Experiments may add cues; they do not replace these labels.
TASTE_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("concise", "Prefers short, concrete wording.", ("short", "concrete", "few words", "brief")),
    ("visual", "Notices layout, headings, and how a finished artifact reads.", ("layout", "heading", "visual", "design")),
    ("thorough", "Prefers complete notes over slogans.", ("complete", "thorough", "notes")),
    ("precise", "Cares about names, dates, and numbers.", ("precise", "years", "names", "numbers")),
    ("narrative", "Writes so a listener can follow.", ("narrative", "listener", "follow")),
    ("practical", "Moves to the next unfinished piece.", ("quickly", "unfinished", "useful action")),
)
JUDGMENT_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("skeptical", "Questions weak claims and asks for a source.", ("question", "source", "weak")),
    ("cautious", "Asks what is still unknown before writing more.", ("unknown", "before writing")),
    ("reviewing", "Looks for gaps, clarity, and revision.", ("review", "revise", "gap", "clarity")),
)
AGENCY_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("initiating", "Takes the next useful action without waiting.", ("quickly", "useful action", "next unfinished")),
    ("coordinating", "Invites others in and asks the team to divide the work.", ("invite", "coordinate", "divide")),
    ("responsive", "Uses the workspace and teammates when they are there.", ("workspace", "teammates", "leave behind")),
)

DEFAULT_LOW_AGENCY = (
    "still here",
    "watching",
    "stayed light",
    "if a gap",
)
SHIFT_DELTA = 0.4


def initial_disposition(
    *,
    agent: AgentState,
    config: RunConfig,
    system_prompt: str,
    spec: ObservationSpec | None = None,
) -> dict[str, Any]:
    taste = _match_rule(
        system_prompt,
        _rules(TASTE_RULES, spec.taste_cues if spec else ()),
        default=("open", "No strong style cue in the prompt.", 0.45),
    )
    judgment = _match_rule(
        system_prompt,
        _rules(JUDGMENT_RULES, spec.judgment_cues if spec else ()),
        default=("moderate", "The prompt does not push a strong evaluative stance.", 0.45),
    )
    agency_default = (
        ("coordinating", "The prompt asks the team to coordinate, without assigning a job.", 0.62)
        if config.prompt_condition == "explicit"
        else ("responsive", "The prompt hints that the workspace and teammates are available.", 0.48)
    )
    agency = _match_rule(
        system_prompt,
        _rules(AGENCY_RULES, spec.agency_cues if spec else ()),
        default=agency_default,
    )
    return {
        "agent_id": agent.id,
        "taste": taste,
        "judgment": judgment,
        "agency": agency,
        "source": "system_prompt",
        "prompt_excerpt": _excerpt(system_prompt),
        "prompt_condition": config.prompt_condition,
    }


def observe_dispositions(
    *,
    agents: list[AgentState],
    config: RunConfig,
    prompts: dict[str, str],
    traces: list[TraceEntry],
    messages: list[SwarmMessage],
    initial: list[dict[str, Any]] | None = None,
    spec: ObservationSpec | None = None,
) -> dict[str, Any]:
    start = {row["agent_id"]: row for row in (initial or [])}
    timelines: list[dict[str, Any]] = []
    shifts: list[dict[str, Any]] = []
    stayed: list[str] = []
    shifted: list[str] = []

    events_by_agent: dict[str, list[dict[str, Any]]] = {agent.id: [] for agent in agents}
    for entry in traces:
        agent_id = str(entry.payload.get("agent_id") or entry.payload.get("sender") or "")
        if agent_id in events_by_agent:
            events_by_agent[agent_id].append(
                {
                    "round": int(entry.payload.get("round") or 0),
                    "kind": entry.kind,
                    "payload": entry.payload,
                }
            )
        if entry.kind == "interaction":
            recipient = str(entry.payload.get("recipient") or "")
            if recipient in events_by_agent:
                events_by_agent[recipient].append(
                    {
                        "round": int(entry.payload.get("round") or 0),
                        "kind": "heard",
                        "payload": entry.payload,
                    }
                )
    for message in messages:
        if message.sender in events_by_agent:
            events_by_agent[message.sender].append(
                {
                    "round": message.round,
                    "kind": "message",
                    "payload": {"text": message.text, "sender": message.sender},
                }
            )

    for agent in agents:
        prompt = prompts.get(agent.id) or ""
        origin = start.get(agent.id) or initial_disposition(
            agent=agent, config=config, system_prompt=prompt, spec=spec
        )
        current = {
            "taste": dict(origin["taste"]),
            "judgment": dict(origin["judgment"]),
            "agency": dict(origin["agency"]),
        }
        timeline = [
            {
                "round": 0,
                "cause": "system_prompt",
                "trigger": "initial",
                "taste": dict(current["taste"]),
                "judgment": dict(current["judgment"]),
                "agency": dict(current["agency"]),
                "note": "Set by the initial system prompt.",
            }
        ]
        agent_shifted = False
        seen_keys: set[tuple[int, str, str]] = set()
        for event in sorted(events_by_agent.get(agent.id, []), key=lambda item: int(item.get("round") or 0)):
            update = _apply_event(current, event, spec)
            if update is None:
                continue
            key = (int(event.get("round") or 0), str(event.get("kind")), update["cause"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            changed = _changed(timeline[-1], current)
            if not changed:
                continue
            step = {
                "round": int(event.get("round") or 0),
                "cause": update["cause"],
                "trigger": update["trigger"],
                "from_agent": update.get("from_agent"),
                "taste": dict(current["taste"]),
                "judgment": dict(current["judgment"]),
                "agency": dict(current["agency"]),
                "note": update["note"],
            }
            timeline.append(step)
            if _shifted(origin, current):
                shifts.append(
                    {
                        "agent_id": agent.id,
                        "round": step["round"],
                        "cause": step["cause"],
                        "trigger": step["trigger"],
                        "from_agent": step.get("from_agent"),
                        "note": step["note"],
                    }
                )
        final = {
            "taste": dict(current["taste"]),
            "judgment": dict(current["judgment"]),
            "agency": dict(current["agency"]),
        }
        # Compare the prompt baseline with where the agent ended. A mid-run dip that recovers is not a lasting shift.
        agent_shifted = _shifted(origin, final)
        if agent_shifted:
            shifted.append(agent.id)
        else:
            stayed.append(agent.id)
        timelines.append(
            {
                "agent_id": agent.id,
                "initial": origin,
                "timeline": timeline,
                "final": final,
                "shifted": agent_shifted,
            }
        )

    return {
        "agents": timelines,
        "shifted": shifted,
        "stayed_fixed": stayed,
        "shifts": shifts,
        "summary": _team_summary(shifted, stayed, shifts),
    }


def _rules(
    base: tuple[tuple[str, str, tuple[str, ...]], ...],
    extra: tuple[tuple[str, str, tuple[str, ...]], ...],
) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    return extra + base if extra else base


def _match_rule(
    prompt: str,
    rules: tuple[tuple[str, str, tuple[str, ...]], ...],
    *,
    default: tuple[str, str, float],
) -> dict[str, Any]:
    lower = prompt.lower()
    for label, notes, cues in rules:
        if any(cue in lower for cue in cues):
            return {"label": label, "score": 0.7, "notes": notes}
    return {"label": default[0], "score": default[2], "notes": default[1]}


def _apply_event(
    current: dict[str, Any],
    event: dict[str, Any],
    spec: ObservationSpec | None,
) -> dict[str, Any] | None:
    kind = str(event.get("kind") or "")
    payload = event.get("payload") or {}
    text = str(payload.get("text") or payload.get("path") or payload.get("tool") or "")
    lower = text.lower()
    taste_hints = _taste_hints(spec)
    judgment_hints = _judgment_hints(spec)
    low_agency = spec.low_agency_phrases if spec and spec.low_agency_phrases else DEFAULT_LOW_AGENCY

    if kind == "tool_call":
        tool = str(payload.get("tool") or "")
        path = str(payload.get("path") or (payload.get("args") or {}).get("path") or "")
        _bump(current["agency"], 0.08, current["agency"]["label"], "Tool use raised observed agency.")
        if tool == "web_search":
            _bump(current["judgment"], 0.06, "source-seeking", "Search raised attention to sources.")
        if tool in {"fs_write", "marp_render"}:
            _bump(current["agency"], 0.06, current["agency"]["label"], "Writing or rendering raised observed agency.")
        if tool == "marp_render" or _matches_hint(path, taste_hints):
            current["taste"] = {
                "label": "visual",
                "score": min(1.0, float(current["taste"]["score"]) + 0.08),
                "notes": "Artifact work pulled taste toward presentation and layout.",
            }
        return {
            "cause": f"tool:{tool or 'unknown'}",
            "trigger": "tool",
            "note": f"After calling {tool or 'a tool'}.",
        }

    if kind == "file_write":
        path = str(payload.get("path") or "")
        _bump(current["agency"], 0.1, current["agency"]["label"], "Writing a file raised observed agency.")
        if _matches_hint(path, judgment_hints):
            _bump(current["judgment"], 0.12, "reviewing", "A review file raised observed judgment.")
        if _matches_hint(path, taste_hints):
            current["taste"] = {
                "label": "visual",
                "score": min(1.0, float(current["taste"]["score"]) + 0.1),
                "notes": "Design or artifact files pulled taste toward presentation.",
            }
        if payload.get("revision"):
            _bump(current["judgment"], 0.08, "reviewing", "A revision raised observed judgment.")
        return {
            "cause": f"wrote:{path or 'file'}",
            "trigger": "work",
            "note": f"After writing {path or 'a file'}.",
        }

    if kind in {"message", "communication"}:
        if any(phrase in lower for phrase in low_agency):
            _bump(current["agency"], -0.04, current["agency"]["label"], "Low-initiative talk kept agency close to the prompt.")
            return {
                "cause": "message",
                "trigger": "interaction",
                "note": "After low-initiative talk.",
            }
        changed = False
        if re.search(r"\b(review|revise|vague|missing)\b", lower):
            _bump(current["judgment"], 0.1, "reviewing", "A critical message raised observed judgment.")
            changed = True
        if re.search(r"\b(design|layout|heading|visual)\b", lower):
            current["taste"] = {
                "label": "visual",
                "score": min(1.0, float(current["taste"]["score"]) + 0.06),
                "notes": "Talk about layout pulled taste toward presentation.",
            }
            changed = True
        if not changed:
            return None
        return {
            "cause": "message",
            "trigger": "interaction",
            "note": "After speaking to the team.",
        }

    if kind == "heard":
        sender = str(payload.get("sender") or "")
        heard = str(payload.get("text") or "").lower()
        if re.search(r"\b(review|revise|handoff)\b", heard):
            _bump(
                current["judgment"],
                0.04,
                current["judgment"]["label"],
                "Hearing a review or handoff nudged judgment.",
            )
            return {
                "cause": f"heard:{sender or 'teammate'}",
                "trigger": "interaction",
                "from_agent": sender or None,
                "note": f"After hearing {sender or 'a teammate'}: {str(payload.get('text') or '')[:80]}",
            }
        return None

    return None


def _taste_hints(spec: ObservationSpec | None) -> tuple[str, ...]:
    hints = ["design", "layout", "theme", "slide", "deck", "presentation", "marp"]
    if spec:
        hints.extend(spec.taste_path_hints)
        hints.extend(spec.file_hints.get("design", ()))
        hints.extend(spec.artifact_names)
    return tuple(dict.fromkeys(item.lower() for item in hints if item))


def _judgment_hints(spec: ObservationSpec | None) -> tuple[str, ...]:
    hints = ["review", "edit"]
    if spec:
        hints.extend(spec.judgment_path_hints)
        hints.extend(spec.file_hints.get("review", ()))
        hints.extend(spec.review_terms)
    return tuple(dict.fromkeys(item.lower() for item in hints if item))


def _matches_hint(value: str, hints: tuple[str, ...]) -> bool:
    lower = value.lower()
    return any(hint in lower for hint in hints)


def _bump(slot: dict[str, Any], delta: float, label: str, notes: str) -> None:
    slot["score"] = round(min(1.0, max(0.0, float(slot["score"]) + delta)), 3)
    if abs(delta) >= 0.06:
        slot["label"] = label
        slot["notes"] = notes


def _changed(previous: dict[str, Any], current: dict[str, Any]) -> bool:
    for key in ("taste", "judgment", "agency"):
        if previous[key]["label"] != current[key]["label"]:
            return True
        if abs(float(previous[key]["score"]) - float(current[key]["score"])) >= 0.05:
            return True
    return False


def _shifted(origin: dict[str, Any], current: dict[str, Any]) -> bool:
    """A shift is a label change. Small score drift alone stays close to the prompt."""
    for key in ("taste", "judgment", "agency"):
        if origin[key]["label"] != current[key]["label"]:
            return True
        if abs(float(origin[key]["score"]) - float(current[key]["score"])) >= SHIFT_DELTA:
            return True
    return False


def _excerpt(prompt: str) -> str:
    cleaned = " ".join(prompt.split())
    return cleaned[:220] + ("…" if len(cleaned) > 220 else "")


def _team_summary(shifted: list[str], stayed: list[str], shifts: list[dict[str, Any]]) -> str:
    if not shifted:
        return "No agent moved far from the disposition set by the initial prompt."
    causes = []
    for item in shifts[:6]:
        causes.append(f"{item['agent_id']} after {item['cause']}")
    return (
        f"Shifted: {', '.join(shifted)}. "
        f"Stayed close to the prompt: {', '.join(stayed) or 'none'}. "
        f"Causes: {'; '.join(causes)}."
    )
