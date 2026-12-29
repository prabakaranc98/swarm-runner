from __future__ import annotations

import asyncio
from typing import Any

from swarm_lab.harness.primitives import (
    AGENT_ENVIRONMENT,
    MEMORY_FILE,
    AgentStore,
    SearchFn,
    SwarmSpace,
    ToolKit,
    Workspace,
    default_kit,
    ensure_memory_file,
    read_memory_file,
    run_agent_tool,
    update_memory_file,
)


class AgentEnvironment:
    """One agent's working environment.

    The agent works in its own workspace, private database, markdown memory,
    and tool permissions. It does not read another agent's private files.
    """

    def __init__(
        self,
        agent_id: str,
        space: SwarmSpace,
        *,
        kit: ToolKit,
        permissions: frozenset[str],
    ) -> None:
        self.agent_id = agent_id
        self.workspace = space.agent(agent_id)
        self.database = AgentStore(self.workspace.root / "agent.sqlite")
        self.memory = MEMORY_FILE
        self.permissions = permissions
        self.kit = kit
        ensure_memory_file(self.workspace, agent_id)

    def describe(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "parts": list(AGENT_ENVIRONMENT),
            "workspace": str(self.workspace.root),
            "database": str(self.database.path),
            "memory": self.memory,
            "permissions": sorted(self.permissions),
        }


class AgentHarness:
    """One agent's private loop: memory, workspace, tools, and local work."""

    def __init__(
        self,
        agent_id: str,
        space: SwarmSpace,
        *,
        kit: ToolKit | None = None,
        permissions: frozenset[str] | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.space = space
        self.kit = kit or default_kit()
        self.permissions = permissions or frozenset(self.kit.names())
        self.environment = AgentEnvironment(
            agent_id,
            space,
            kit=self.kit,
            permissions=self.permissions,
        )
        self.private: Workspace = self.environment.workspace
        self.last_tool: str | None = None
        self.store = self.environment.database
        ensure_memory_file(self.private, agent_id)

    def memory_notes(self, fallback: list[str]) -> list[str]:
        """Journal plus the short active notes. The journal is the durable store."""
        notes = [item for item in fallback if item]
        recent = self.store.recent_memory(8)
        if recent:
            notes.append("Local memory index:\n" + "\n".join(f"- {item}" for item in recent))
        journal = self.memory_file().strip()
        if journal:
            notes.append(f"{MEMORY_FILE}:\n{journal[-1800:]}")
        return notes

    def memory_file(self) -> str:
        return read_memory_file(self.private, self.agent_id)

    def remember(self, note: str, round_index: int) -> str:
        updated = update_memory_file(self.private, self.agent_id, note, round_index=round_index)
        self.store.record_memory(note, round_index=round_index)
        return updated

    def note_file(self, path: str, *, round_index: int, size: int) -> None:
        self.store.record_note(path, round_index=round_index, size=size)
        self.store.record_event("file", path, round_index=round_index)

    def listing(self) -> str:
        return self.space.combined_listing(self.agent_id)

    async def run_tool(
        self,
        *,
        round_index: int,
        tool: str,
        args: dict[str, Any],
        live_search: bool,
        search_fn: SearchFn | None = None,
    ) -> dict[str, Any]:
        """Run one tool off the event loop. Bash, search, and Python can block."""
        return await asyncio.to_thread(
            run_agent_tool,
            self.space,
            agent_id=self.agent_id,
            round_index=round_index,
            tool=tool,
            args=args,
            live_search=live_search,
            search_fn=search_fn,
            kit=self.kit,
            permissions=self.permissions,
        )
