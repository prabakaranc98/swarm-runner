from __future__ import annotations

from swarm_lab.harness.workspace import SwarmSpace, Workspace


class AgentHarness:
    """One agent's private loop: memory, workspace, tools, and local work."""

    def __init__(self, agent_id: str, space: SwarmSpace) -> None:
        self.agent_id = agent_id
        self.space = space
        self.private: Workspace = space.agent(agent_id)
        self.last_tool: str | None = None

    def memory_notes(self, fallback: list[str]) -> list[str]:
        stored = list(self.private.memory_load(self.agent_id).values())
        return stored or list(fallback)

    def listing(self) -> str:
        return self.space.combined_listing(self.agent_id)
