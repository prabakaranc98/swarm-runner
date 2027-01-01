"""Budget admission checks. No network and no paid calls."""

import asyncio

from swarm_lab.harness.budget import Budget, estimate_call_reservation
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunRecord
from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus
from pathlib import Path
import tempfile


def _budget(tokens: int = 100, usd: float = 0.0) -> Budget:
    return Budget(
        resolve_run_config(
            {
                "experiment": "generic",
                "provider": "openai",
                "max_tokens": min(40, tokens - 1),
                "budget_tokens": tokens,
                "budget_usd": usd,
            }
        )
    )


class CountingProvider:
    name = "openai"
    default_model = "stub"

    def __init__(self, *, fail: bool = False, tokens: int = 40) -> None:
        self.calls = 0
        self.fail = fail
        self.tokens = tokens

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    async def complete(self, messages, *, model=None, max_tokens=256):
        self.calls += 1
        await asyncio.sleep(0.02)
        if self.fail:
            raise ProviderError("provider failed")
        return CompletionResult(
            text='{"action":"pass"}',
            provider="openai",
            model="stub",
            input_tokens=self.tokens,
            output_tokens=10,
            latency_ms=1,
        )

    def strict_bound(self, model, max_tokens):
        return 16_000

    async def complete_once(self, messages, *, model, max_tokens):
        response = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (response.input_tokens, response.output_tokens), None, response)


def test_contention_is_not_exhaustion() -> None:
    budget = _budget(100)
    first, status = budget.try_reserve(60, 0.0)
    assert status == "reserved" and first
    second, status = budget.try_reserve(60, 0.0)
    assert second is None
    assert status == "contention"
    assert budget.exhausted is False
    budget.release(first)
    third, status = budget.try_reserve(60, 0.0)
    assert status == "reserved" and third
    budget.release(third)


def test_failed_call_releases_reservation() -> None:
    budget = _budget(10_000)
    provider = CountingProvider(fail=True)
    lock = asyncio.Lock()
    messages = [ChatMessage(role="user", content="hello")]

    async def run() -> None:
        try:
            await complete_admitted(
                provider,
                messages,
                model="stub",
                max_tokens=16,
                attempts=1,
                budget=budget,
                lock=lock,
                provider_name="openai",
            )
        except ProviderError:
            return
        raise AssertionError("provider failure should surface")

    asyncio.run(run())
    assert provider.calls == 1
    assert budget.tokens_reserved == 0
    assert budget.tokens_used == 0
    assert budget.exhausted is False


def test_legacy_budget_records_separate_transport_invocations() -> None:
    class RetriesOnce(CountingProvider):
        async def complete(self, messages, *, model=None, max_tokens=256):
            if self.calls == 0:
                self.calls += 1
                raise ProviderError("temporary timeout")
            return await super().complete(messages, model=model, max_tokens=max_tokens)

    provider = RetriesOnce()
    budget = _budget(10_000)
    rows = []
    result = asyncio.run(complete_admitted(
        provider, [ChatMessage(role="user", content="hello")], model="stub", max_tokens=16,
        attempts=2, budget=budget, lock=asyncio.Lock(), provider_name="openai", attempt_trace=rows.append,
    ))
    assert result is not None and provider.calls == 2 and budget.tokens_used == 50
    assert [row["state"] for row in rows] == [
        "dispatch", "transport_started", "transport_failed", "transport_started", "transport_returned", "settled",
    ]
    assert {row["attempt_id"] for row in rows} == {"r1"}
    assert rows[0]["reservation_kind"] == "estimated"
    assert rows[-1]["usage"] == "reported" and rows[-1]["input_tokens"] == 40


def test_reported_usage_is_kept_when_it_exceeds_the_reservation() -> None:
    budget = _budget(10_000)
    reservation, status = budget.try_reserve(20, 0.0)
    assert status == "reserved"
    budget.commit(reservation, 35, 0.0, "stub")
    assert budget.tokens_used == 35
    assert budget.tokens_reserved == 0


