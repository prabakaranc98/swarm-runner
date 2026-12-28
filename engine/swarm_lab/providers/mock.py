import hashlib
import time

from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus


class MockProvider:
    name = "mock"
    default_model = "mock-scripted"

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            name="mock",
            available=True,
            default_model=self.default_model,
        )

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int = 256,
    ) -> CompletionResult:
        started = time.perf_counter()
        last_user = next(
            (message.content for message in reversed(messages) if message.role == "user"),
            "",
        )
        digest = hashlib.sha256(last_user.encode("utf-8")).hexdigest()[:8]
        text = (
            f"[mock:{digest}] Scripted swarm reply. "
            "No API key is required in mock mode."
        )
        if max_tokens < 8:
            text = text[: max_tokens * 4]
        latency_ms = (time.perf_counter() - started) * 1000
        return CompletionResult(
            text=text,
            provider="mock",
            model=model or self.default_model,
            input_tokens=max(1, sum(len(message.content.split()) for message in messages)),
            output_tokens=max(1, len(text.split())),
            latency_ms=round(latency_ms, 2),
        )
