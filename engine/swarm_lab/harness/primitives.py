"""Primitives the agent harness calls.

Tools, the filesystem, bash and script interpreters, markdown memory, and the
per-agent database live here. The agent harness is the only caller. The swarm
does not reach these primitives directly.

Hosts may bind read-only MCP operations. There is no global MCP connection.
"""

from __future__ import annotations

from swarm_lab.harness.agent_store import AgentStore
from swarm_lab.harness.kit import (
    AGENT_ENVIRONMENT,
    INTERACTION_PRIMITIVES,
    PARALLEL_EXECUTION,
    ScriptKit,
    ToolKit,
    ToolSpec,
    default_kit,
    kit_for,
    permissions_for,
)
from swarm_lab.harness.mcp_tools import bind_read_only_tool
from swarm_lab.harness.memory import (
    MEMORY_FILE,
    ensure_memory_file,
    read_memory_file,
    update_memory_file,
)
from swarm_lab.harness.tools import SearchFn, run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace, Workspace

MCP_ADAPTER = None

__all__ = [
    "AGENT_ENVIRONMENT",
    "INTERACTION_PRIMITIVES",
    "MCP_ADAPTER",
    "MEMORY_FILE",
    "PARALLEL_EXECUTION",
    "AgentStore",
    "ScriptKit",
    "SearchFn",
    "SwarmSpace",
    "ToolKit",
    "ToolSpec",
    "Workspace",
    "default_kit",
    "bind_read_only_tool",
    "ensure_memory_file",
    "kit_for",
    "permissions_for",
    "read_memory_file",
    "run_agent_tool",
    "update_memory_file",
]
