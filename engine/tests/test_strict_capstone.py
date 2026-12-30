"""Strict budget regressions; every transport and provider is in-process."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import BudgetSnapshot, RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers import bounded
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, CompletionResult


MODEL = "fixture"
PROMPT = [ChatMessage(role="user", content="你ِ🙂 " * 2048)]


def _config(**overrides):
    return resolve_run_config({
        "experiment": "capstone_roundup",
        "provider": "openai",
        "model": MODEL,
        "n_agents": 3,
        "rounds": 1,
        "mentor_enabled": False,
        "budget_usd": 0,
        **overrides,
    })


class Fixture:
    name = "openai"
    default_model = MODEL

    def __init__(self, complete, bound=128_000):
        self._complete = complete
        self.bound = bound
        self.calls = []

    def strict_bound(self, model, max_tokens):
        return self.bound if model == MODEL else None

    def available(self):
        return True

    async def complete(self, *args, **kwargs):
        pytest.fail("unbounded completion was dispatched")

    async def complete_once(self, messages, *, model, max_tokens):
        self.calls.append(max_tokens)
        return await self._complete(messages, model=model, max_tokens=max_tokens)


def _registry(provider):
    reg = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    reg._providers["openai"] = provider
    return reg


def _reply(*, text='{"action":"pass"}', inp=42, out=9, model=MODEL, reason="stop"):
    return AttemptReply(model, (inp, out), "fixture-id", CompletionResult(
        text=text, provider="openai", model=model, input_tokens=inp, output_tokens=out,
        latency_ms=1, finish_reason=reason,
    ))


async def _admit(provider, budget, trace, *, lock=None, model=MODEL):
    return await complete_admitted(
        provider, PROMPT, model=model, max_tokens=1024, attempts=8, budget=budget,
        lock=lock or asyncio.Lock(), provider_name="openai", attempt_trace=trace.append,
    )


@pytest.mark.asyncio
async def test_bound_not_estimate_controls_concurrent_exact_cap():
    active = 0
    calls = 0

    async def complete(*args, **kwargs):
        nonlocal active, calls
        active += 1
        calls += 1
        assert active == 1
        await asyncio.sleep(.02)
        active -= 1
        return _reply(inp=(63_999 if calls == 1 else 191_999), out=1)

    f = Fixture(complete, bound=192_000)
    budget = Budget(_config(budget_tokens=256_000))
    log = []
    lock = asyncio.Lock()
    results = await asyncio.gather(*(_admit(f, budget, log, lock=lock) for _ in range(3)))
    assert sum(result is not None for result in results) == 2
    assert [row["state"] for row in log] == ["dispatch", "settled", "dispatch", "settled", "denied"]
    assert budget.tokens_used == 256_000
    assert budget.tokens_unknown == budget.tokens_reserved == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["timeout", "canceled", "missing", "malformed_usage", "bad_reply"])
async def test_unknown_allocation_is_not_a_reported_debit_and_not_retried(outcome):
    async def complete(*args, **kwargs):
        if outcome == "timeout":
            raise ProviderError("timeout")
        if outcome == "canceled":
            raise asyncio.CancelledError
        if outcome == "bad_reply":
            return AttemptReply(MODEL, (70, 10), "fixture-id", None)
        usage = (-70, 10) if outcome == "malformed_usage" else None
        return AttemptReply(MODEL, usage, "fixture-id", None)

    f = Fixture(complete)
    budget = Budget(_config(budget_tokens=128_000))
    log = []
    with pytest.raises(asyncio.CancelledError if outcome == "canceled" else ProviderError):
        await _admit(f, budget, log)
    assert f.calls == [1024]
    assert budget.tokens_reserved == 0
    assert (budget.tokens_used, budget.tokens_unknown) == ((80, 0) if outcome == "bad_reply" else (0, 128_000))
    assert log[-1]["usage"] == ("reported" if outcome == "bad_reply" else "unknown")
    assert await _admit(f, budget, log) is None
    assert f.calls == [1024]


@pytest.mark.asyncio
@pytest.mark.parametrize("reported,reason", [
    (_reply(inp=399_999, out=2), "total"),
    (_reply(inp=10, out=1025), "output"),
    (_reply(model="different-snapshot"), "model substitution"),
])
async def test_provider_bound_violation_halts_without_clipping(reported, reason):
    async def complete(*args, **kwargs):
        return reported

    f = Fixture(complete, bound=400_000)
    budget = Budget(_config())
    log = []
    with pytest.raises(ProviderError, match="violated"):
        await _admit(f, budget, log)
    assert budget.bound_violated, reason
    assert budget.tokens_used == sum(reported.usage)
    assert log[-1]["bound_violated"]
    assert await _admit(f, budget, log) is None
    assert len(f.calls) == 1


@pytest.mark.asyncio
async def test_failure_drains_siblings_before_terminal_snapshot(tmp_path):
    entered = asyncio.Event()
    calls = 0

    async def complete(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            await entered.wait()
            raise ProviderError("timeout")
        entered.set()
        await asyncio.Event().wait()

    f = Fixture(complete)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    cfg = _config(concurrency=2)
    m.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    with pytest.raises(ProviderError, match="timeout"):
        await TeamworkEngine(m.store, m.registry, tmp_path / "work").run("r", cfg, should_stop=lambda: False)
    row = m.get("r")
    ledger = [entry.payload for entry in m.store.list_traces("r", kind="model_attempt")]
    dispatched = {entry["attempt_id"] for entry in ledger if entry["state"] == "dispatch"}
    settled = {entry["attempt_id"] for entry in ledger if entry["state"] == "settled"}
    assert dispatched == settled and len(dispatched) >= 2
    assert row.budget.tokens_unknown == len(dispatched) * f.bound
    assert row.budget.tokens_used == row.budget.tokens_reserved == 0
    terminal = m.store.list_events("r")[-1]
    assert terminal.kind == "run_failed"
    assert terminal.payload["budget"] == row.budget.model_dump()


@pytest.mark.asyncio
async def test_external_cancel_accounts_inflight_attempt_before_stop(tmp_path):
    entered = asyncio.Event()

    async def complete(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    f = Fixture(complete)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    cfg = _config(concurrency=1)
    m.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    task = asyncio.create_task(TeamworkEngine(m.store, m.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    ))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    row = m.get("r")
    assert row.status == "stopped" and row.stop_reason == "cancelled"
    assert row.budget.tokens_unknown == f.bound and row.budget.tokens_reserved == 0
    assert m.store.list_events("r")[-1].payload["budget"] == row.budget.model_dump()


@pytest.mark.asyncio
async def test_length_recovery_has_own_admission_and_keeps_first_usage(tmp_path):
    async def complete(*args, **kwargs):
        return _reply(text='{"actions":[', inp=40_000, out=1, reason="length")

    f = Fixture(complete)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    cfg = _config(budget_tokens=168_000, concurrency=1)
    m.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    status, metrics = await TeamworkEngine(m.store, m.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    )
    assert f.calls[0] == 2048
    log = [entry.payload for entry in m.store.list_traces("r", kind="model_attempt")]
    assert ("turn", "dispatch") in [(entry["call"], entry["state"]) for entry in log]
    assert ("turn", "settled") in [(entry["call"], entry["state"]) for entry in log]
    assert not any(entry["call"] == "length_recovery" for entry in log)
    assert status in {"budget_exhausted", "failed", "completed"}


@pytest.mark.asyncio
async def test_all_phases_share_the_same_attempt_ledger(tmp_path):
    async def complete(*args, **kwargs):
        return _reply()

    f = Fixture(complete)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    cfg = _config(mentor_enabled=True)
    m.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    SwarmSpace(tmp_path / "work" / "r", ["a000", "a001", "a002"]).shared.write(
        "slides.md",
        "---\nmarp: true\n---\n\n# Opening\n\nStudents need a sourced 2026 briefing.\n\n---\n\n# Outlook\n\nResearchers should watch 2027 evaluation claims.\n",
        agent_id="a000",
        round_index=1,
    )
    _, metrics = await TeamworkEngine(m.store, m.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    )
    attempts = [entry.payload for entry in m.store.list_traces("r", kind="model_attempt")]
    settled = [entry for entry in attempts if entry["state"] == "settled"]
    assert {entry["phase"] for entry in settled} == {"main", "blog", "mentor", "mentor_revision"}
    assert len(settled) == len(f.calls)
    assert len({entry["attempt_id"] for entry in settled}) == len(f.calls)
    assert metrics.tokens == (42 + 9) * len(f.calls)


def test_http_api_rejects_high_cap_and_unverified_mix_without_dispatch(tmp_path, monkeypatch):
    from swarm_lab import main

    f = Fixture(None)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    monkeypatch.setattr(main, "_manager", lambda: m)
    client = TestClient(main.app)
    config = _config().model_dump()
    accepted = client.post("/runs/estimate", json={**config, "budget_tokens": 400_001})
    assert accepted.status_code == 200
    assert accepted.json()["config"]["budget_tokens"] == 400_001
    assert Budget(_config(budget_tokens=400_001)).budget_tokens == 400_001
    million = client.post("/runs/estimate", json={**config, "budget_tokens": 1_000_000})
    assert million.status_code == 200
    assert million.json()["config"]["budget_tokens"] == 1_000_000
    assert Budget(_config(budget_tokens=1_000_000)).budget_tokens == 1_000_000
    for cap in (2_000_000, 4_000_000, 8_000_000):
        accepted = client.post("/runs/estimate", json={**config, "budget_tokens": cap})
        assert accepted.status_code == 200 and accepted.json()["config"]["budget_tokens"] == cap
        assert Budget(_config(budget_tokens=cap)).budget_tokens == cap
    rejected = client.post("/runs", json={**config, "budget_tokens": 8_000_001})
    assert rejected.status_code == 400
    assert "8,000,000" in rejected.json()["detail"]
    config.update(n_agents=10, preset=None, model_mix="luna_sol")
    estimate = client.post("/runs/estimate", json=config).json()
    assert not estimate["provider_ready"] and "No verified" in estimate["reason"]
    assert client.post("/runs", json=config).status_code == 400
    assert not f.calls and not m.list()


def test_analysis_paths_use_no_provider_at_exhaustion(tmp_path, monkeypatch):
    from swarm_lab import main

    f = Fixture(None)
    m = RunManager(tmp_path / "runs.sqlite", _registry(f))
    monkeypatch.setattr(main, "_manager", lambda: m)
    c = TestClient(main.app)
    m.store.create_run(RunRecord(
        id="r", status="budget_exhausted", created_at="t", config=_config(purpose="work"),
        budget=BudgetSnapshot(budget_tokens=400_000, budget_usd=0, tokens_used=400_000, exhausted=True),
    ))
    assert c.get("/runs/r/analysis").json()["analysis"]["source"] == "local"
    assert m.get("r").analysis is None
    assert c.post("/runs/r/analyze").json()["analysis"]["source"] == "local"
    m.store.create_run(RunRecord(id="auto", status="failed", created_at="t", config=_config()))
    asyncio.run(m._analyze_quietly("auto"))
    assert m.get("auto").analysis.source == "local"
    assert m.get("r").budget.tokens_used == 400_000 and not f.calls


@pytest.mark.asyncio
@pytest.mark.parametrize("provider,model,output_param,bound", [
    ("openai", "gpt-4o-2024-08-06", "max_completion_tokens", 128_064),
    ("mistral", "mistral-small-2603", "max_tokens", 262_144),
])
async def test_real_request_contract_and_no_redirect_retry(provider, model, output_param, bound, monkeypatch):
    import json

    seen = []

    def handle(request):
        seen.append((request, json.loads(request.content)))
        return httpx.Response(307, headers={"Location": "https://not-called.invalid/api"})

    def transport(*, retries):
        assert retries == 0
        return httpx.MockTransport(handle)

    monkeypatch.setattr(bounded.httpx, "AsyncHTTPTransport", transport)
    assert bounded.strict_context_bound(provider, model, 64) == bound
    assert bounded.strict_context_bound(provider, "mistral-small-latest", 64) is None
    unknown = await bounded.chat_once(provider, "fake", PROMPT, model=model, max_tokens=64)
    assert unknown.usage is unknown.completion is None and len(seen) == 1
    request, payload = seen[0]
    assert request.url.host == f"api.{provider}.{'com' if provider == 'openai' else 'ai'}"
    assert payload[output_param] == 64 and payload["model"] == model
    assert payload["messages"] == [p.model_dump() for p in PROMPT]
    assert payload["n"] == 1 and not payload["stream"]
    if provider == "openai":
        assert payload["service_tier"] == "default"
    else:
        assert "service_tier" not in payload


@pytest.mark.asyncio
async def test_openai_fast_tier_response_is_not_accepted(monkeypatch):
    import json

    def handle(request):
        payload = json.loads(request.content)
        assert payload["service_tier"] == "default"
        return httpx.Response(
            200,
            headers={"x-request-id": "req-tier"},
            json={
                "id": "chatcmpl-tier",
                "model": "gpt-4o-2024-08-06",
                "service_tier": "priority",
                "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
                "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
            },
        )

    monkeypatch.setattr(
        bounded.httpx,
        "AsyncHTTPTransport",
        lambda *, retries: httpx.MockTransport(handle),
    )
    reply = await bounded.chat_once(
        "openai", "fake", PROMPT, model="gpt-4o-2024-08-06", max_tokens=64,
    )
    assert reply.completion is None
    assert reply.usage == (4, 2)
