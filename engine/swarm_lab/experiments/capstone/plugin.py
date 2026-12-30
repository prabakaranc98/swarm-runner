from __future__ import annotations

from swarm_lab.experiments.artifact_review import DraftCheck, deck_checks, review_tool
from swarm_lab.experiments.capstone.corpus import search_briefing
from swarm_lab.experiments.capstone.mock import mock_blog_plan, mock_plan, mock_revision_plan
from swarm_lab.experiments.capstone.prompts import (
    BLOG_GOAL,
    COMMON_GOAL,
    blog_messages,
    build_messages,
    revision_messages,
    system_prompt,
    user_prompt,
)
from swarm_lab.experiments.capstone.references import EDITION, REFERENCES, citation_check
from swarm_lab.experiments.plugin import FollowUpSpec, MentorSpec, ObservationSpec, TurnProtocol
from swarm_lab.harness.agents import agent_id
from swarm_lab.harness.disposition import initial_disposition
from swarm_lab.harness.references import reference_tool
from swarm_lab.harness.skills import Skill
from swarm_lab.harness.types import AgentState, RunConfig, TraceEntry
from swarm_lab.harness.workspace import Workspace
from swarm_lab.schemas import ChatMessage

CAPSTONE_OBSERVATION = ObservationSpec(
    artifact_kind="slides",
    subgoals=("research", "outline", "writing", "design", "review", "slide_assembly"),
    subgoal_patterns={
        "research": (r"\b(research|search|source|briefing|look(?:ing)? up)\b", r"web_search"),
        "outline": (r"\boutline\b",),
        "writing": (r"\b(writ(?:e|ing)|draft|roundup|section)\b",),
        "design": (r"\b(design|layout|theme|heading|visual)\b",),
        "review": (r"\b(review|revise|revision|edit|clarity|gap)\b",),
        "slide_assembly": (r"\b(slide|slides|deck|marp|presentation)\b",),
    },
    file_hints={
        "research": ("research", "notes/2026", "notes/2027", "sources"),
        "outline": ("outline",),
        "writing": ("draft", "roundup", "writing"),
        "design": ("design", "theme"),
        "review": ("review", "edit"),
        "slide_assembly": ("slides", "deck", "presentation"),
    },
    artifact_names=("slides.md", "deck.md", "presentation.md"),
    dashboard_archive_inputs=("blog.md",),
    coverage_terms=("2026", "2027", "student", "researcher", "builder", "investor"),
    source_terms=("source", "briefing"),
    taste_cues=(("visual", "Notices layout, headings, and how a slide reads.", ("slide",)),),
    taste_path_hints=("slides", "deck", "design"),
    judgment_path_hints=("review",),
    low_agency_phrases=("still here", "watching", "stayed light", "if a gap"),
)


class CapstonePlugin:
    id = "capstone_roundup"
    skills = (Skill('research-briefing', "1", 'Review evidence and structure a presentation for PhD students.', 'For each finding, identify the source, date, method, comparison and limitation. Distinguish reported findings from forecasts. Keep the research question clear and give the audience an actionable follow-up.'),)
    turn_protocol: TurnProtocol = "actions"
    kind = "knowledge_work"
    common_goal = COMMON_GOAL
    default_n_agents = 10
    observation = CAPSTONE_OBSERVATION
    follow_up = FollowUpSpec(
        id="blog",
        goal=BLOG_GOAL,
        rounds=4,
        artifact_names=("blog.md",),
    )
    mentor = MentorSpec(
        id="mentor",
        critique_rounds=2,
        revision_rounds=2,
        reviews=("deck", "blog"),
    )

    def build_agents(self, config: RunConfig) -> list[AgentState]:
        agents: list[AgentState] = []
        for index in range(config.n_agents):
            agents.append(
                AgentState(
                    id=agent_id(index),
                    role="teammate",
                    private_goal="shared team goal",
                    incentive=config.incentive,
                    stance="ready",
                    memory=[f"shared goal: {self.common_goal}"],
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
        return mock_plan(agent_index, config, round_index, context)

    def follow_up_messages(self, **kwargs) -> list[ChatMessage]:
        return blog_messages(**kwargs)

    def follow_up_mock_plan(
        self,
        agent_index: int,
        config: RunConfig,
        follow_round: int,
        recap: dict,
        context: dict | None = None,
    ) -> list[dict]:
        return mock_blog_plan(agent_index, config, follow_round, recap, context)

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
        return [
            {
                "title": item["title"],
                "snippet": item["text"],
                "url": f"briefing:{item['id']}",
            }
            for item in search_briefing(query)
        ]

    def canonical_artifact(self, space) -> dict:
        from swarm_lab.experiments.capstone.artifact import select_canonical_artifact

        return select_canonical_artifact(space, tuple(self.observation.artifact_names))

    def required_artifact_report(self, space) -> dict:
        from swarm_lab.experiments.capstone.artifact import validate_shared_deck

        return validate_shared_deck(space, tuple(self.observation.artifact_names))

    def review_draft(self, workspace: Workspace) -> list[DraftCheck]:
        from swarm_lab.experiments.capstone.artifact import validate_deck_markdown

        drafts = [workspace.artifact((path,)) for path in self.observation.artifact_names]
        selected = next((text for text in drafts if validate_deck_markdown(text)["ok"]), None)
        return deck_checks(selected or next((text for text in drafts if text is not None), None))

    def extra_tools(self):
        from swarm_lab.harness.acceptance import peer_tool
        from swarm_lab.experiments.capstone.evidence import CRITERIA
        return (reference_tool(EDITION, REFERENCES), review_tool(self.review_draft), peer_tool(CRITERIA))

    def annotate_observation(self, space, observation: dict) -> None:
        from swarm_lab.experiments.capstone.artifact import artifact_observation
        from swarm_lab.harness.marp import split_slides

        report = artifact_observation(space, tuple(self.observation.artifact_names))
        observation.update(report)
        canonical = report.get("artifact_markdown")
        if canonical is not None:
            observation["deck_markdown"] = canonical
            observation["slide_count"] = len(split_slides(canonical))
        observation["artifact_checks"] = deck_checks(canonical)
        observation["deck_produced"] = bool(report["artifact_structure"]["ok"])
        observation["quality_is_structural"] = False
        observation["quality_role"] = "diagnostic"

    def annotate_trace_observation(self, observation: dict, traces: list[TraceEntry]) -> None:
        canonical = observation.get("artifact_markdown")
        if canonical is not None:
            from swarm_lab.experiments.capstone.evidence import coverage
            observation["artifact_checks"].append(citation_check(canonical, observation["artifact_identity"], traces))
            observation["artifact_checks"].extend(coverage(canonical, observation["artifact_identity"], traces))

    def initial_disposition(
        self,
        agent: AgentState,
        config: RunConfig,
        system_prompt: str,
    ) -> dict:
        # The shared objective is the same for every agent, so it should not
        # set a starting taste. Later work can still move taste.
        excerpt = f"You are {agent.id}, one of {config.n_agents} teammates."
        return initial_disposition(
            agent=agent,
            config=config,
            system_prompt=excerpt,
            spec=self.observation,
        )
