"""Provider-backed, single-attempt Chat Completions for strict runs."""

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx

from swarm_lab.providers.base import ProviderError
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderName

# httpx read/write/pool values are inactivity waits. A received chunk resets
# them, so a hung generate needs this separate wall-clock deadline.
GENERATE_WALL_CLOCK_S = 120.0


async def await_generate_deadline(awaitable: Any, *, label: str) -> Any:
    """Fail a hung generate near GENERATE_WALL_CLOCK_S even if bytes keep arriving."""
    try:
        return await asyncio.wait_for(awaitable, timeout=GENERATE_WALL_CLOCK_S)
    except TimeoutError as exc:
        raise ProviderError(f"{label} transport failed (TimeoutException)") from exc


@dataclass(frozen=True)
class AttemptReply:
    model: str | None
    usage: tuple[int, int] | None
    request_id: str | None
    completion: CompletionResult | None
    contract_error: str | None = None


# Use the whole documented context instead of a local prompt count. For
# OpenAI reserve requested output on top: the guide allows output truncation
# at the context edge, while max_completion_tokens bounds generated output.
# https://developers.openai.com/api/docs/guides/conversation-state#managing-the-context-window
# https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
# https://developers.openai.com/api/docs/models/gpt-4o (128,000; capstone requests at most 4,096).
# Mistral constrains prompt + max_tokens to the context:
# https://docs.mistral.ai/api/endpoint/chat
# https://docs.mistral.ai/models/mistral-small-4-0-26-03 (256K, rounded up to 256 * 1024).
# Only exact snapshot IDs are accepted; do not extend this to aliases by inference.
BOUNDS = {
    ("openai", "gpt-4o-2024-08-06"): (128_000, 4_096),
    ("mistral", "mistral-small-2603"): (256 * 1024, 4_096),
}


def strict_context_bound(provider: ProviderName, model: str | None, max_tokens: int) -> int | None:
    bounds = BOUNDS.get((provider, model))
    if bounds is None or not 0 < max_tokens <= bounds[1]:
        return None
    return bounds[0] + (max_tokens if provider == "openai" else 0)


def _usage(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, dict):
        return None
    inp, out, total = (value.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    if any(type(n) is not int or n < 0 for n in (inp, out, total)) or total != inp + out:
        return None
    return inp, out


async def chat_once(
    provider: ProviderName,
    api_key: str | None,
    messages: list[ChatMessage],
    *,
    model: str,
    max_tokens: int,
) -> AttemptReply:
    if not api_key or strict_context_bound(provider, model, max_tokens) is None:
        raise ProviderError("Verified single-attempt backend unavailable")
    openai = provider == "openai"
    url = (
        "https://api.openai.com/v1/chat/completions"
        if openai
        else "https://api.mistral.ai/v1/chat/completions"
    )
    payload: dict[str, Any] = {
        "model": model,
        "messages": [message.model_dump() for message in messages],
        "n": 1,
        "stream": False,
        "max_completion_tokens" if openai else "max_tokens": max_tokens,
    }
    if openai:
        # Pin Standard processing. Omitting this uses project "auto", which can
        # follow a Fast project setting and leave the Standard dollar ceiling.
        payload["service_tier"] = "default"
    else:
        payload["reasoning_effort"] = "none"
    try:
        # No SDK retries, redirects, environment proxies, or alternate host.
        # The 120s httpx value is an inactivity wait, not a total deadline.
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(retries=0),
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(120.0, connect=10.0),
        ) as client:
            response = await await_generate_deadline(
                client.post(url, json=payload, headers={"Authorization": f"Bearer {api_key}"}),
                label=provider,
            )
    except ProviderError:
        raise
    except httpx.HTTPError as exc:
        raise ProviderError(f"{provider} transport failed ({type(exc).__name__})") from exc

    request_id = response.headers.get("x-request-id")
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return AttemptReply(None, None, request_id, None)
    if not request_id and isinstance(body.get("id"), str):
        request_id = body["id"]
    actual_model = body.get("model")
    actual_model = actual_model if isinstance(actual_model, str) else None
    usage = _usage(body.get("usage"))
    reported_tier = body.get("service_tier")
    if provider == "openai" and reported_tier not in {None, "default"}:
        return AttemptReply(actual_model, usage, request_id, None)
    completion = None
    choices = body.get("choices")
    if response.is_success and isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict):
        choice = choices[0]
        message = choice.get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if isinstance(text, list):
            parts = [part.get("text") for part in text if isinstance(part, dict) and part.get("type") == "text"]
            text = "".join(parts) if parts and all(isinstance(part, str) for part in parts) else None
        if isinstance(text, str) and actual_model is not None and usage is not None:
            completion = CompletionResult(
                text=text,
                provider=provider,
                model=actual_model,
                input_tokens=usage[0],
                output_tokens=usage[1],
                latency_ms=round(response.elapsed.total_seconds() * 1000, 2),
                finish_reason=choice.get("finish_reason") if isinstance(choice.get("finish_reason"), str) else None,
            )
    return AttemptReply(actual_model, usage, request_id, completion)
