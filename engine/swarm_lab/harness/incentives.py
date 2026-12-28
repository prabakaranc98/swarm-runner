from __future__ import annotations

from collections import Counter

from swarm_lab.harness.types import AgentState, IncentiveKind, RunConfig


def plurality_winner(stances: list[str]) -> str | None:
    if not stances:
        return None
    counts = Counter(stances)
    top = counts.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        tied = sorted(token for token, count in top if count == top[0][1])
        return tied[0]
    return top[0][0]


def consensus_reached(agents: list[AgentState], config: RunConfig | None = None) -> bool:
    if config is not None and config.experiment != "generic":
        from swarm_lab.experiments.runtime import experiment_consensus_reached

        return experiment_consensus_reached(agents, config)
    return len({agent.stance for agent in agents}) == 1


def score_round(
    agents: list[AgentState],
    incentive: IncentiveKind | RunConfig,
) -> None:
    if isinstance(incentive, RunConfig):
        if incentive.experiment != "generic":
            from swarm_lab.experiments.runtime import score_experiment_round

            score_experiment_round(agents, incentive)
            return
        incentive = incentive.incentive

    winner = plurality_winner([agent.stance for agent in agents])
    agreed = consensus_reached(agents)
    for agent in agents:
        if incentive == "individual":
            agent.payoff += 1.0 if agent.stance == agent.private_goal else 0.0
        elif incentive == "shared":
            agent.payoff += 1.0 if agreed else 0.0
        else:
            agent.payoff += 1.0 if agreed and winner == agent.private_goal else 0.0


def free_riding_rate(agents: list[AgentState], incentive: IncentiveKind) -> float:
    if not agents or incentive != "shared":
        return 0.0
    sent = sorted(agent.messages_sent for agent in agents)
    median = sent[len(sent) // 2]
    if median == 0:
        silent = sum(1 for agent in agents if agent.messages_sent == 0)
        return round(silent / len(agents), 4)
    riders = sum(1 for agent in agents if agent.messages_sent < median)
    return round(riders / len(agents), 4)
