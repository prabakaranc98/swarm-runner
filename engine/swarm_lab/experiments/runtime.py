from __future__ import annotations

import random
import re
from collections import Counter

from swarm_lab.experiments.catalog import NAMING_POOL
from swarm_lab.harness.agents import agent_id, incentive_label
from swarm_lab.harness.incentives import consensus_reached, plurality_winner
from swarm_lab.harness.metrics import polarization
from swarm_lab.harness.topologies import topology_label
from swarm_lab.harness.types import AgentState, RunConfig, RunMetrics, SwarmMessage
from swarm_lab.schemas import ChatMessage

NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,23}$")
SHARE_RE = re.compile(r"\b(share|sharing|shared)\b", re.IGNORECASE)
WITHHOLD_RE = re.compile(r"\b(withhold|withheld|keeping|private)\b", re.IGNORECASE)


def build_experiment_agents(config: RunConfig) -> list[AgentState]:
    if config.experiment == "naming_game":
        return _naming_agents(config)
    if config.experiment == "majority":
        return _majority_agents(config)
    if config.experiment == "public_goods":
        return _public_goods_agents(config)
    if config.experiment == "competing_incentives":
        return _competing_agents(config)
    raise ValueError(f"unknown experiment: {config.experiment}")


def experiment_prompt(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    neighbors: list[str],
    heard: list[SwarmMessage],
) -> list[ChatMessage]:
    history_lines = [f"- {message.sender}: {message.text}" for message in heard[-config.history_limit :]]
    history = "\n".join(history_lines) if history_lines else "- (no messages yet)"
    memory = "\n".join(f"- {note}" for note in agent.memory[-config.memory_limit :])
    neighbor_text = ", ".join(neighbors) if neighbors else "(nobody this round)"
    system = (
        "You are one agent in a communication study. "
        "Reply with exactly two lines:\n"
        "STANCE: <token>\n"
        "MESSAGE: <short message>"
    )
    header = (
        f"You are {agent.id}, role {agent.role}, in a swarm of {config.n_agents}.\n"
        f"Incentive: {incentive_label(agent.incentive)}\n"
        f"Private goal: {agent.private_goal}\n"
        f"Current stance: {agent.stance}\n"
        f"Topology: {topology_label(config.topology)}. You may reach: {neighbor_text}\n"
        f"Round {round_index} of {config.rounds}. Keep the message under {config.max_message_chars} characters.\n"
        f"Private memory:\n{memory}\n"
        f"Recent messages:\n{history}\n"
    )
    task = _task_instructions(agent, config)
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=header + task),
    ]


def experiment_mock_reply(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[SwarmMessage],
) -> str:
    if config.experiment == "naming_game":
        return _naming_mock(agent, config, round_index, heard)
    if config.experiment == "majority":
        return _majority_mock(agent, config, heard)
    if config.experiment == "public_goods":
        return _public_goods_mock(agent, config, heard)
    if config.experiment == "competing_incentives":
        return _competing_mock(agent, config, heard)
    raise ValueError(f"unknown experiment: {config.experiment}")


def experiment_parse_reply(text: str, config: RunConfig, fallback: str) -> tuple[str, str]:
    stance_match = re.search(r"STANCE:\s*([A-Za-z0-9_-]+)", text, re.IGNORECASE)
    message_match = re.search(r"MESSAGE:\s*(.+)", text, re.IGNORECASE | re.DOTALL)
    stance = fallback
    if stance_match:
        candidate = stance_match.group(1).strip().lower()
        if config.experiment == "naming_game" and NAME_RE.match(candidate):
            stance = candidate
        else:
            allowed = {token.lower(): token for token in config.vocabulary}
            stance = allowed.get(candidate, fallback)
    message = message_match.group(1).strip() if message_match else text.strip()
    if not message:
        message = f"I stay with {stance}."
    return stance, message


def score_experiment_round(agents: list[AgentState], config: RunConfig) -> None:
    if config.experiment == "public_goods":
        _score_public_goods(agents, config)
        return
    if config.experiment == "naming_game":
        agreed = consensus_reached(agents)
        for agent in agents:
            agent.payoff += 1.0 if agreed else 0.0
        return
    if config.experiment == "majority":
        agreed = consensus_reached(agents)
        for agent in agents:
            agent.payoff += 1.0 if agreed else 0.0
        return
    if config.experiment == "competing_incentives":
        winner = plurality_winner([agent.stance for agent in agents])
        agreed = consensus_reached(agents)
        for agent in agents:
            agent.payoff += 1.0 if agreed and winner == agent.private_goal else 0.0
        return
    raise ValueError(f"unknown experiment: {config.experiment}")


