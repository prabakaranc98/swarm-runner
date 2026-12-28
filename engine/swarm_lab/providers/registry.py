from swarm_lab.config import Settings, get_settings
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.providers.mistral_provider import MistralProvider
from swarm_lab.providers.mock import MockProvider
from swarm_lab.providers.openai_provider import OpenAIProvider
from swarm_lab.schemas import ProviderName


class ProviderRegistry:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._providers: dict[ProviderName, ChatProvider] = {
            "mock": MockProvider(),
            "openai": OpenAIProvider(self.settings),
            "mistral": MistralProvider(self.settings),
        }

    def get(self, name: ProviderName) -> ChatProvider:
        provider = self._providers[name]
        if not provider.available():
            raise ProviderError(provider.status().reason or f"{name} is unavailable")
        return provider

    def default_provider(self) -> ProviderName:
        if self._providers["openai"].available():
            return "openai"
        if self._providers["mistral"].available():
            return "mistral"
        return "mock"

    def mock_mode(self) -> bool:
        return not (
            self._providers["openai"].available() or self._providers["mistral"].available()
        )

    def statuses(self):
        return [provider.status() for provider in self._providers.values()]
