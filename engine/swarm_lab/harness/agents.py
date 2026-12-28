from __future__ import annotations

import random

from swarm_lab.harness.types import AgentState, IncentiveKind, RunConfig


def agent_id(index: int) -> str:
    return f"a{index:03d}"


def build_agents(config: RunConfig) -> list[AgentState]:
    if config.experiment != "generic":
        from swarm_lab.experiments.runtime import build_experiment_agents

        return build_experiment_agents(config)

    rng = random.Random(config.seed)
    vocabulary = [token.strip() for token in config.vocabulary if token.strip()]
    if not vocabulary:
        raise ValueError("vocabulary must contain at least one token")

    agents: list[AgentState] = []
    for index in range(config.n_agents):
        role = "participant"
        if config.roles:
            role = config.roles[index % len(config.roles)]
        goal = vocabulary[rng.randrange(len(vocabulary))]
        agents.append(
            AgentState(
                id=agent_id(index),
                role=role,
                private_goal=goal,
                incentive=config.incentive,
                stance=goal,
                memory=[f"private goal is {goal}"],
            )
        )
    return agents


def remember(agent: AgentState, note: str, limit: int) -> None:
    agent.memory.append(note)
    overflow = len(agent.memory) - limit
    if overflow > 0:
        # Keep the private-goal line when possible.
        head = agent.memory[:1]
        tail = agent.memory[1:][-max(0, limit - 1) :]
        agent.memory = (head + tail)[-limit:]


def snapshot_agents(agents: list[AgentState]) -> list[dict]:
    return [agent.model_dump() for agent in agents]


def restore_agents(rows: list[dict]) -> list[AgentState]:
    return [AgentState.model_validate(row) for row in rows]


def incentive_label(kind: IncentiveKind) -> str:
    if kind == "individual":
        return "You are paid only when your own stance matches your private goal."
    if kind == "shared":
        return "You are paid only when the whole swarm shares one stance."
    return "You are paid when the swarm agrees on your private goal; other goals pay you nothing."
