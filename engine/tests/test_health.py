from fastapi.testclient import TestClient

import pytest
from swarm_lab.main import app
from swarm_lab.config import Settings
from swarm_lab.providers import ProviderRegistry


@pytest.fixture(autouse=True)
def offline_registry(monkeypatch):
    settings = Settings(openai_api_key=None, mistral_api_key=None, anthropic_api_key=None, swarm_claude_cli=False)
    monkeypatch.setattr("swarm_lab.main.registry", ProviderRegistry(settings))


client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "swarm-lab-engine"


def test_status_mock_without_keys(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    response = client.get("/status")
    assert response.status_code == 200
    body = response.json()
    names = {provider["name"] for provider in body["providers"]}
    assert names == {"mock", "openai", "mistral", "anthropic"}
    mock = next(provider for provider in body["providers"] if provider["name"] == "mock")
    assert mock["available"] is True
    openai = next(provider for provider in body["providers"] if provider["name"] == "openai")
    mistral = next(provider for provider in body["providers"] if provider["name"] == "mistral")
    assert openai["default_model"] == "gpt-6-luna"
    assert mistral["default_model"] == "mistral-small-latest"


def test_mock_complete() -> None:
    response = client.post(
        "/complete",
        json={
            "provider": "mock",
            "messages": [{"role": "user", "content": "Name the object."}],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "mock"
    assert "mock mode" in body["text"]


def test_live_provider_without_key() -> None:
    response = client.post(
        "/complete",
        json={
            "provider": "openai",
            "messages": [{"role": "user", "content": "Hello"}],
        },
    )
    assert response.status_code == 400
    assert "OPENAI_API_KEY" in response.json()["detail"]
