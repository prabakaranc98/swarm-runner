from __future__ import annotations

from collections import Counter

from swarm_lab.harness.incentives import consensus_reached, free_riding_rate, plurality_winner
from swarm_lab.harness.types import AgentState, RunConfig, RunMetrics, SwarmMessage


def polarization(agents: list[AgentState]) -> float:
    if not agents:
        return 0.0
    counts = Counter(agent.stance for agent in agents)
    top = counts.most_common(1)[0][1]
    return round(1.0 - (top / len(agents)), 4)


def compute_metrics(
    *,
    agents: list[AgentState],
    config: RunConfig,
    message_volume: int,
    tokens: int,
    cost_usd: float,
    rounds_completed: int,
    consensus_time: int | None,
    messages: list[SwarmMessage] | None = None,
) -> RunMetrics:
    if config.experiment != "generic":
        from swarm_lab.experiments.runtime import compute_experiment_metrics

        return compute_experiment_metrics(
            agents=agents,
            config=config,
            message_volume=message_volume,
            tokens=tokens,
            cost_usd=cost_usd,
            rounds_completed=rounds_completed,
            consensus_time=consensus_time,
            messages=messages,
        )
    winner = plurality_winner([agent.stance for agent in agents])
    agreed = consensus_reached(agents)
    mean_payoff = round(sum(agent.payoff for agent in agents) / len(agents), 4) if agents else 0.0
    return RunMetrics(
        consensus_time=consensus_time,
        convention_winner=winner if agreed or winner else None,
        message_volume=message_volume,
        free_riding=free_riding_rate(agents, config.incentive),
        task_success=agreed,
        polarization=polarization(agents),
        cost_usd=cost_usd,
        tokens=tokens,
        rounds_completed=rounds_completed,
        unique_stances=len({agent.stance for agent in agents}),
        mean_payoff=mean_payoff,
    )
