from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from swarm_lab.harness.types import AgentState, RunConfig, TraceEntry
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage

TurnProtocol = Literal["legacy", "actions"]

@dataclass(frozen=True)
class ObservationSpec:
    """How the general observer should read a teamwork run.

    Subgoal names, file hints, and coverage terms belong to the experiment,
    not to the runner. List every file used by the read-only submission check
    in artifact_names so writing any of them refreshes the prompt status.
    """

    subgoals: tuple[str, ...]
    subgoal_patterns: dict[str, tuple[str, ...]]
    file_hints: dict[str, tuple[str, ...]]
    artifact_names: tuple[str, ...] = ()
    coverage_terms: tuple[str, ...] = ()
    source_terms: tuple[str, ...] = ("source", "briefing")
    review_terms: tuple[str, ...] = ("review", "revise", "gap", "clarity")
    # Optional extra cues for the shared taste / judgment / agency observer.
    # Later studies can add experiment language without changing the measures.
    taste_cues: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    judgment_cues: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    agency_cues: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    taste_path_hints: tuple[str, ...] = ()
    judgment_path_hints: tuple[str, ...] = ()
    low_agency_phrases: tuple[str, ...] = ()
    artifact_kind: str = "document"
    # Opt in when dashboard draft checks depend only on artifact_names and these extra shared inputs.
    dashboard_archive_inputs: tuple[str, ...] | None = None


class TeamworkPlugin(Protocol):
    id: str
    common_goal: str
    default_n_agents: int
    observation: ObservationSpec
    kind: str
    turn_protocol: TurnProtocol

    def build_agents(self, config: RunConfig) -> list[AgentState]: ...

    def system_prompt(self, agent: AgentState, config: RunConfig) -> str: ...

    def user_prompt(
        self,
        *,
        agent: AgentState,
        config: RunConfig,
        round_index: int,
        heard: list[str],
        workspace_listing: str,
        memory_notes: list[str],
        last_tool_result: str | None,
    ) -> str: ...

    def messages(
        self,
        *,
        agent: AgentState,
        config: RunConfig,
        round_index: int,
        heard: list[str],
        workspace_listing: str,
        memory_notes: list[str],
        last_tool_result: str | None,
    ) -> list[ChatMessage]: ...

    def mock_plan(
        self,
        agent_index: int,
        config: RunConfig,
        round_index: int,
        context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]: ...

    def search(self, query: str) -> list[dict[str, str]]: ...

    def initial_disposition(
        self,
        agent: AgentState,
        config: RunConfig,
        system_prompt: str,
    ) -> dict[str, Any]: ...


def annotate_observation(
    plugin: TeamworkPlugin, space: SwarmSpace, observation: dict, traces: list[TraceEntry],
) -> None:
    annotate = getattr(plugin, "annotate_observation", None)
    if callable(annotate):
        annotate(space, observation)
    annotate_trace = getattr(plugin, "annotate_trace_observation", None)
    if callable(annotate_trace):
        annotate_trace(observation, traces)


def required_artifact_report(plugin: TeamworkPlugin, space: SwarmSpace) -> dict:
    """Use the study's read-only structural check, or require one nonblank file."""
    names = plugin.observation.artifact_names
    if not names:
        return {"ok": True}
    reporter = getattr(plugin, "required_artifact_report", None)
    if callable(reporter):
        report = reporter(space)
        if isinstance(report, dict) and "ok" in report:
            return report
    for name in names:
        try:
            text = space.shared.read(name, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            continue
        if str(text or "").strip():
            return {"ok": True, "reason": None, "detail": None, "path": name}
    return {"ok": False, "reason": "missing", "detail": "No required draft file is present.", "path": None}


def artifact_status(report: dict) -> dict:
    return {
        "state": "present" if report["ok"] else "missing" if report.get("reason") in {None, "missing"} else "invalid",
        "path": report.get("path"),
        "detail": report.get("detail"),
        **({"needs_task": True} if report.get("needs_task") else {}),
    }


@dataclass(frozen=True)
class MentorSpec:
    """Outside reviewer. Not a teammate. Critiques shared work, then the team revises."""

    id: str = "mentor"
    critique_rounds: int = 2
    revision_rounds: int = 2
    reviews: tuple[str, ...] = ("deck", "blog")


@dataclass(frozen=True)
class FollowUpSpec:
    """Optional second phase after the main teamwork goal.

    The same agents keep their private harnesses and the shared swarm layer.
    Roles stay unassigned. The capstone uses this to write a blog after the deck.
    """

    id: str
    goal: str
    rounds: int = 4
    artifact_names: tuple[str, ...] = ("blog.md",)


@dataclass
class PluginBase:
    id: str
    common_goal: str
    default_n_agents: int
    observation: ObservationSpec
    voices: tuple[str, ...] = field(default_factory=tuple)
    follow_up: FollowUpSpec | None = None
    turn_protocol: TurnProtocol = "legacy"
