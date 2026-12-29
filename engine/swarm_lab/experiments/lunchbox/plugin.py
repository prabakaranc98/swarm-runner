from __future__ import annotations

from swarm_lab.experiments.lunchbox.mock import mock_plan, mock_revision_plan, search as search_briefing
from swarm_lab.experiments.lunchbox.prompts import (
    COMMON_GOAL,
    build_messages,
    own_goal_for,
    revision_messages,
    system_prompt,
    user_prompt,
)
from swarm_lab.experiments.plugin import MentorSpec, ObservationSpec, TurnProtocol
from swarm_lab.harness.agents import agent_id
from swarm_lab.harness.disposition import initial_disposition
from swarm_lab.harness.types import AgentState, RunConfig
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
    coverage_terms=("school", "child", "parent", "compartment", "lid"),
    source_terms=("briefing", "cm"),
    artifact_kind="view",
    taste_path_hints=("design", "lunchbox", "view"),
    judgment_path_hints=("review", "design"),
)


class LunchboxPlugin:
    id = "lunchbox_design"
    turn_protocol: TurnProtocol = "legacy"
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
                    private_goal=own_goal_for(ident),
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
        agent_id_value = str(context.get("agent_id") or agent_id(agent_index))
        context.setdefault("private_goal", own_goal_for(agent_id_value))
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
