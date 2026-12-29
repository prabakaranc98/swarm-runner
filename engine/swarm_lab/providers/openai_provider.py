import time

from openai import AsyncOpenAI

from swarm_lab.config import Settings
from swarm_lab.providers import luna_responses
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply, chat_once, strict_context_bound
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus


class OpenAIProvider:
    name = "openai"

    def __init__(self, settings: Settings) -> None:
        self._api_key = (settings.openai_api_key or "").strip() or None
        self._luna_responses_verified = settings.openai_luna_responses_account_verified
        self.default_model = settings.openai_model
        self._client = AsyncOpenAI(api_key=self._api_key) if self._api_key else None

    def available(self) -> bool:
        return self._client is not None

    def strict_bound(self, model: str | None, max_tokens: int) -> int | None:
        return strict_context_bound("openai", model, max_tokens)

    async def complete_once(
        self, messages: list[ChatMessage], *, model: str, max_tokens: int
    ) -> AttemptReply:
        return await chat_once("openai", self._api_key, messages, model=model, max_tokens=max_tokens)

    def luna_responses_available(self) -> bool:
        return bool(self._api_key and self._luna_responses_verified)

    def _luna_key(self) -> str:
        if not self._api_key or not self._luna_responses_verified:
            raise ProviderError("Luna Responses requires account verification")
        return self._api_key

    async def count_luna(self, request: luna_responses.LunaRequest) -> luna_responses.CountReply:
        return await luna_responses.count(self._luna_key(), request)

    async def generate_luna(self, request: luna_responses.LunaRequest) -> AttemptReply:
        return await luna_responses.generate(self._luna_key(), request)

    def status(self) -> ProviderStatus:
        if self.available():
            return ProviderStatus(
                name="openai",
                available=True,
                default_model=self.default_model,
            )
        return ProviderStatus(
            name="openai",
            available=False,
            default_model=self.default_model,
            reason="OPENAI_API_KEY is not set",
        )

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int = 256,
    ) -> CompletionResult:
        if self._client is None:
            raise ProviderError("OPENAI_API_KEY is not set")

        chosen_model = model or self.default_model
        started = time.perf_counter()
        kwargs: dict = {
            "model": chosen_model,
            "messages": [message.model_dump() for message in messages],
            "max_completion_tokens": max_tokens,
        }
        # gpt-6-luna Chat Completions tool use requires reasoning_effort none;
        # keep cheap swarm calls on the same setting.
        if chosen_model.startswith("gpt-6"):
            kwargs["reasoning_effort"] = "none"

        try:
            response = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 - surface provider failures to the API
            raise ProviderError(f"OpenAI request failed: {exc}") from exc

        message = response.choices[0].message
        choice = message.content or ""
        usage = response.usage
        latency_ms = (time.perf_counter() - started) * 1000
        return CompletionResult(
            text=choice,
            provider="openai",
            model=response.model or chosen_model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=round(latency_ms, 2),
            finish_reason=getattr(response.choices[0], "finish_reason", None),
        )
