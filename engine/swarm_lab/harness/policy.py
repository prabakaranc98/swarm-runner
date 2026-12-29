from __future__ import annotations

import asyncio
import random
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from swarm_lab.harness.agents import incentive_label
from swarm_lab.harness.topologies import topology_label
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.schemas import ChatMessage, CompletionResult

# Optional leftovers from older runs. New prompts never ask for these labels.
STANCE_RE = re.compile(r"STANCE:\s*([A-Za-z0-9_-]+)", re.IGNORECASE)
MESSAGE_RE = re.compile(r"MESSAGE:\s*(.+)", re.IGNORECASE | re.DOTALL)
REASONING_RE = re.compile(r"^REASONING:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
STANCE_LINE_RE = re.compile(r"^STANCE:\s*[A-Za-z0-9_-]+\s*$", re.IGNORECASE)
MESSAGE_LINE_RE = re.compile(r"^MESSAGE:\s*", re.IGNORECASE)

CONVERSATION_INSTRUCTIONS = (
    "You are one participant in a collective. Talk the way a real group would: "
    "ask questions, disagree, propose a next step, answer what you heard, "
    "and change your mind when the conversation moves you. "
    "Write ordinary speech. There is no required reply format."
)


@dataclass(frozen=True)
class ParsedReply:
    stance: str
    message: str
    reasoning: str = ""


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
    parsed = parse_agent_reply(text, vocabulary, fallback, config)
    return parsed.stance, parsed.message


def parse_agent_reply(
    text: str,
    vocabulary: list[str],
    fallback: str,
    config: RunConfig | None = None,
) -> ParsedReply:
    if config is not None and config.experiment != "generic":
        from swarm_lab.experiments.runtime import experiment_parse_reply

        return experiment_parse_reply(text, config, fallback)
    return interpret_utterance(text, vocabulary=vocabulary, fallback=fallback, naming=False)


def interpret_utterance(
    text: str,
    *,
    vocabulary: list[str],
    fallback: str,
    naming: bool = False,
) -> ParsedReply:
    """Keep the spoken words. Infer a stance later from what was said."""
    message = public_speech(text)
    stance = infer_stance(text, vocabulary=vocabulary, fallback=fallback, naming=naming)
    reasoning = ""
    reasoning_match = REASONING_RE.search(text)
    if reasoning_match:
        reasoning = reasoning_match.group(1).strip()
    if not message:
        message = fallback
    return ParsedReply(stance=stance, message=message, reasoning=reasoning)


def public_speech(text: str) -> str:
    message_match = MESSAGE_RE.search(text)
    source = message_match.group(1) if message_match else text
    kept: list[str] = []
    for raw in source.splitlines():
        line = raw.strip()
        if not line:
            continue
        if REASONING_RE.match(line) or STANCE_LINE_RE.match(line):
            continue
        kept.append(MESSAGE_LINE_RE.sub("", line).strip())
    spoken = " ".join(part for part in kept if part).strip()
    return spoken or " ".join(text.split())


def infer_stance(
    text: str,
    *,
    vocabulary: list[str],
    fallback: str,
    naming: bool = False,
) -> str:
    labeled = STANCE_RE.search(text)
    if labeled:
        candidate = labeled.group(1).strip().lower()
        if naming:
            return candidate
        allowed = {token.lower(): token for token in vocabulary}
        if candidate in allowed:
            return allowed[candidate]
    spoken = public_speech(text)
    committed = _committed_token(spoken, vocabulary)
    if committed:
        return committed
    found: list[tuple[int, str]] = []
    for token in vocabulary:
        for match in re.finditer(rf"\b{re.escape(token)}\b", spoken, re.IGNORECASE):
            found.append((match.start(), token))
    if found:
        found.sort()
        return found[-1][1]
    if naming:
        words = re.findall(r"\b[a-z][a-z0-9_-]{1,23}\b", spoken.lower())
        if words:
            return words[-1]
    return fallback


def _committed_token(spoken: str, vocabulary: list[str]) -> str | None:
    if not vocabulary:
        return None
    names = "|".join(re.escape(token) for token in sorted(vocabulary, key=len, reverse=True))
    pattern = re.compile(
        rf"(?:switching to|moving to|settle on|call(?:ing)?(?: the object)?|lean(?:ing)?|"
        rf"guess(?: the target is)?|target is|wants?|prefer(?:s)?|leave)\s+(?:the object\s+)?({names})\b",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(spoken))
    if not matches:
        return None
    candidate = matches[-1].group(1)
    allowed = {token.lower(): token for token in vocabulary}
    return allowed.get(candidate.lower())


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
    system = CONVERSATION_INSTRUCTIONS
    user = (
        f"You are {agent.id}, role {agent.role}, in a swarm of {config.n_agents}.\n"
        f"Incentive: {incentive_label(agent.incentive)}\n"
        f"Private goal: {agent.private_goal}\n"
        f"What you currently lean toward: {agent.stance}\n"
        f"Words in play: {', '.join(config.vocabulary)}\n"
        f"Topology: {topology_label(config.topology)}. You may reach: {neighbor_text}\n"
        f"Round {round_index} of {config.rounds}. Keep the message under {config.max_message_chars} characters.\n"
        f"Private memory:\n{memory}\n"
        f"Recent messages:\n{history}\n"
        "Say what you want the others to hear."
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

    if agent.incentive == "shared":
        return f"Can we settle on {stance}? That is what I am hearing most."
    if agent.incentive == "competing":
        return f"My side still prefers {stance}. What are you hearing?"
    return f"I still call it {stance}."


async def complete_admitted(
    provider: ChatProvider,
    messages: list[ChatMessage],
    *,
    model: str | None,
    max_tokens: int,
    attempts: int,
    budget: Any,
    lock: asyncio.Lock,
    provider_name: str,
    should_stop: Any = None,
) -> CompletionResult | None:
    """Reserve prompt plus allowed completion before the provider is called.

    Returns None when the remaining budget cannot admit the call. Pending
    reservations wait instead of marking the budget exhausted. Reported usage
    is committed even if later handling fails. A provider error releases the
    reservation when no usage was returned.
    """
    from swarm_lab.harness.budget import estimate_call_reservation, token_cost

    reserved_tokens, reserved_cost = estimate_call_reservation(
        messages,
        max_tokens=max_tokens,
        provider=provider_name,
        model=model,
    )
    reservation_id: str | None = None
    while reservation_id is None:
        if should_stop is not None and should_stop():
            return None
        async with lock:
            reservation_id, status = budget.try_reserve(reserved_tokens, reserved_cost)
            if status == "exhausted":
                return None
        if reservation_id is None:
            await asyncio.sleep(0.005)
    try:
        result = await complete_with_backoff(
            provider,
            messages,
            model=model,
            max_tokens=max_tokens,
            attempts=attempts,
        )
    except Exception:
        async with lock:
            budget.release(reservation_id)
        raise
    actual_tokens = result.input_tokens + result.output_tokens
    actual_cost = token_cost(provider_name, result.input_tokens, result.output_tokens, result.model or model)
    async with lock:
        budget.commit(reservation_id, actual_tokens, actual_cost, result.model or model)
    return result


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
