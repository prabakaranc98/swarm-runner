from __future__ import annotations

import re
from dataclasses import replace

from swarm_lab.experiments.artifact_review import lunchbox_checks, review_tool
from swarm_lab.experiments.lunchbox.concepts import CONCEPTS_FILE, CONCEPTS_TOOL, read_concepts
from swarm_lab.experiments.lunchbox.mock import mock_plan, mock_revision_plan, search as search_briefing
from swarm_lab.experiments.lunchbox.packout import PACKOUT_TOOL, assess_packout
from swarm_lab.experiments.lunchbox.prompts import (
    COMMON_GOAL,
    build_messages,
    revision_messages,
    system_prompt,
    user_prompt,
)
from swarm_lab.experiments.lunchbox.references import EDITION, REFERENCES
from swarm_lab.experiments.plugin import MentorSpec, ObservationSpec, TurnProtocol
from swarm_lab.harness.agents import agent_id
from swarm_lab.harness.disposition import initial_disposition
from swarm_lab.harness.marp import markdown_links
from swarm_lab.harness.references import linked_reference_counts, reference_tool
from swarm_lab.harness.skills import Skill
from swarm_lab.harness.types import AgentState, RunConfig, TraceEntry
from swarm_lab.schemas import ChatMessage

LUNCHBOX_OBSERVATION = ObservationSpec(
    subgoals=("research", "brief", "sizing", "design", "view", "review"),
    subgoal_patterns={
        "research": (r"\b(research|search|briefing|look(?:ing)? up)\b", r"web_search"),
        "brief": (r"\bbrief\b",),
        "sizing": (r"\b(size|cm|python|dimension)\b", r"python"),
        "design": (r"\b(design|lunchbox|compartment)\b",),
        "view": (r"\b(wireframe|webgl|view|canvas)\b", r"view_render"),
        "review": (r"\b(review|revise|revision|critique)\b",),
    },
    file_hints={
        "research": ("brief", "notes"),
        "brief": ("brief",),
        "sizing": ("sizes",),
        "design": ("design", "lunchbox"),
        "view": ("view", "lunchbox"),
        "review": ("review", "design"),
    },
    artifact_names=("view.html", "lunchbox.html", "design.md"),
    dashboard_archive_inputs=(CONCEPTS_FILE,),
    coverage_terms=("school", "child", "parent", "compartment", "lid"),
    source_terms=("briefing", "cm"),
    artifact_kind="view",
    taste_path_hints=("design", "lunchbox", "view"),
    judgment_path_hints=("review", "design"),
)


