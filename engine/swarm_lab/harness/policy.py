from __future__ import annotations

import asyncio
import random
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from swarm_lab.harness.agents import incentive_label
from swarm_lab.harness.structured_reply import string_fields
from swarm_lab.harness.topologies import topology_label
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage
from swarm_lab.providers import luna_responses
from swarm_lab.providers.base import ChatProvider, ProviderError, UsageUnknown
from swarm_lab.providers.bounded import await_generate_deadline
from swarm_lab.schemas import ChatMessage, CompletionResult

TIMEOUT_FAILURES = frozenset({
    "ReadTimeout", "TimeoutException", "ConnectTimeout", "PoolTimeout", "WriteTimeout",
})


def is_generation_timeout(error: BaseException | str | None) -> bool:
    text = str(error or "")
    name = type(error).__name__ if isinstance(error, BaseException) else text
    return name in TIMEOUT_FAILURES or any(token in text for token in TIMEOUT_FAILURES)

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
    "Write ordinary speech."
)


def conversation_instructions(config: RunConfig) -> str:
    if config.context_policy.explicit_decisions:
        return CONVERSATION_INSTRUCTIONS + (
            ' Return only JSON with two string fields, "stance" for your current choice and '
            '"message" for your public words. Only the message is shown to peers. '
            'Use an allowed choice even when discussing alternatives. Keep the message brief.'
        )
    return CONVERSATION_INSTRUCTIONS + " There is no required reply format."


@dataclass(frozen=True)
class ParsedReply:
    stance: str
    message: str
    reasoning: str = ""
    source: str = "inferred"


def parse_decision(text, choices, fallback, *, valid_name=None):
    """Capture the decision separately. Never infer a vote from a comparison or a quoted clue."""
    row = string_fields(text, {"stance", "message"})
    if row:
        value = row["stance"].strip()
        choice = (value if valid_name and valid_name(value) else
                  {v.casefold(): v for v in choices}.get(value.casefold()))
        if choice:
            return ParsedReply(choice, row["message"].strip(), source="explicit")
    return ParsedReply(fallback, "", source="invalid_decision")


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
    if config and config.context_policy.explicit_decisions:
        return parse_decision(text, vocabulary, fallback)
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
    # Without a recognized commitment, ambiguous mentions cannot establish a switch.
    found = {token for token in vocabulary if re.search(rf"\b{re.escape(token)}\b", spoken, re.IGNORECASE)}
    if found:
        return next(iter(found)) if len(found) == 1 else fallback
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
    system = conversation_instructions(config)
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


