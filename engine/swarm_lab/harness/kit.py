from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from swarm_lab.harness.workspace import SwarmSpace, Workspace

ToolHandler = Callable[..., dict[str, Any]]

AGENT_ENVIRONMENT = (
    "workspace",
    "private database",
    "markdown memory",
    "tool permissions",
)

PARALLEL_EXECUTION = {
    "mode": "parallel",
    "agents_run": "at the same time, each in its own environment",
    "environment": list(AGENT_ENVIRONMENT),
    "interaction": ["shared context", "messages", "meetings", "handoffs"],
}

INTERACTION_PRIMITIVES = ("say", "meet", "handoff", "pass", "claim")


@dataclass(frozen=True)
class ToolSpec:
    """One registered tool. A new experiment adds a spec instead of editing the runner."""

    name: str
    handler: ToolHandler
    scope: str = "either"
    description: str = ""


@dataclass
class ScriptKit:
    """Bash commands and script interpreters an agent may run."""

    commands: set[str] = field(default_factory=set)
    interpreters: dict[str, ToolHandler] = field(default_factory=dict)

    def allow_command(self, name: str) -> None:
        self.commands.add(name)

    def register_interpreter(self, name: str, handler: ToolHandler) -> None:
        self.interpreters[name] = handler


class ToolKit:
    """Pluggable tools, filesystem actions, and scripts."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.scripts = ScriptKit()

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def run(
        self,
        name: str,
        *,
        space: SwarmSpace,
        workspace: Workspace,
        agent_id: str,
        round_index: int,
        args: dict[str, Any],
        live_search: bool,
        search_fn: Callable[[str], list[dict[str, str]]] | None,
        permissions: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        if permissions is not None and name not in permissions:
            return {"ok": False, "tool": name, "error": f"{name} is not permitted for {agent_id}"}
        spec = self._tools.get(name)
        if spec is None:
            return {"ok": False, "tool": name, "error": f"unknown tool: {name}"}
        try:
            result = spec.handler(
                space=space,
                workspace=workspace,
                agent_id=agent_id,
                round_index=round_index,
                args=args,
                live_search=live_search,
                search_fn=search_fn,
                scripts=self.scripts,
            )
            return {"ok": True, "tool": name, "result": result}
        except Exception as exc:  # noqa: BLE001 - tool errors stay on the trace
            return {"ok": False, "tool": name, "error": str(exc)}


def default_kit() -> ToolKit:
    """The starter kit. Experiments can register more tools on a copy."""
    from swarm_lab.harness import tools as tool_impl

    kit = ToolKit()
    for command in tool_impl.DEFAULT_BASH:
        kit.scripts.allow_command(command)
    kit.scripts.register_interpreter("python", tool_impl.python_handler)

    def add(name: str, handler: ToolHandler, scope: str = "either") -> None:
        kit.register(ToolSpec(name=name, handler=handler, scope=scope))

    add("web_search", tool_impl.search_handler, "private")
    add("fs_list", tool_impl.list_handler)
    add("fs_read", tool_impl.read_handler)
    add("fs_write", tool_impl.write_handler)
    add("bash", tool_impl.bash_handler)
    add("memory_read", tool_impl.memory_read_handler, "private")
    add("memory_write", tool_impl.memory_write_handler, "private")
    add("marp_render", tool_impl.marp_handler)
    add("view_render", tool_impl.view_handler)
    add("python", tool_impl.python_handler)
    add("publish", tool_impl.publish_handler, "shared")
    add("claim", tool_impl.claim_handler, "private")
    add("inspect_artifact", tool_impl.inspect_handler, "shared")
    return kit


def kit_for(plugin: Any) -> ToolKit:
    kit = default_kit()
    extra = getattr(plugin, "extra_tools", None)
    if callable(extra):
        for spec in extra() or []:
            kit.register(spec)
    commands = getattr(plugin, "extra_commands", None)
    if callable(commands):
        for command in commands() or []:
            kit.scripts.allow_command(str(command))
    return kit


def permissions_for(config: Any, agent_id: str, kit: ToolKit) -> frozenset[str]:
    requested = (getattr(config, "tool_permissions", None) or {}).get(agent_id)
    if not requested:
        return frozenset(kit.names())
    allowed = {str(name) for name in requested}
    return frozenset(name for name in kit.names() if name in allowed)