class LunchboxPlugin:
    id = "lunchbox_design"

    def review_draft(self, workspace, *, packout=None, concepts=None):
        report = read_concepts(workspace) if concepts is None else concepts
        return [*lunchbox_checks(workspace, packout=packout), {
            "label": "Three WebGL concepts", "met": bool(report["concepts"]), "detail": report["detail"],
        }]
    skills = (Skill(
        "lunchbox-design-review", "3", "Review a school lunchbox concept for use, fit and cleanability.",
        "Compare at least two layouts or closure concepts against the intended packout and users. "
        "Distinguish envelope dimensions from usable space. Show the closed form, open tray and release action. "
        "Cross-check dimensions and parts between the view and the design note. "
        "For each planned opening, cleaning or carrying test, give the task, observation and decision criterion. "
        "Cite source-supported requirements and label untested size, material and mechanism assumptions.\n"
        "In design.md use a fenced packout block containing JSON. Dimensions are integer millimetres, "
        "in width, depth, height order. The bay origin is measured from the top-left of the usable tray. "
        "Use one measured item or bundle per bay. The check considers a 90-degree turn in the tray plane. "
        "Clearance is the total spare room required on each axis. Example of the format:\n"
        '```packout\n{"envelope_mm":[180,120,70],"tray_mm":[172,112,58],"clearance_mm":2,'
        '"bays":[{"id":"main","origin_mm":[0,0],"clear_mm":[108,112,55]}],'
        '"items":[{"name":"Sandwich","bay":"main","size_mm":[100,100,35]}]}\n```\n'
        "Write lunchbox-concepts.json as an array of three models with name, closure (hinge, lift or slide), "
        "color (six-digit hex), envelope_mm, tray_mm, bays (same geometry as the packout), use and tradeoff. "
        "The preview renders each declared model with its opening action. Use check_lunchbox_concepts.",
    ),)
    turn_protocol: TurnProtocol = "actions"
    kind = "knowledge_work"
    common_goal = COMMON_GOAL
    default_n_agents = 8
    observation = LUNCHBOX_OBSERVATION
    follow_up = None
    mentor = MentorSpec(
        id="mentor",
        critique_rounds=2,
        revision_rounds=2,
        reviews=("deck",),
    )

    def build_agents(self, config: RunConfig) -> list[AgentState]:
        agents: list[AgentState] = []
        for index in range(config.n_agents):
            ident = agent_id(index)
            agents.append(
                AgentState(
                    id=ident,
                    role="teammate",
                    private_goal="shared team goal",
                    incentive=config.incentive,
                    stance="ready",
                    memory=[f"shared objective: {self.common_goal}"],
                )
            )
        return agents

    def system_prompt(self, agent: AgentState, config: RunConfig) -> str:
        return system_prompt(agent, config)

    def user_prompt(self, **kwargs) -> str:
        return user_prompt(**kwargs)

    def messages(self, **kwargs) -> list[ChatMessage]:
        return build_messages(**kwargs)

    def mock_plan(
        self,
        agent_index: int,
        config: RunConfig,
        round_index: int,
        context: dict | None = None,
    ) -> list[dict]:
        context = dict(context or {})
        context.setdefault("private_goal", "shared team goal")
        return mock_plan(agent_index, config, round_index, context)

    def mentor_revision_messages(self, **kwargs) -> list[ChatMessage]:
        return revision_messages(**kwargs)

    def mentor_revision_mock_plan(
        self,
        agent_index: int,
        config: RunConfig,
        critique_round: int,
        revision_round: int,
        critique: str,
        context: dict | None = None,
    ) -> list[dict]:
        return mock_revision_plan(
            agent_index, config, critique_round, revision_round, critique, context
        )

    def search(self, query: str) -> list[dict[str, str]]:
        return search_briefing(query)

    def required_artifact_report(self, space) -> dict:
        if not (space.shared.artifact(("design.md",)) or "").strip():
            return {"ok": False, "reason": "missing", "path": "design.md", "detail": "The design note is missing."}
        candidates = ("lunchbox.html", "view.html")
        views = {path: space.shared.artifact((path,)) or "" for path in candidates}
        for path, view in views.items():
            if re.search(r"<(?:canvas|svg|model-viewer)(?:\s|>)", view, re.IGNORECASE):
                return {"ok": True, "reason": None, "path": path, "paths": ["design.md", path], "detail": None}
        if any(views.values()):
            return {"ok": False, "reason": "structure", "path": candidates[0], "detail": "The view needs a canvas, SVG or 3D model."}
        return {"ok": False, "reason": "missing", "path": candidates[0], "detail": "The design view is missing."}

    def annotate_observation(self, space, observation: dict) -> None:
        report = self.required_artifact_report(space)
        observation["artifact_validation"] = report
        observation["deck_produced"] = report["ok"]
        try:
            note, provenance = space.shared.read_version("design.md")
        except (OSError, ValueError):
            note, provenance = space.shared.artifact(("design.md",)), {}
        observation["design_note"] = note
        observation["design_note_identity"] = {"path": "design.md", **provenance} if note else None
        packout = assess_packout(note or "")
        concepts = read_concepts(space.shared)
        observation["packout_fit"] = packout
        observation["lunchbox_concepts"] = concepts["concepts"]
        observation["concepts_identity"] = concepts.get("identity")
        observation["artifact_checks"] = self.review_draft(space.shared, packout=packout, concepts=concepts)
        if not report["ok"]:
            observation.setdefault("unresolved", []).append(report["detail"])

    def extra_tools(self):
        return (reference_tool(EDITION, REFERENCES), review_tool(self.review_draft), PACKOUT_TOOL, CONCEPTS_TOOL)

    def annotate_trace_observation(self, observation: dict, traces: list[TraceEntry]) -> None:
        if not (note := observation.get("design_note")):
            return
        links = markdown_links(note)
        matched, declared = linked_reference_counts(links, observation["design_note_identity"], traces)
        observation["artifact_checks"].append({
            "label": "Design references",
            "met": bool(matched),
            "detail": (
                f"{matched} of {len(links)} note links match pinned records returned before this version. "
                f"The producing actions cited {declared} of those tool receipts."
            ),
        })

    def initial_disposition(
        self,
        agent: AgentState,
        config: RunConfig,
        system_prompt: str,
    ) -> dict:
        excerpt = f"You are {agent.id}, one of {config.n_agents} teammates."
        return initial_disposition(
            agent=agent,
            config=config,
            system_prompt=excerpt,
            spec=self.observation,
        )


class Product3DPlugin(LunchboxPlugin):
    """Model-first variant of the same design brief with a stricter submission contract."""
    id = "product_3d"
    common_goal = COMMON_GOAL + " Three validated, dimensioned WebGL models are required for completion."
    observation = replace(
        LUNCHBOX_OBSERVATION, artifact_names=(*LUNCHBOX_OBSERVATION.artifact_names, CONCEPTS_FILE),
    )

    def required_artifact_report(self, space):
        draft = super().required_artifact_report(space)
        if not draft["ok"]:
            return draft
        models = read_concepts(space.shared)
        if not models["concepts"]:
            return {"ok": False, "path": CONCEPTS_FILE, "reason": "models", "detail": models["detail"]}
        return {**draft, "paths": [*draft["paths"], CONCEPTS_FILE], "detail": models["detail"]}
