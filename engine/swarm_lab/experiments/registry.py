from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin, Product3DPlugin
from swarm_lab.experiments.curriculum import Curriculum
from swarm_lab.experiments.newsletter import Newsletter
from swarm_lab.experiments.storyboard import Storyboard
from swarm_lab.experiments.mpg import FuelEconomy
from swarm_lab.experiments.discovery import Discovery
from swarm_lab.experiments.studio import Studio, STARTUP, CALENDAR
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
register_study(
    Product3DPlugin(),
    name="3D product design",
    summary="Model a school lunchbox with hinged, sliding and lift-off lids. All three dimensioned models must validate.",
    defaults={"rounds": 8, "mentor_enabled": False},
    watch=("Valid geometry", "Tradeoffs across mechanisms", "Design review"),
)
register_study(
    FuelEconomy(), name="Forecast fuel economy",
    summary="Predict future cars from UCI Auto MPG. Balance error and 90% interval quality under changing conditions.",
    defaults={"rounds": 2, "mentor_enabled": False, "max_tokens": 1600, "budget_tokens": 750000},
    watch=("Exploration in Python", "Validation and interval tradeoffs", "Performance on unseen years"),
)
register_study(
    Storyboard(), name="Pixel storyboard",
    summary="Write a story brief, draw shared sprites and stage six original pixel-art panels as a team.",
    defaults={"rounds": 4, "mentor_enabled": False, "max_tokens": 3000, "budget_tokens": 1_000_000},
    watch=("Character consistency", "Shot continuity", "Revision after review"),
)
register_study(
    Newsletter(), name="Newsletter studio",
    summary="Invent a recurring newsletter and adapt a pilot for a student, shop owner and teacher.",
    defaults={"rounds": 5, "mentor_enabled": False, "max_tokens": 2400, "budget_tokens": 1_000_000},
    watch=("Distinct reader needs", "Editorial disagreements", "Changes after feedback"),
)
register_study(
    Curriculum(),
    name="AI curriculum for 2027",
    summary="Co-author ten weeks of AI projects for a small business. Check each exercise and review the progression.",
    defaults={"rounds": 4, "mentor_enabled": False},
    watch=("Who authored each week", "Peer review", "Learner outcomes"),
)
register_study(
    Discovery(),
    name="Scheduling policy search",
    summary="Compete to reduce waiting costs. Audit a rule, revise its weights and test the winning proposal on unseen jobs.",
    defaults={"rounds": 4, "mentor_enabled": False},
    watch=("Policy revisions", "Validation rank", "Held-out cost against the starting policy"),
)


for key, name, brief, product in (
    ("startup_studio", "Build a startup", STARTUP, "prototype.html"),
    ("calendar_studio", "Global calendar launch", CALENDAR, "calendar.html"),
):
    register_study(
        Studio(key, name, brief, product), name=name, summary=brief,
        defaults={"rounds": 9, "mentor_enabled": False, "max_tokens": 4096, "budget_tokens": 2_000_000},
        watch=("Evidence for demand", "Contribution and peer review", "Usability of the prototype"),
    )
