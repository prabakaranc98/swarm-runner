import pytest

from swarm_lab.providers.mock import MockProvider
from swarm_lab.schemas import ChatMessage


@pytest.mark.asyncio
async def test_mock_provider_is_deterministic() -> None:
    provider = MockProvider()
    messages = [ChatMessage(role="user", content="Call it a dax.")]
    first = await provider.complete(messages)
    second = await provider.complete(messages)
    assert first.text == second.text
    assert first.provider == "mock"
    assert provider.available() is True
