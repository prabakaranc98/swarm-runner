from __future__ import annotations

from swarm_lab.harness.memory import MEMORY_FILE, ensure_memory_file, read_memory_file, update_memory_file
from swarm_lab.harness.workspace import SwarmSpace, Workspace


class AgentHarness:
    """One agent's private loop: memory, workspace, tools, and local work."""

    def __init__(self, agent_id: str, space: SwarmSpace) -> None:
        self.agent_id = agent_id
        self.space = space
        self.private: Workspace = space.agent(agent_id)
        self.last_tool: str | None = None
        ensure_memory_file(self.private, agent_id)

    def memory_notes(self, fallback: list[str]) -> list[str]:
        stored = list(self.private.memory_load(self.agent_id).values())
        return stored or list(fallback)

    def memory_file(self) -> str:
        return read_memory_file(self.private, self.agent_id)

    def remember(self, note: str, round_index: int) -> str:
        return update_memory_file(self.private, self.agent_id, note, round_index=round_index)

    def listing(self) -> str:
        return self.space.combined_listing(self.agent_id)