def validate_counted_luna(provider: ChatProvider, output: int) -> None:
    if not luna_responses.MIN_OUTPUT <= output <= luna_responses.LAB_MAX_OUTPUT:
        raise ProviderError("Luna Responses requires an output limit between 16 and 4096 tokens")
    ready = getattr(provider, "luna_responses_available", None)
    if not (
        provider.name == "openai" and callable(ready) and ready()
        and callable(getattr(provider, "count_luna", None))
        and callable(getattr(provider, "generate_luna", None))
    ):
        raise ProviderError("Luna Responses requires account verification")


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
    attempt_trace: Any = None,
    attempt_context: dict[str, Any] | None = None,
    use_luna_responses: bool = False,
    timeout_retried: bool = False,
) -> CompletionResult | None:
    """Reserve prompt plus allowed completion before generation is called.

    Returns None when the remaining budget cannot admit the call. Pending
    reservations wait instead of marking the budget exhausted. Reported usage
    is committed even if later handling fails. Ordinary runs keep the estimate
    on timeout or cancellation. Strict capstone retains its verified bound.
    """
    from swarm_lab.harness.budget import estimate_call_reservation, rates_for, token_cost

    strict = budget.strict_tokens
    context = {**(attempt_context or {}), "provider": provider.name, "model": model, "max_output_tokens": max_tokens}
    complete_once = None
    counted_input = None
    luna_request = None
    generate_luna = None
    if strict:
        if use_luna_responses and provider.name == "openai" and model == luna_responses.LUNA_MODEL:
            context.update(route="responses", count_id=uuid4().hex)
            try:
                if attempt_trace is None:
                    raise ProviderError("Luna Responses requires a journal")
                validate_counted_luna(provider, max_tokens)
            except ProviderError as exc:
                if attempt_trace is not None:
                    attempt_trace({**context, "state": "denied", "reason": str(exc)})
                raise
            if should_stop is not None and should_stop():
                return None
            if budget.exhausted:
                attempt_trace({**context, "state": "denied", "reason": budget.reason})
                return None
            luna_request = luna_responses.prepare(messages, max_tokens)
            count_luna = getattr(provider, "count_luna")
            generate_luna = getattr(provider, "generate_luna")
            attempt_trace({**context, "state": "count_dispatch"})
            receipt = None
            count_error = None
            try:
                receipt = await count_luna(luna_request)
                counted_input = receipt.input_tokens
                if type(counted_input) is not int or counted_input <= 0:
                    raise ProviderError("Luna Responses did not return a valid input count")
                if counted_input > luna_responses.STANDARD_MAX_INPUT:
                    raise ProviderError("Luna Responses input exceeds the verified Standard pricing band")
            except BaseException as exc:
                count_error = type(exc).__name__
                budget.stop_admission("Luna Responses input preflight failed")
                raise
            finally:
                attempt_trace({
                    **context, "state": "count_settled", "error": count_error,
                    "counted_input_tokens": counted_input,
                    "request_id": receipt.request_id if receipt is not None else None,
                })
            context["counted_input_tokens"] = counted_input
            limit = counted_input + max_tokens
        else:
            bound = getattr(provider, "strict_bound", None)
            complete_once = getattr(provider, "complete_once", None)
            limit = bound(model, max_tokens) if callable(bound) and callable(complete_once) else None
        if type(limit) is not int or limit <= 0 or attempt_trace is None:
            if attempt_trace is not None:
                attempt_trace({**context, "state": "denied", "reason": "unverified provider/model bound"})
            raise ProviderError(f"No verified single-attempt token bound for {provider.name}/{model}")
        reserved_tokens = limit
        in_rate, out_rate = rates_for(provider.name, model)
        reserved_cost = round(reserved_tokens * max(in_rate, out_rate), 8)
    else:
        reserved_tokens, reserved_cost = estimate_call_reservation(
            messages, max_tokens=max_tokens, provider=provider_name, model=model,
        )
    reservation_id: str | None = None
    while reservation_id is None:
        if should_stop is not None and should_stop():
            return None
        async with lock:
            if should_stop is not None and should_stop():
                return None
            reservation_id, status = budget.try_reserve(reserved_tokens, reserved_cost)
            if status == "exhausted":
                if strict:
                    attempt_trace({**context, "state": "denied", "bound_tokens": reserved_tokens, "reason": budget.reason})
                return None
        if reservation_id is None:
            await asyncio.sleep(0.005)
    context.update(
        attempt_id=reservation_id, reserved_tokens=reserved_tokens, reserved_usd=reserved_cost,
        reservation_kind="verified" if strict else "estimated",
    )
    if strict:
        # No await between reserving, journaling and starting the one request.
        # Settling is synchronous so cancellation cannot release an unknown debit.
        context.update(attempt_id=reservation_id, bound_tokens=reserved_tokens)
        try:
            attempt_trace({**context, "state": "dispatch"})
        except BaseException:
            budget.release(reservation_id)
            raise
        reply = None
        failure = None
        timed_out: BaseException | None = None
        try:
            if luna_request is not None:
                reply = await await_generate_deadline(
                    generate_luna(luna_request), label="Luna Responses",
                )
            else:
                reply = await await_generate_deadline(
                    complete_once(messages, model=model, max_tokens=max_tokens),
                    label=provider.name,
                )
        except BaseException as exc:
            failure = type(exc).__name__
            if is_generation_timeout(exc) or is_generation_timeout(failure):
                timed_out = exc
            else:
                raise
        finally:
            known = reply.usage if reply is not None else None
            if known is not None and (len(known) != 2 or any(type(n) is not int or n < 0 for n in known)):
                known = None
            actual_model = reply.model if reply is not None else None
            contract_error = reply.contract_error if reply is not None else None
            violated = bool(contract_error) or (actual_model is not None and actual_model != model)
            if known is None:
                budget.allocate_unknown(reservation_id)
            else:
                inp, out = known
                violated |= inp + out > reserved_tokens or out > max_tokens or actual_model is None
                violated |= counted_input is not None and inp != counted_input
                budget.commit(
                    reservation_id, inp + out,
                    token_cost(provider.name, inp, out, actual_model or model), actual_model or model,
                )
            timed_out_failure = timed_out is not None or is_generation_timeout(failure)
            if violated:
                budget.violate_bound()
            elif (
                luna_request is not None
                and (known is None or reply.completion is None)
                and not timed_out_failure
            ):
                # Close admission before another ready task can dispatch, not
                # only after the runner observes the exception and cancels peers.
                # A generation timeout keeps fail-closed unknown accounting, then
                # allows a bounded retry or a recorded failed turn.
                budget.stop_admission("Luna Responses did not return verifiable generation usage and output")
            attempt_trace({
                **context,
                "state": "settled",
                "usage": "unknown" if known is None else "reported",
                "input_tokens": known[0] if known is not None else None,
                "output_tokens": known[1] if known is not None else None,
                "allocated_unknown_tokens": reserved_tokens if known is None else 0,
                "allocated_unknown_usd": reserved_cost if known is None else 0.0,
                "reported_usd": token_cost(provider.name, *known, actual_model or model) if known is not None else None,
                "request_id": reply.request_id if reply is not None else None,
                "reported_model": actual_model,
                "bound_violated": violated,
                **({"contract_error": contract_error} if contract_error else {}),
                "error": failure or ("invalid or incomplete response" if reply is None or reply.completion is None else None),
            })
        if timed_out is not None:
            can_retry = (
                not timeout_retried
                and attempts > 1
                and not budget.exhausted
                and (should_stop is None or not should_stop())
            )
            if can_retry:
                return await complete_admitted(
                    provider, messages, model=model, max_tokens=max_tokens, attempts=attempts,
                    budget=budget, lock=lock, provider_name=provider_name, should_stop=should_stop,
                    attempt_trace=attempt_trace, attempt_context=attempt_context,
                    use_luna_responses=use_luna_responses, timeout_retried=True,
                )
            raise timed_out
        if violated:
            raise ProviderError(budget.reason)
        if reply is None or reply.completion is None or known is None:
            raise ProviderError("Provider did not return a usable reply with valid usage")
        return reply.completion
    transport_log_error = None

    def record_transport(payload: dict[str, Any]) -> None:
        nonlocal transport_log_error
        if attempt_trace is not None:
            try:
                attempt_trace({**context, **payload})
            except Exception as exc:
                # Settle a known response before surfacing a broken event sink.
                if payload["state"] != "transport_returned":
                    raise
                transport_log_error = exc

    try:
        record_transport({"state": "dispatch"})
    except BaseException:
        budget.release(reservation_id)
        raise
    try:
        result = await complete_with_backoff(
            provider,
            messages,
            model=model,
            max_tokens=max_tokens,
            attempts=attempts,
            record_transport=record_transport if attempt_trace is not None else None,
            should_stop=should_stop,
        )
    except BaseException as exc:
        # A deadline or cancellation after dispatch does not prove that the
        # provider stopped generating. Preserve this attempt's estimate.
        timed_out = is_generation_timeout(exc)
        if timed_out or isinstance(exc, UsageUnknown) or not isinstance(exc, ProviderError):
            budget.allocate_unknown(reservation_id)
        else:
            budget.release(reservation_id)
        try:
            record_transport({"state": "settled", "usage": "unknown",
                              "error": "generation_timeout" if timed_out else type(exc).__name__})
        except Exception as trace_error:
            raise exc from trace_error
        raise
    if result is None:
        budget.allocate_unknown(reservation_id)
        record_transport({"state": "settled", "usage": "unknown", "error": "stopped_before_retry"})
        return None
    actual_tokens = result.input_tokens + result.output_tokens
    actual_cost = token_cost(provider_name, result.input_tokens, result.output_tokens, result.model or model)
    actual_cost = max(actual_cost, result.reported_cost_usd or 0)
    budget.commit(reservation_id, actual_tokens, actual_cost, result.model or model)
    record_transport({
        "state": "settled", "usage": "reported", "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens, "reported_usd": actual_cost, "reported_model": result.model or model,
    })
    if transport_log_error is not None:
        raise transport_log_error
    return result


