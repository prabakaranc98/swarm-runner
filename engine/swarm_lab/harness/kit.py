from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from swarm_lab.harness.failures import tool_failure
from swarm_lab.harness.interactions import INTERACTIONS
from swarm_lab.harness.workspace import SwarmSpace, Workspace

ToolHandler = Callable[..., dict[str, Any]]
ToolEffect = Literal["local_read", "private_memory", "workspace", "network_read", "board", "opaque"]


class ToolOutcomeUnknown(RuntimeError):
    """A tool invocation may have run without a conclusive response."""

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

INTERACTION_PRIMITIVES = (*INTERACTIONS, "claim")


@dataclass(frozen=True)
class ToolSpec:
    """One registered tool. A new experiment adds a spec instead of editing the runner."""

    name: str
    handler: ToolHandler | Callable[..., Awaitable[dict[str, Any]]]
    scope: str = "either"
    description: str = ""
    asynchronous: bool = False
    effect: ToolEffect = "opaque"
    reference_field: str | None = None
    default_enabled: bool = True
    version: str = "1"
    requires_scope: bool = False
    prior_reads: bool = False
    research_source: str | None = None

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name, "description": self.description, "scope": self.scope,
            "effect": self.effect, "default_enabled": self.default_enabled, "version": self.version,
            **({"requires_scope": True} if self.requires_scope else {}),
            **({"prior_reads": True} if self.prior_reads else {}),
            **({"research_source": self.research_source} if self.research_source else {}),
            "reference_field": self.reference_field, "asynchronous": self.asynchronous,
        }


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
        from swarm_lab.harness.single_use import SingleUse
        if spec.name in INTERACTIONS:
            raise ValueError(f"{spec.name} is reserved for an interaction")
        if isinstance(spec.handler, SingleUse) and (
                spec.name != spec.handler.name or spec.scope != "private" or spec.asynchronous):
            raise ValueError("Single-use handlers need the registered name and synchronous private scope")
        if spec.research_source is not None and (
                spec.reference_field != "hits" or not spec.research_source.strip() or spec.research_source == "briefing"):
            raise ValueError("Declare a non-briefing research source and reference_field='hits'")
        self._tools[spec.name] = spec

    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def descriptors(self) -> list[dict[str, Any]]:
        return [spec.describe() for spec in self._tools.values()]

    def default_permissions(self) -> frozenset[str]:
        return frozenset(spec.name for spec in self._tools.values() if spec.default_enabled)

    async def run_async(
        self, name: str, *, agent_id: str, args: dict[str, Any], permissions: frozenset[str],
    ) -> dict[str, Any]:
        if name not in permissions:
            return {"ok": False, "tool": name, "error": f"{name} is not permitted for {agent_id}"}
        spec = self.get(name)
        if spec is None or not spec.asynchronous:
            return {"ok": False, "tool": name, "error": f"No async handler for {name}"}
        try:
            result = await spec.handler(agent_id=agent_id, args=args)
        except ToolOutcomeUnknown as exc:
            return {"ok": False, "tool": name, "error": str(exc), "effect_unknown": True}
        except Exception as exc:
            return tool_failure(name, exc)
        return {"ok": True, "tool": name, "result": result}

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
        if spec.asynchronous:
            return {"ok": False, "tool": name, "error": "Use the async agent harness for this tool"}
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
        except ToolOutcomeUnknown as exc:
            return {"ok": False, "tool": name, "error": str(exc), "effect_unknown": True}
        except Exception as exc:  # noqa: BLE001 - tool errors stay on the trace
            return tool_failure(name, exc)


# Short argument hints for older text-and-action prompts. Custom tool descriptions take priority.
LEGACY_HINTS = {
    "claim": 'Publicly reserve a shared target before writing with {"key":"path"}. A claim alone creates no file.',
    "inspect_artifact": "Open the rendered shared result with empty args and check it against the goal.",
    "fs_write": 'Use {"scope":"shared","path":"file","content":"text"} or private scope. Read before replacing.',
    "fs_read": 'Use {"scope":"shared","path":"file"} or private scope.',
    "fs_list": "List files in the requested scope.",
    "publish": "Share an existing private file by path.",
    "memory_read": "Recall a private note by key or read the journal with empty args.",
    "memory_write": 'Store or replace a private note with {"key":"topic","value":"fact or next step"}.',
}


def default_kit(*, share_search_results: bool = True) -> ToolKit:
    """The starter kit. Experiments can register more tools on a copy."""
    from swarm_lab.harness import tools as tool_impl

    kit = ToolKit()
    for command in tool_impl.DEFAULT_BASH:
        kit.scripts.allow_command(command)
    kit.scripts.register_interpreter("python", tool_impl.python_handler)

    def add(name: str, handler: ToolHandler, effect: ToolEffect, scope: str = "either") -> None:
        kit.register(ToolSpec(name=name, handler=handler, scope=scope, effect=effect))

    kit.register(ToolSpec("web_search", tool_impl.search_handler, "private",
                          ("Use public terms only. Queries and hits are posted on the shared board."
                           if share_search_results else
                           "Use public terms only. Queries and hits are not posted to the shared board."),
                          effect="network_read", reference_field="hits", research_source="web", version="2"))
    add("fs_list", tool_impl.list_handler, "local_read")
    add("fs_read", tool_impl.read_handler, "local_read")
    kit.register(ToolSpec("fs_write", tool_impl.write_handler, effect="workspace", requires_scope=True))
    kit.register(ToolSpec("bash", tool_impl.bash_handler, description=
        'Private command, e.g. {"command":"ls"}. One command only, no && or pipes. Read-only. Use ls, cat, wc, head, tail, grep, pwd or echo.'))
    add("memory_read", tool_impl.memory_read_handler, "local_read", "private")
    add("memory_write", tool_impl.memory_write_handler, "workspace", "private")
    add("marp_render", tool_impl.marp_handler, "workspace")
    add("view_render", tool_impl.view_handler, "workspace")
    kit.register(ToolSpec("python", tool_impl.python_handler, description=
        'Write a private .py using fs_write, run {"path":"check.py"} in private scope. Live checks use stdlib, print results, no network or file writes.'))
    add("publish", tool_impl.publish_handler, "workspace", "shared")
    add("claim", tool_impl.claim_handler, "board", "shared")
    add("inspect_artifact", tool_impl.inspect_handler, "workspace", "shared")
    return kit


def kit_for(plugin: Any, *, include_review: bool = True, share_search_results: bool = True) -> ToolKit:
    kit = default_kit(share_search_results=share_search_results)
    extra = getattr(plugin, "extra_tools", None)
    if callable(extra):
        for spec in extra() or []:
            kit.register(spec)
    if include_review and hasattr(plugin, "review_policy"):
        from swarm_lab.harness.acceptance import peer_tool
        from swarm_lab.harness.review_policy import policy_for
        if kit.get("peer_check"):
            raise ValueError("A study with a review policy already has a peer_check tool")
        kit.register(peer_tool(plugin.criteria, policy_for(plugin)))
    commands = getattr(plugin, "extra_commands", None)
    if callable(commands):
        for command in commands() or []:
            kit.scripts.allow_command(str(command))
    return kit


def permissions_for(config: Any, agent_id: str, kit: ToolKit) -> frozenset[str]:
    requested = (getattr(config, "tool_permissions", None) or {}).get(agent_id)
    if requested is None:
        return kit.default_permissions()
    allowed = {str(name) for name in requested}
    return frozenset(name for name in kit.names() if name in allowed)
