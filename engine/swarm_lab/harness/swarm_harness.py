"""Swarm layer. Agent harnesses feed this layer; primitives do not.

Agents run at the same time in their own environments. They interact only
through shared context, messages, meetings, and handoffs.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from swarm_lab.harness.agent_harness import AgentHarness, describe_environment
from swarm_lab.harness.capabilities import resolve_capabilities
from swarm_lab.harness.context_documents import ContextDocument
from swarm_lab.harness.scheduler import AgentScheduler, LocalAgentWorker, ScheduleEvent, TurnAssignment
from swarm_lab.harness.primitives import (
    PARALLEL_EXECUTION,
    SwarmSpace,
)
from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.harness.work_board import WorkBoard


class SwarmHarness:
    """Shared swarm context around private agent harnesses."""

    def __init__(
        self,
        space: SwarmSpace,
        agents: list[AgentState],
        config: RunConfig,
        plugin: Any,
        *,
        documents: Sequence[ContextDocument] = (),
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.space = space
        self.config = config
        capabilities = resolve_capabilities(plugin, config, (agent.id for agent in agents), documents=documents)
        self.kit = capabilities.kit
        self.skills = capabilities.skills
        self.permissions = capabilities.permissions
        self.context_manifest = capabilities.context.fingerprint_entries()
        self.capability_fingerprint = capabilities.fingerprint()
        self.work_board = WorkBoard(space.root / "work-board.sqlite", space.private, clock=clock)
        self.space.work_board = self.work_board
        if config.min_contributors:
            from swarm_lab.harness.contributions import ContributionBoard, writers
            space.contributions = ContributionBoard(space.shared, plugin.contribution_rule,
                                                    writers(config, agents, self.permissions), config.min_contributors)
        self.execution = PARALLEL_EXECUTION
        self.harnesses: dict[str, AgentHarness] = {}

    def harness(self, agent_id: str) -> AgentHarness:
        if agent_id not in self.harnesses:
            self.harnesses[agent_id] = AgentHarness(
                agent_id, self.space, kit=self.kit, skills=self.skills[agent_id], permissions=self.permissions[agent_id],
            )
            notes = []
            if self.config.shared_brief:
                notes.append(f"Shared work brief for this run: {self.config.shared_brief}")
            if goal := (self.config.agent_goals or {}).get(agent_id):
                self.harnesses[agent_id].goal_note = f"Your own goal: {goal}"
                notes.append(self.harnesses[agent_id].goal_note)
            if behavior := (self.config.agent_behavior or {}).get(agent_id):
                notes.append(f"Working preference: {behavior}")
            incentive = (self.config.secondary_incentives or {}).get(agent_id)
            if incentive == "speak_less":
                notes.append("Personal incentive: minimize messages while still contributing to the common goal.")
            if incentive == "cite_own_notes":
                notes.append("Personal incentive: seek acknowledgment of your own notes in the shared work.")
            self.harnesses[agent_id].profile_notes = tuple(notes)
        return self.harnesses[agent_id]

    def environments(self) -> dict[str, dict[str, Any]]:
        return {
            agent_id: describe_environment(agent_id, self.space.agent(agent_id), permissions, self.skills[agent_id])
            for agent_id, permissions in self.permissions.items()
        }

    def scheduler(
        self, handler: Callable[[TurnAssignment], Awaitable[str | None]],
        *, on_event: Callable[[ScheduleEvent], None] = lambda _event: None,
    ) -> AgentScheduler:
        """Compose local workers; only this adapter binds identity to execution."""
        return AgentScheduler(
            [LocalAgentWorker(agent_id, handler) for agent_id in self.permissions],
            concurrency=self.config.concurrency,
            on_event=on_event,
        )

    def close(self) -> None:
        for harness in self.harnesses.values():
            harness.close()
        self.work_board.close()