def test_provider_is_not_called_when_the_reservation_cannot_fit() -> None:
    budget = _budget(20)
    provider = CountingProvider()
    lock = asyncio.Lock()
    messages = [ChatMessage(role="user", content="hello " * 40)]
    reserved, _cost = estimate_call_reservation(
        messages, max_tokens=16, provider="openai", model="stub"
    )
    assert reserved > 20

    async def run():
        return await complete_admitted(
            provider,
            messages,
            model="stub",
            max_tokens=16,
            attempts=1,
            budget=budget,
            lock=lock,
            provider_name="openai",
        )

    assert asyncio.run(run()) is None
    assert provider.calls == 0
    assert budget.tokens_used == 0
    assert budget.exhausted is True


def test_concurrent_calls_wait_instead_of_overspending() -> None:
    budget = _budget(80)
    provider = CountingProvider(tokens=10)
    lock = asyncio.Lock()
    messages = [ChatMessage(role="user", content="short")]

    async def one():
        return await complete_admitted(
            provider,
            messages,
            model="stub",
            max_tokens=40,
            attempts=1,
            budget=budget,
            lock=lock,
            provider_name="openai",
        )

    async def run():
        return await asyncio.gather(one(), one())

    results = asyncio.run(run())
    assert all(item is not None for item in results)
    assert provider.calls == 2
    assert budget.tokens_used == 40
    assert budget.tokens_reserved == 0
    assert budget.tokens_used <= budget.budget_tokens


def test_live_team_turn_does_not_call_provider_before_admission() -> None:
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = CountingProvider()
    registry._providers["openai"] = provider
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "mentor_enabled": False,
            "budget_tokens": 30,
            "rounds": 1,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, _metrics = asyncio.run(
        TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
    )
    record = store.get_run("r")
    assert provider.calls == 0
    assert status == "budget_exhausted"
    assert record is not None
    assert record.stop_reason == "token budget exhausted"
    assert record.budget is not None
    assert record.budget.tokens_used == 0
    assert record.budget.exhausted is True


def test_unconfirmed_sonnet_generation_is_reserved_once(monkeypatch):
    import httpx
    import pytest
    from swarm_lab.providers.anthropic_provider import AnthropicProvider, SONNET
    from swarm_lab.providers.base import UsageUnknown

    async def exercise():
        calls = []
        async def transport(*args, **kwargs):
            calls.append(True)
            if len(calls) == 1:
                raise httpx.ReadError("interrupted")
            return httpx.Response(200, json={"model": SONNET, "content": [],
                                             "usage": {"input_tokens": -1, "output_tokens": 5}})

        monkeypatch.setattr(httpx.AsyncClient, "post", transport)
        provider = AnthropicProvider(Settings(_env_file=None, anthropic_api_key="not-a-key"))
        budget = _budget(100000, 1.0)
        rows = []
        for i in (1, 2):
            with pytest.raises(UsageUnknown):
                await complete_admitted(provider, [ChatMessage(role="user", content="check")],
                    model=SONNET, max_tokens=100, attempts=3, budget=budget, lock=asyncio.Lock(),
                    provider_name="anthropic", attempt_trace=rows.append)
            assert len(calls) == budget.unknown_attempts == i
            assert rows[-1]["usage"] == "unknown"
            assert budget.cost_unknown > 0 and budget.cost_reserved == 0
    asyncio.run(exercise())


def test_trace_failure_cannot_erase_cost_or_trigger_a_second_dispatch():
    import pytest
    from swarm_lab.providers.base import UsageUnknown

    async def exercise(state):
        provider = CountingProvider()
        if state == "transport_failed":
            async def fail(*args, **kwargs):
                provider.calls += 1
                raise UsageUnknown("interrupted")
            provider.complete = fail

        def sink(row):
            if row["state"] == state:
                raise OSError("disk full")

        budget = _budget(100000, 1.0)
        with pytest.raises(UsageUnknown if state == "transport_failed" else OSError):
            await complete_admitted(provider, [ChatMessage(role="user", content="check")],
                model="claude-sonnet-5-6", max_tokens=100, attempts=2, budget=budget, lock=asyncio.Lock(),
                provider_name="anthropic", attempt_trace=sink)
        assert provider.calls == 1 and budget.cost_reserved == 0
        if state == "transport_failed":
            assert budget.unknown_attempts == 1 and budget.cost_unknown > 0
        else:
            assert budget.tokens_used == 50 and budget.unknown_attempts == 0

    for state in ("transport_failed", "transport_returned"):
        asyncio.run(exercise(state))
