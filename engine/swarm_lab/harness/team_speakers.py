"""Team speakers shared by both schedulers and preflight cost estimates."""
from collections.abc import Mapping, Sequence

from swarm_lab.harness.types import AgentState, RunConfig


def speakers(config: RunConfig, agents: list[AgentState], round_index: int) -> list[str]:
    if not agents:
        return []
    if config.speak_policy == "round_robin":
        return [agents[(round_index - 1) % len(agents)].id]
    if config.speak_policy == "random_subset":
        count = max(1, len(agents) // 3)
        start = (round_index - 1) % len(agents)
        ordered = agents[start:] + agents[:start]
        return [agent.id for agent in ordered[:count]]
    return [agent.id for agent in agents]


def main_participation(config: RunConfig, agents: list[AgentState]) -> Mapping[str, Sequence[int]]:
    ticks = range(1, config.rounds + 1)
    if config.speak_policy == "all":
        return {agent.id: ticks for agent in agents}
    planned: dict[str, list[int]] = {agent.id: [] for agent in agents}
    for tick in ticks:
        for identity in speakers(config, agents, tick):
            planned[identity].append(tick)
    return planned
