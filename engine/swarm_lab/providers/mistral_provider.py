import time

from mistralai.client import Mistral

from swarm_lab.config import Settings
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply, chat_once, strict_context_bound
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus


def answer_text(content: object) -> str:
    """Keep only public answer chunks. Thinking blocks must never become actions or trace text."""
    if isinstance(content, str):
        return content
    parts = []
    for item in content if isinstance(content, list) else []:
        kind = item.get("type") if isinstance(item, dict) else getattr(item, "type", None)
        if kind == "text":
            text = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


class MistralProvider:
    name = "mistral"

    def __init__(self, settings: Settings) -> None:
        self._api_key = (settings.mistral_api_key or "").strip() or None
        self.default_model = settings.mistral_model
        self._client = Mistral(api_key=self._api_key) if self._api_key else None

    def available(self) -> bool:
        return self._client is not None

    def strict_bound(self, model: str | None, max_tokens: int) -> int | None:
        return strict_context_bound("mistral", model, max_tokens)

    async def complete_once(
        self, messages: list[ChatMessage], *, model: str, max_tokens: int
    ) -> AttemptReply:
        return await chat_once("mistral", self._api_key, messages, model=model, max_tokens=max_tokens)

    def status(self) -> ProviderStatus:
        if self.available():
            return ProviderStatus(
                name="mistral",
                available=True,
                default_model=self.default_model,
            )
        return ProviderStatus(
            name="mistral",
            available=False,
            default_model=self.default_model,
            reason="MISTRAL_API_KEY is not set",
        )

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int = 256,
        structured_once: bool = False,
    ) -> CompletionResult:
        if self._client is None:
            raise ProviderError("MISTRAL_API_KEY is not set")

        chosen_model = model or self.default_model
        started = time.perf_counter()
        options = {}
        if chosen_model in {
            "mistral-large-latest", "mistral-large-4", "mistral-large-4-0",
            "mistral-5-0-flash", "mistral-5-flash", "mistral-5-0-nano", "mistral-5-nano",
        }:
            options["reasoning_effort"] = "low"
        # This harness executes validated JSON actions itself. A native SDK tool
        # call without a text body would otherwise look like a voluntary pass.
        if any(m.role == "system" and ('"actions"' in m.content or "JSON actions" in m.content) for m in messages):
            options.update(response_format={"type": "json_object"}, tool_choice="none")
        if structured_once:
            options.update(response_format={"type": "json_object"}, tool_choice="none", retries=None)
        payload = [message.model_dump() for message in messages]
        try:
            complete_async = getattr(self._client.chat, "complete_async", None)
            if complete_async is not None:
                response = await complete_async(
                    model=chosen_model,
                    messages=payload,
                    **options,
                    max_tokens=max_tokens,
                )
            else:
                response = self._client.chat.complete(
                    model=chosen_model,
                    messages=payload,
                    **options,
                    max_tokens=max_tokens,
                )
        except Exception as exc:  # noqa: BLE001 - surface provider failures to the API
            raise ProviderError(f"Mistral request failed: {exc}") from exc

        choice = answer_text(response.choices[0].message.content)
        usage = response.usage
        latency_ms = (time.perf_counter() - started) * 1000
        return CompletionResult(
            text=choice,
            provider="mistral",
            model=getattr(response, "model", None) or chosen_model,
            input_tokens=usage.prompt_tokens if usage else 0,
            finish_reason=getattr(response.choices[0], "finish_reason", None),
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=round(latency_ms, 2),
        )
