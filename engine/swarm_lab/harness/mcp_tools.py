"""Adapt an operator-configured MCP client to the harness's tool registry."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol

from swarm_lab.harness.kit import ToolOutcomeUnknown, ToolSpec


class MCPClient(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...


def bind_read_only_tool(
    client: MCPClient, *, server: str, tool: str, description: str, timeout: float = 15.0,
    version: str = "1",
) -> ToolSpec:
    """Bind one approved operation on a client initialized by the host.

    The host vouches for the operation's read-only behavior. The agent supplies
    arguments only. It cannot select a server, credentials, or a different tool.
    """
    if timeout <= 0:
        raise ValueError("MCP tool timeout must be positive")

    async def invoke(*, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            async with asyncio.timeout(timeout):
                reply = await client.call_tool(tool, {key: value for key, value in args.items() if key != "scope"})
        except TimeoutError as exc:
            raise ToolOutcomeUnknown("MCP tool timed out; the outcome is unknown") from exc
        except Exception as exc:
            raise ToolOutcomeUnknown(f"MCP transport failed ({type(exc).__name__}); the outcome is unknown") from exc
        if hasattr(reply, "model_dump"):
            reply = reply.model_dump(mode="json", by_alias=True)
        if not isinstance(reply, dict) or reply.get("isError") or reply.get("is_error"):
            raise ValueError("MCP server returned an unsuccessful tool result")
        content = reply.get("structuredContent", reply.get("structured_content"))
        if content is None:
            content = [
                item["text"] for item in reply.get("content", [])
                if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str)
            ]
        encoded = json.dumps(content, ensure_ascii=False)
        return {"server": server, "remote_tool": tool, "content": encoded[:6000], "truncated": len(encoded) > 6000}

    return ToolSpec(
        f"mcp.{server}.{tool}", invoke, "private", description, asynchronous=True,
        effect="network_read", reference_field="content", default_enabled=False, version=version,
    )