async def complete_with_backoff(
    provider: ChatProvider,
    messages: list[ChatMessage],
    *,
    model: str | None,
    max_tokens: int,
    attempts: int,
    record_transport: Callable[[dict[str, Any]], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> CompletionResult | None:
    delay = 0.4
    last_error: Exception | None = None
    for attempt in range(attempts):
        if attempt and should_stop is not None and should_stop():
            return None
        if record_transport is not None:
            record_transport({"state": "transport_started", "invocation": attempt + 1})
        try:
            reply = await await_generate_deadline(
                provider.complete(messages, model=model, max_tokens=max_tokens),
                label="Model generation",
            )
        except BaseException as exc:
            if record_transport is not None:
                try:
                    record_transport({"state": "transport_failed", "invocation": attempt + 1,
                                      "error": type(exc).__name__})
                except Exception as trace_error:
                    raise exc from trace_error
            if not isinstance(exc, ProviderError) or isinstance(exc, UsageUnknown) or is_generation_timeout(exc):
                raise
            last_error = exc
            text = str(exc).lower()
            retryable = any(token in text for token in ("rate", "429", "timeout", "temporar", "unavailable"))
            if not retryable or attempt == attempts - 1:
                raise
            await asyncio.sleep(delay)
            delay *= 2
        else:
            if record_transport is not None:
                record_transport({"state": "transport_returned", "invocation": attempt + 1})
            return reply
    raise ProviderError(str(last_error) if last_error else "provider failed")
