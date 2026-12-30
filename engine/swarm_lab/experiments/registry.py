from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin
from swarm_lab.experiments.planner.plugin import PlannerPlugin
from swarm_lab.experiments.plugin import TeamworkPlugin
from swarm_lab.experiments.swarm_studies import SWARM_STUDY_PLUGINS
from swarm_lab.harness.types import MAX_TEAMWORK_AGENTS, RunConfig

# Register a new collective study here. The swarm runner does not
# hard-code the capstone goal; it loads the plugin for the experiment id.
TEAMWORK_PLUGINS: dict[str, TeamworkPlugin] = {
    CapstonePlugin.id: CapstonePlugin(),
    LunchboxPlugin.id: LunchboxPlugin(),
    **{plugin.id: plugin for plugin in SWARM_STUDY_PLUGINS},
}

TEAMWORK_EXPERIMENT_IDS = TEAMWORK_PLUGINS.keys()


@dataclass(frozen=True)
class StudyDefinition:
    plugin: TeamworkPlugin
    catalog: dict[str, Any]
    defaults: dict[str, Any]


REGISTERED_STUDIES: dict[str, StudyDefinition] = {}


def register_study(
    plugin: TeamworkPlugin,
    *,
    name: str,
    summary: str,
    defaults: dict[str, Any] | None = None,
    watch: tuple[str, ...] = (),
    parameters: dict[str, str] | None = None,
) -> None:
    """Register trusted application code once at startup, before serving runs.

    Catalog, request resolution and runtime dispatch read this registration.
    There is deliberately no endpoint for loading arbitrary plugin code.
    """
    identity = plugin.id
    reserved = {"generic", "naming_game", "majority", "public_goods", "competing_incentives"}
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", identity) or identity in reserved or identity in TEAMWORK_PLUGINS:
        raise ValueError(f"invalid or duplicate study id: {identity}")
    if not name.strip() or not summary.strip() or not 1 <= plugin.default_n_agents <= MAX_TEAMWORK_AGENTS:
        raise ValueError("a study needs a name, summary and supported population")
    hooks = ("build_agents", "system_prompt", "user_prompt", "messages", "mock_plan", "search", "initial_disposition")
    if any(not callable(getattr(plugin, hook, None)) for hook in hooks):
        raise ValueError("study plugin is missing a required hook")
    supplied = deepcopy(defaults or {})
    if supplied.keys() - RunConfig.model_fields.keys() or supplied.keys() & {"experiment", "preset", "n_agents"}:
        raise ValueError("study defaults contain unknown or identity fields")
    resolved = {
        "topology": "broadcast_board", "incentive": "shared", "rounds": 6,
        "max_message_chars": 800, "max_tokens": 2048, "history_limit": 12,
        "memory_limit": 16, "stop_on_consensus": False, "speak_policy": "all",
        **supplied,
    }
    validated = RunConfig(experiment=identity, n_agents=plugin.default_n_agents, **resolved)
    resolved = {key: getattr(validated, key) for key in resolved}
    definition = StudyDefinition(plugin, {
        "id": identity, "name": name, "summary": summary, "watch": list(watch),
        "runner": "teamwork", "kind": plugin.kind,
        "default_n_agents": plugin.default_n_agents, "defaults": deepcopy(resolved),
        "parameters": dict(parameters or {}), "prompt_conditions": ["implicit", "explicit"],
    }, resolved)
    REGISTERED_STUDIES[identity] = definition
    TEAMWORK_PLUGINS[identity] = plugin


def is_teamwork_experiment(name: str) -> bool:
    return name in TEAMWORK_PLUGINS


def get_teamwork_plugin(name: str) -> TeamworkPlugin:
    try:
        return TEAMWORK_PLUGINS[name]
    except KeyError as exc:
        raise KeyError(f"no teamwork plugin for {name}") from exc


def teamwork_default_n(name: str) -> int:
    return get_teamwork_plugin(name).default_n_agents


register_study(
    PlannerPlugin(),
    name="Mobile planner",
    summary="Design a working mobile app for daily planning, journaling and a vision board.",
    defaults={"rounds": 6, "mentor_enabled": False},
    watch=("How agents share requirements", "Whether teammates validate and revise the design"),
)
