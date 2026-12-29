"""Repeated invalid replies cannot monopolize the swarm schedule."""

from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_turn import MAX_INVALID_REPLIES, parse_actions
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import RunRecord
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus

# Synthetic invalid provider text. The Mac d8e734b capture stored the runtime's
# normalized reply fallback '{"actions": []}', not raw provider output. Raw text
# and finish reason from that run are unavailable. This fixture is not a new
# provider call and is not a tool-quality result for a 16-token completion limit.
INVALID_PROVIDER_TEXT = "not a usable action"
FIXTURE_INPUT_TOKENS = 921
FIXTURE_OUTPUT_TOKENS = 16


class _InvalidReply:
    name = "openai"
    default_model = "invalid-reply-fixture"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model=self.default_model)

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, messages, *, model=None, max_tokens=256):
        found = __import__("re").search(r"You are (a\d+)", messages[0].content)
        agent_id = found[1] if found else "unknown"
        self.calls.append(agent_id)
        return CompletionResult(
            text=INVALID_PROVIDER_TEXT,
            provider="openai",
            model=model or self.default_model,
            input_tokens=FIXTURE_INPUT_TOKENS,
            output_tokens=FIXTURE_OUTPUT_TOKENS,
            latency_ms=1,
            finish_reason="stop",
        )

    async def complete_once(self, messages, *, model, max_tokens):
        completion = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (FIXTURE_INPUT_TOKENS, FIXTURE_OUTPUT_TOKENS), None, completion)


def _run(tmp_path: Path, *, budget_tokens: int):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _InvalidReply()
    registry._providers["openai"] = provider
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "blog_rounds": 1,
            "mentor_enabled": False,
            "concurrency": 1,
            "max_tokens": 16,
            "retry_attempts": 1,
            "budget_tokens": budget_tokens,
            "budget_usd": 0,
        }
    )
    manager.store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, metrics = asyncio.run(
        TeamworkEngine(manager.store, registry, tmp_path / "ws").run("r", config, should_stop=lambda: False)
    )
    return manager, provider, status, metrics


def test_invalid_provider_text_is_not_treated_as_a_pass() -> None:
    parsed = parse_actions(INVALID_PROVIDER_TEXT)
    assert parsed["broken"] is True
    assert parsed["actions"] == []
    assert parse_actions('{"actions": []}')["broken"] is True


def test_repeated_invalid_replies_cannot_monopolize_the_round(tmp_path) -> None:
    manager, provider, status, _metrics = _run(tmp_path, budget_tokens=50_000)
    try:
        counts = Counter(provider.calls)
        assert counts
        assert all(count <= MAX_INVALID_REPLIES for count in counts.values())
        assert len(counts) >= 2
        replies = [event.payload for event in manager.store.list_events("r") if event.kind == "reply"]
        assert replies
        assert all(payload.get("normalized") is True for payload in replies)
        assert all(payload.get("parse") == "invalid" for payload in replies)
        assert all(payload.get("text") == '{"actions": []}' for payload in replies)
        assert all(payload.get("error") == "The reply was not JSON actions or pass." for payload in replies)
        assert all(payload.get("reason") == "not_actions" for payload in replies)
        assert all(payload.get("provider_text") == INVALID_PROVIDER_TEXT for payload in replies)
        assert all(payload.get("finish_reason") == "stop" for payload in replies)
        assert all(payload.get("provider_text_empty") is False for payload in replies)
        settled = [
            entry.payload
            for entry in manager.store.list_traces("r", kind="model_attempt")
            if entry.payload.get("state") == "settled" and not entry.payload.get("error")
        ]
        assert {row.get("agent_id") for row in settled} == set(counts)
        assert all(row.get("output_tokens") == FIXTURE_OUTPUT_TOKENS for row in settled)
        assert status in {"failed", "budget_exhausted", "completed"}
        teamwork = manager.store.get_teamwork("r")
        assert teamwork is not None
        assert teamwork.get("deck_produced") is False
        assert not any(entry.kind == "tool_call" for entry in manager.store.list_traces("r"))
    finally:
        manager.close()


def test_budget_denial_still_stops_before_an_unadmitted_generation(tmp_path) -> None:
    manager, provider, status, _metrics = _run(tmp_path, budget_tokens=2_500)
    try:
        assert status == "budget_exhausted"
        assert provider.calls
        settled = [
            entry.payload
            for entry in manager.store.list_traces("r", kind="model_attempt")
            if entry.payload.get("state") == "settled" and not entry.payload.get("error")
        ]
        denied = [
            entry.payload
            for entry in manager.store.list_traces("r", kind="model_attempt")
            if entry.payload.get("state") == "denied"
        ]
        assert settled
        assert len(provider.calls) == len(settled)
        record = manager.store.get_run("r")
        assert record is not None
        assert record.status == "budget_exhausted"
        assert denied or record.stop_reason
    finally:
        manager.close()
