from swarm_lab.config import Settings, get_settings
from swarm_lab.providers.anthropic_provider import AnthropicProvider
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
            "anthropic": AnthropicProvider(self.settings),
            "openai": OpenAIProvider(self.settings),
            "mistral": MistralProvider(self.settings),
        }

        if self.settings.swarm_claude_cli:
            from swarm_lab.providers.claude_cli import ClaudeCLIProvider
            self._providers["anthropic"] = ClaudeCLIProvider()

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
        if self._providers["anthropic"].available():
            return "anthropic"
        return "mock"

    def mock_mode(self) -> bool:
        return self.default_provider() == "mock"

    def statuses(self):
        return [provider.status() for provider in self._providers.values()]
