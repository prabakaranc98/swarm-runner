"""Swarm layer. Agent harnesses feed this layer; primitives do not.

Agents run at the same time in their own environments. They interact only
through shared context, messages, meetings, and handoffs.
"""

from __future__ import annotations

from typing import Any

from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.primitives import (
    PARALLEL_EXECUTION,
    SwarmSpace,
    ToolKit,
    kit_for,
    permissions_for,
)
from swarm_lab.harness.types import AgentState, RunConfig


class SwarmHarness:
    """Shared swarm context around private agent harnesses."""

    def __init__(
        self,
        space: SwarmSpace,
        agents: list[AgentState],
        config: RunConfig,
        plugin: Any,
    ) -> None:
        self.space = space
        self.config = config
        self.kit: ToolKit = kit_for(plugin)
        self.execution = PARALLEL_EXECUTION
        self.harnesses = {
            agent.id: AgentHarness(
                agent.id,
                space,
                kit=self.kit,
                permissions=permissions_for(config, agent.id, self.kit),
            )
            for agent in agents
        }

    def harness(self, agent_id: str) -> AgentHarness:
        return self.harnesses[agent_id]

    def environments(self) -> dict[str, dict[str, Any]]:
        return {
            agent_id: harness.environment.describe()
            for agent_id, harness in self.harnesses.items()
        }
