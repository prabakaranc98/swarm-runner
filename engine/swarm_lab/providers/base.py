from typing import Protocol

from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderName, ProviderStatus


class ProviderError(Exception):
    """Raised when a provider cannot complete a request."""


class UsageUnknown(ProviderError):
    """A dispatched generation may have run without a trustworthy usage receipt."""


class ChatProvider(Protocol):
    name: ProviderName
    default_model: str

    def available(self) -> bool: ...

    def status(self) -> ProviderStatus: ...

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int = 256,
    ) -> CompletionResult: ...
