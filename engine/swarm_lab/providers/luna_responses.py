"""Stateless, counted Luna Responses requests for opt-in strict capstone runs."""

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply, await_generate_deadline
from swarm_lab.schemas import ChatMessage, CompletionResult

LUNA_MODEL = "gpt-6-luna"
MIN_OUTPUT = 16
LAB_MAX_OUTPUT = 4_096
# Keep the adapter in the Standard short-input rate band. This is checked
# against the provider count, never against a local character/token estimate.
STANDARD_MAX_INPUT = 272_000
RESPONSES_URL = "https://api.openai.com/v1/responses"


@dataclass(frozen=True)
class LunaRequest:
    count_body: bytes
    create_body: bytes


@dataclass(frozen=True)
class CountReply:
    input_tokens: int | None
    request_id: str | None


def prepare(messages: list[ChatMessage], max_tokens: int) -> LunaRequest:
    if not messages or not MIN_OUTPUT <= max_tokens <= LAB_MAX_OUTPUT:
        raise ProviderError("Invalid Luna Responses request")
    # Snapshot all context once. System messages carry instructions on both
    # routes. No hosted tools, previous responses, or mutable conversations.
    # https://developers.openai.com/api/docs/guides/token-counting
    def encode(payload: dict[str, Any]) -> bytes:
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("ascii")

    counted = {
        "model": LUNA_MODEL,
        "input": [message.model_dump() for message in messages],
        "reasoning": {"effort": "none"},
        "truncation": "disabled",
    }
    return LunaRequest(
        count_body=encode(counted),
        create_body=encode({
            **counted,
            "max_output_tokens": max_tokens,  # Includes visible output and reasoning.
            "service_tier": "default",
            "store": False,
            "stream": False,
            "background": False,
        }),
    )


async def _post(
    path: str, api_key: str, payload: bytes, *, wall_clock: bool = False,
) -> tuple[bool, dict[str, Any], str | None]:
    try:
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(retries=0),
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(120.0, connect=10.0),
        ) as client:
            posted = client.post(
                RESPONSES_URL + path,
                content=payload,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            )
            # Count stays on the httpx inactivity wait. Generate also has a
            # wall-clock deadline because the 120s value is not a total timeout.
            response = (
                await await_generate_deadline(posted, label="Luna Responses")
                if wall_clock
                else await posted
            )
    except ProviderError:
        raise
    except httpx.HTTPError as exc:
        raise ProviderError(f"Luna Responses transport failed ({type(exc).__name__})") from exc
    try:
        body = response.json()
    except ValueError:
        body = None
    return response.is_success, body if isinstance(body, dict) else {}, response.headers.get("x-request-id")


async def count(api_key: str, request: LunaRequest) -> CountReply:
    # https://help.openai.com/en/articles/4936856-what-are-tokens-and-how-to-count-them
    ok, body, request_id = await _post("/input_tokens", api_key, request.count_body)
    tokens = body.get("input_tokens")
    if (
        not ok or body.get("object") != "response.input_tokens"
        or type(tokens) is not int or tokens <= 0
        or ("model" in body and body["model"] != LUNA_MODEL)
    ):
        return CountReply(None, request_id)
    return CountReply(tokens, request_id)


def _usage(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, dict):
        return None
    inp, out, total = (value.get(key) for key in ("input_tokens", "output_tokens", "total_tokens"))
    if any(type(n) is not int or n < 0 for n in (inp, out, total)) or inp + out != total:
        return None
    return inp, out


async def generate(api_key: str, request: LunaRequest) -> AttemptReply:
    started = time.perf_counter()
    ok, body, request_id = await _post("", api_key, request.create_body, wall_clock=True)
    model = body.get("model")
    model = model if isinstance(model, str) else None
    response_id = body.get("id")
    request_id = request_id or (response_id if isinstance(response_id, str) else None)
    usage = _usage(body.get("usage"))
    completion = None
    contract_error = None
    if ok and body.get("service_tier") != "default":
        contract_error = "Luna Responses did not confirm the requested Standard service tier"
    details = body["usage"].get("output_tokens_details") if usage is not None else None
    if isinstance(details, dict) and "reasoning_tokens" in details:
        reasoning = details["reasoning_tokens"]
        if type(reasoning) is not int or not 0 <= reasoning <= usage[1]:
            contract_error = "Luna Responses reported invalid reasoning usage"
    status = body.get("status")
    incomplete = body.get("incomplete_details")
    truncated = (
        status == "incomplete" and isinstance(incomplete, dict)
        and incomplete.get("reason") == "max_output_tokens"
    )
    if ok and usage is not None and model and not contract_error and body.get("object") == "response":
        items = body.get("output")
        # A partial length-limited reply is allowed to trigger a separately
        # counted/admitted recovery; other failures have no usable completion.
        if (status == "completed" or truncated) and isinstance(items, list):
            parts = [
                part["text"]
                for item in items
                if isinstance(item, dict) and item.get("type") == "message" and item.get("role") == "assistant"
                and isinstance(item.get("content"), list)
                for part in item["content"]
                if isinstance(part, dict) and part.get("type") == "output_text" and isinstance(part.get("text"), str)
            ]
            if parts or truncated:
                completion = CompletionResult(
                    text="".join(parts), provider="openai", model=model,
                    input_tokens=usage[0], output_tokens=usage[1],
                    latency_ms=round((time.perf_counter() - started) * 1000, 2),
                    finish_reason="length" if truncated else "stop",
                )
    return AttemptReply(model, usage, request_id, completion, contract_error)