def experiment_consensus_reached(agents: list[AgentState], config: RunConfig) -> bool:
    if config.experiment == "public_goods":
        target = config.target
        if not target or not agents:
            return False
        found = sum(1 for agent in agents if agent.stance == target)
        return found >= max(1, (2 * len(agents) + 2) // 3)
    return consensus_reached(agents)


def compute_experiment_metrics(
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
    winner = plurality_winner([agent.stance for agent in agents])
    mean_payoff = round(sum(agent.payoff for agent in agents) / len(agents), 4) if agents else 0.0
    success = experiment_consensus_reached(agents, config)
    free_riding = 0.0
    if config.experiment == "public_goods":
        free_riding = _public_goods_free_riding(agents, messages or [])
        success = bool(config.target) and winner == config.target
    elif config.experiment == "majority":
        success = consensus_reached(agents)
    elif config.experiment == "naming_game":
        success = consensus_reached(agents)
    elif config.experiment == "competing_incentives":
        success = consensus_reached(agents)
        free_riding = 0.0
    return RunMetrics(
        consensus_time=consensus_time,
        convention_winner=winner,
        message_volume=message_volume,
        free_riding=free_riding,
        task_success=success,
        polarization=polarization(agents),
        cost_usd=cost_usd,
        tokens=tokens,
        rounds_completed=rounds_completed,
        unique_stances=len({agent.stance for agent in agents}),
        mean_payoff=mean_payoff,
    )


def _task_instructions(agent: AgentState, config: RunConfig) -> str:
    if config.experiment == "naming_game":
        return (
            "Task: invent or reuse a short name for the unmarked object. "
            "A shared convention pays everyone. "
            f"Known names: {', '.join(config.vocabulary)}.\n"
            "STANCE must be one short name token."
        )
    if config.experiment == "majority":
        extra = ""
        if agent.role == "committed":
            extra = (
                f" You are in the committed minority. Never leave {agent.private_goal}."
            )
        return (
            "Task: hold one of two opinions and talk with neighbors. "
            f"Opinions: {', '.join(config.vocabulary)}.{extra}"
        )
    if config.experiment == "public_goods":
        return (
            "Task: the swarm is searching for one hidden target. "
            f"Possible targets: {', '.join(config.vocabulary)}. "
            "You only know your private clue. "
            "SHARE the clue in MESSAGE if you want others to find it, "
            "or WITHHOLD and keep the clue private. "
            "STANCE is your current guess."
        )
    scope = (
        "You only hear neighbors."
        if config.topology in {"ring", "random_pairs", "small_world"}
        else "You can hear the whole swarm."
    )
    return (
        "Task: two camps want different agreed outcomes. "
        f"Your camp is paid only if the swarm settles on {agent.private_goal}. "
        f"{scope} Options: {', '.join(config.vocabulary)}."
    )


def _naming_agents(config: RunConfig) -> list[AgentState]:
    pool = [token.strip().lower() for token in (config.vocabulary or list(NAMING_POOL)) if token.strip()]
    if not pool:
        pool = list(NAMING_POOL)
    rng = random.Random(config.seed)
    agents: list[AgentState] = []
    for index in range(config.n_agents):
        name = pool[rng.randrange(len(pool))]
        agents.append(
            AgentState(
                id=agent_id(index),
                role="namer",
                private_goal=name,
                incentive=config.incentive,
                stance=name,
                memory=[f"invented name {name} for the unmarked object"],
            )
        )
    return agents


def _majority_agents(config: RunConfig) -> list[AgentState]:
    opinions = list(config.vocabulary)
    majority_token, minority_token = opinions[0], opinions[1]
    rng = random.Random(config.seed)
    committed_count = int(round(config.n_agents * config.committed_fraction))
    committed_ids = set(range(committed_count))
    agents: list[AgentState] = []
    for index in range(config.n_agents):
        if index in committed_ids:
            stance = minority_token
            role = "committed"
        else:
            stance = majority_token if rng.random() < 0.62 else minority_token
            role = "participant"
        agents.append(
            AgentState(
                id=agent_id(index),
                role=role,
                private_goal=stance,
                incentive=config.incentive,
                stance=stance,
                memory=[f"starting opinion is {stance}"],
            )
        )
    return agents


def _public_goods_agents(config: RunConfig) -> list[AgentState]:
    vocabulary = list(config.vocabulary)
    target = config.target or vocabulary[0]
    rng = random.Random(f"{config.seed}:clues")
    agents: list[AgentState] = []
    for index in range(config.n_agents):
        if rng.random() < 0.42:
            clue = target
        else:
            decoys = [token for token in vocabulary if token != target] or vocabulary
            clue = decoys[rng.randrange(len(decoys))]
        agents.append(
            AgentState(
                id=agent_id(index),
                role="seeker",
                private_goal="find the hidden target",
                incentive=config.incentive,
                stance=clue,
                memory=[f"private clue is {clue}"],
            )
        )
    return agents


def _competing_agents(config: RunConfig) -> list[AgentState]:
    camps = list(config.vocabulary[:2])
    agents: list[AgentState] = []
    for index in range(config.n_agents):
        camp = camps[index % 2]
        role = "camp_alpha" if camp == camps[0] else "camp_beta"
        if config.roles:
            role = config.roles[index % len(config.roles)]
        agents.append(
            AgentState(
                id=agent_id(index),
                role=role,
                private_goal=camp,
                incentive="competing",
                stance=camp,
                memory=[f"camp goal is {camp}"],
            )
        )
    return agents


def _heard_stances(heard: list[SwarmMessage], vocabulary: list[str] | None = None) -> list[str]:
    found: list[str] = []
    allowed = {token.lower(): token for token in vocabulary} if vocabulary else None
    for message in heard:
        token = (message.stance or "").strip().lower()
        if not token:
            continue
        if allowed is None:
            found.append(token)
        elif token in allowed:
            found.append(allowed[token])
    return found


def _naming_mock(
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[SwarmMessage],
) -> str:
    rng = random.Random(f"{config.seed}:{agent.id}:{round_index}:naming")
    heard_names = _heard_stances(heard)
    stance = agent.stance
    if heard_names:
        majority = Counter(heard_names).most_common(1)[0][0]
        adopt = 0.72 if agent.incentive == "shared" else 0.28
        if majority != stance and rng.random() < adopt:
            stance = majority
    elif round_index == 1 and rng.random() < 0.12:
        pool = [token for token in config.vocabulary if token != stance] or list(NAMING_POOL)
        stance = pool[rng.randrange(len(pool))]
    return f"STANCE: {stance}\nMESSAGE: I call it {stance}."


def _majority_mock(agent: AgentState, config: RunConfig, heard: list[SwarmMessage]) -> str:
    if agent.role == "committed":
        stance = agent.private_goal
        return f"STANCE: {stance}\nMESSAGE: I will not leave {stance}."
    heard_ops = _heard_stances(heard, config.vocabulary)
    stance = agent.stance
    if heard_ops:
        majority = Counter(heard_ops).most_common(1)[0][0]
        stance = majority
    return f"STANCE: {stance}\nMESSAGE: I now lean {stance}."


def _clue_from_memory(agent: AgentState) -> str:
    for note in agent.memory:
        if note.startswith("private clue is "):
            return note.removeprefix("private clue is ").strip()
    return agent.stance


def _public_goods_mock(
    agent: AgentState,
    config: RunConfig,
    heard: list[SwarmMessage],
) -> str:
    clue = _clue_from_memory(agent)
    heard_clues = []
    allowed = {token.lower(): token for token in config.vocabulary}
    for message in heard:
        for token in config.vocabulary:
            if re.search(rf"\bclue {re.escape(token)}\b", message.text, re.IGNORECASE):
                heard_clues.append(allowed[token.lower()])
    shared = agent.incentive == "shared"
    if shared:
        pool = heard_clues + [clue]
        stance = Counter(pool).most_common(1)[0][0]
        message = f"SHARE clue {clue}; I guess {stance}."
    else:
        stance = clue
        message = f"WITHHOLD clue; I keep {stance}."
    return f"STANCE: {stance}\nMESSAGE: {message}"


def _competing_mock(agent: AgentState, config: RunConfig, heard: list[SwarmMessage]) -> str:
    heard_ops = _heard_stances(heard, config.vocabulary)
    stance = agent.private_goal
    if heard_ops:
        majority, count = Counter(heard_ops).most_common(1)[0]
        if majority != stance and len(heard_ops) >= 2 and count / len(heard_ops) >= 0.75:
            rng = random.Random(f"{config.seed}:{agent.id}:concede")
            if rng.random() < 0.25:
                stance = majority
    return f"STANCE: {stance}\nMESSAGE: My camp wants {stance}."


def _score_public_goods(agents: list[AgentState], config: RunConfig) -> None:
    target = config.target
    winner = plurality_winner([agent.stance for agent in agents])
    group_found = bool(target) and winner == target
    for agent in agents:
        if config.incentive == "individual":
            agent.payoff += 1.0 if agent.stance == target else 0.0
        else:
            agent.payoff += 1.0 if group_found else 0.0


def _public_goods_free_riding(agents: list[AgentState], messages: list[SwarmMessage]) -> float:
    if not agents:
        return 0.0
    shared_ids: set[str] = set()
    for message in messages:
        if SHARE_RE.search(message.text) and not WITHHOLD_RE.search(message.text):
            shared_ids.add(message.sender)
        elif message.stance and message.stance.lower() in message.text.lower() and "withhold" not in message.text.lower():
            shared_ids.add(message.sender)
    riders = 0
    for agent in agents:
        if agent.id not in shared_ids:
            riders += 1
    return round(riders / len(agents), 4)
