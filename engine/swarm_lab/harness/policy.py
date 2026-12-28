from __future__ import annotations

import asyncio
import random
import re
from collections import Counter

from swarm_lab.harness.agents import incentive_label
from swarm_lab.harness.topologies import topology_label
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.schemas import ChatMessage, CompletionResult

STANCE_RE = re.compile(r"STANCE:\s*([A-Za-z0-9_-]+)", re.IGNORECASE)
MESSAGE_RE = re.compile(r"MESSAGE:\s*(.+)", re.IGNORECASE | re.DOTALL)


def truncate(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 1)].rstrip() + "…"


def parse_reply(
    text: str,
    vocabulary: list[str],
    fallback: str,
    config: RunConfig | None = None,
) -> tuple[str, str]:
    if config is not None and config.experiment != "generic":
        from swarm_lab.experiments.runtime import experiment_parse_reply

        return experiment_parse_reply(text, config, fallback)

    stance_match = STANCE_RE.search(text)
    message_match = MESSAGE_RE.search(text)
    stance = fallback
    if stance_match:
        candidate = stance_match.group(1).strip().lower()
        allowed = {token.lower(): token for token in vocabulary}
        stance = allowed.get(candidate, fallback)
    message = message_match.group(1).strip() if message_match else text.strip()
    if not message:
        message = f"I stay with {stance}."
    return stance, message


def heard_tokens(messages: list[SwarmMessage], vocabulary: list[str]) -> list[str]:
    allowed = {token.lower(): token for token in vocabulary}
    found: list[str] = []
    for message in messages:
        if message.stance and message.stance.lower() in allowed:
            found.append(allowed[message.stance.lower()])
            continue
        for token in vocabulary:
            if re.search(rf"\b{re.escape(token)}\b", message.text, re.IGNORECASE):
                found.append(token)
    return found


def build_prompt(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    neighbors: list[str],
    heard: list[SwarmMessage],
) -> list[ChatMessage]:
    history_lines = []
    for message in heard[-config.history_limit :]:
        history_lines.append(f"- {message.sender}: {message.text}")
    history = "\n".join(history_lines) if history_lines else "- (no messages yet)"
    memory = "\n".join(f"- {note}" for note in agent.memory[-config.memory_limit :])
    neighbor_text = ", ".join(neighbors) if neighbors else "(nobody this round)"
    system = (
        "You are one agent in a communication study. "
        "Reply with exactly two lines:\n"
        "STANCE: <one vocabulary token>\n"
        "MESSAGE: <short message>"
    )
    user = (
        f"You are {agent.id}, role {agent.role}, in a swarm of {config.n_agents}.\n"
        f"Incentive: {incentive_label(agent.incentive)}\n"
        f"Private goal: {agent.private_goal}\n"
        f"Current stance: {agent.stance}\n"
        f"Vocabulary: {', '.join(config.vocabulary)}\n"
        f"Topology: {topology_label(config.topology)}. You may reach: {neighbor_text}\n"
        f"Round {round_index} of {config.rounds}. Keep the message under {config.max_message_chars} characters.\n"
        f"Private memory:\n{memory}\n"
        f"Recent messages:\n{history}\n"
    )
    if config.experiment != "generic":
        from swarm_lab.experiments.runtime import experiment_prompt

        return experiment_prompt(
            agent=agent,
            config=config,
            round_index=round_index,
            neighbors=neighbors,
            heard=heard,
        )
    return [
        ChatMessage(role="system", content=system),
        ChatMessage(role="user", content=user),
    ]


def mock_reply(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[SwarmMessage],
) -> str:
    if config.experiment != "generic":
        from swarm_lab.experiments.runtime import experiment_mock_reply

        return experiment_mock_reply(
            agent=agent,
            config=config,
            round_index=round_index,
            heard=heard,
        )

    rng = random.Random(f"{config.seed}:{agent.id}:{round_index}:{agent.incentive}")
    tokens = heard_tokens(heard, config.vocabulary)
    majority = None
    if tokens:
        majority = Counter(tokens).most_common(1)[0][0]

    stance = agent.stance
    if agent.incentive == "shared" and majority:
        stance = majority
    elif agent.incentive == "competing":
        if majority and majority != agent.private_goal and tokens.count(majority) >= max(2, len(tokens) - 1):
            stance = majority if rng.random() < 0.35 else agent.private_goal
        else:
            stance = agent.private_goal
    else:
        if majority and majority != agent.private_goal and rng.random() < 0.08:
            stance = majority
        else:
            stance = agent.private_goal

    message = f"I call it {stance}."
    if agent.incentive == "shared":
        message = f"Can we settle on {stance}?"
    elif agent.incentive == "competing":
        message = f"My side prefers {stance}."
    return f"STANCE: {stance}\nMESSAGE: {message}"


async def complete_with_backoff(
    provider: ChatProvider,
    messages: list[ChatMessage],
    *,
    model: str | None,
    max_tokens: int,
    attempts: int,
) -> CompletionResult:
    delay = 0.4
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return await provider.complete(messages, model=model, max_tokens=max_tokens)
        except ProviderError as exc:
            last_error = exc
            text = str(exc).lower()
            retryable = any(token in text for token in ("rate", "429", "timeout", "temporar", "unavailable"))
            if not retryable or attempt == attempts - 1:
                raise
            await asyncio.sleep(delay)
            delay *= 2
    raise ProviderError(str(last_error) if last_error else "provider failed")
