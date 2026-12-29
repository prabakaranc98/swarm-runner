from __future__ import annotations

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.lunchbox.plugin import LunchboxPlugin
from swarm_lab.experiments.plugin import TeamworkPlugin
from swarm_lab.experiments.swarm_studies import SWARM_STUDY_PLUGINS

# Register a new collective study here. The swarm runner does not
# hard-code the capstone goal; it loads the plugin for the experiment id.
TEAMWORK_PLUGINS: dict[str, TeamworkPlugin] = {
    CapstonePlugin.id: CapstonePlugin(),
    LunchboxPlugin.id: LunchboxPlugin(),
    **{plugin.id: plugin for plugin in SWARM_STUDY_PLUGINS},
}

TEAMWORK_EXPERIMENT_IDS: tuple[str, ...] = tuple(TEAMWORK_PLUGINS)


def is_teamwork_experiment(name: str) -> bool:
    return name in TEAMWORK_PLUGINS


def get_teamwork_plugin(name: str) -> TeamworkPlugin:
    try:
        return TEAMWORK_PLUGINS[name]
    except KeyError as exc:
        raise KeyError(f"no teamwork plugin for {name}") from exc


def teamwork_default_n(name: str) -> int:
    return get_teamwork_plugin(name).default_n_agents
