"""Use the real counted adapter with in-process transports only."""

import asyncio
import json

import httpx
import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers import luna_responses
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import strict_context_bound
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage

MODEL = luna_responses.LUNA_MODEL
COUNT_PATH = "/v1/responses/input_tokens"
CREATE_PATH = "/v1/responses"


def _config(**overrides):
    return resolve_run_config({
        "experiment": "capstone_roundup", "provider": "openai", "model": MODEL,
        "luna_responses": True, "n_agents": 3, "rounds": 1, "max_tokens": 64,
        "mentor_enabled": False, "concurrency": 2, "budget_usd": 0, **overrides,
    })


def _registry(*, verified=True):
    return ProviderRegistry(Settings(
        _env_file=None, openai_api_key="not-a-key", mistral_api_key="",
        openai_luna_responses_account_verified=verified,
    ))


def _transport(monkeypatch, handler):
    def fake(*, retries):
        assert retries == 0
        return httpx.MockTransport(handler)

    monkeypatch.setattr(luna_responses.httpx, "AsyncHTTPTransport", fake)


def _count(inp=100):
    return httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": inp},
                          headers={"x-request-id": "count-fixture"})


def _create(*, inp=100, out=9, model=MODEL, tier="default", usage=True, reasoning=4,
            incomplete=False):
    body = {
        "object": "response", "model": model, "service_tier": tier, "status": "completed",
        "output": [
            {"type": "reasoning", "summary": [{"text": "not the visible answer"}]},
            {"type": "message", "role": "assistant", "content": [
                {"type": "output_text", "text": '{"action":"pass"}'},
            ]},
        ],
    }
    if usage:
        body["usage"] = {
            "input_tokens": inp, "output_tokens": out, "total_tokens": inp + out,
            "output_tokens_details": {"reasoning_tokens": reasoning},
        }
    if incomplete:
        body.update(status="incomplete", incomplete_details={"reason": "max_output_tokens"}, output=[])
    return httpx.Response(200, json=body, headers={"x-request-id": "create-fixture"})


async def _admit(provider, budget, trace, *, messages=None, lock=None, model=MODEL,
                 enabled=True, should_stop=None):
    return await complete_admitted(
        provider, messages or [ChatMessage(role="user", content="Draft with evidence.")],
        model=model, max_tokens=64, attempts=8, budget=budget, lock=lock or asyncio.Lock(),
        provider_name="openai", attempt_trace=trace.append, use_luna_responses=enabled,
        should_stop=should_stop,
    )


def test_luna_requires_both_opt_ins_and_keeps_cap_and_chat_allowlist(tmp_path, monkeypatch):
    def no_dispatch(request):
        pytest.fail(f"Estimate called provider endpoint {request.url.path}")

    _transport(monkeypatch, no_dispatch)
    assert strict_context_bound("openai", MODEL, 64) is None
    assert _config(budget_tokens=400_001).budget_tokens == 400_001
    assert _config(budget_tokens=1_000_000).budget_tokens == 1_000_000
    with pytest.raises(ValueError, match="1,000,000"):
        _config(budget_tokens=1_000_001)
    with pytest.raises(ValueError, match="only supported for live capstone"):
        _config(provider="mock")

    blocked = RunManager(tmp_path / "blocked.sqlite", _registry(verified=False))
    allowed = RunManager(tmp_path / "allowed.sqlite", _registry())
    try:
        estimate = blocked.estimate(_config())
        assert not estimate["provider_ready"] and "account verification" in estimate["reason"]
        assert not allowed.estimate(_config(luna_responses=False))["provider_ready"]
        assert not allowed.estimate(_config(model="gpt-6-luna-latest"))["provider_ready"]
        assert not allowed.estimate(_config(budget_tokens=64))["provider_ready"]
        assert "16 and 4096" in allowed.estimate(_config(max_tokens=8))["reason"]
        assert not allowed.estimate(_config(n_agents=10, model_mix="luna_sol"))["provider_ready"]
        assert allowed.estimate(_config())["provider_ready"]
        assert not allowed.list() and not blocked.list()
    finally:
        blocked.close()
        allowed.close()


@pytest.mark.asyncio
async def test_transport_freezes_all_counted_inputs_and_reserves_before_create(monkeypatch):
    budget = Budget(_config(budget_tokens=164))
    trace = []
    seen = []
    messages = [
        ChatMessage(role="system", content="Preserve these instructions."),
        ChatMessage(role="user", content="你ِ🙂 " * 2048),
    ]
    original = [message.model_dump() for message in messages]

    def handle(request):
        assert request.url.host == "api.openai.com" and request.method == "POST"
        payload = json.loads(request.content)
        seen.append((request.url.path, payload))
        if request.url.path == COUNT_PATH:
            assert trace[-1]["state"] == "count_dispatch"
            assert budget.tokens_reserved == 0 and payload["input"] == original
            messages[-1].content = "Mutated after count request started."
            return _count()
        assert request.url.path == CREATE_PATH
        assert trace[-1]["state"] == "dispatch" and budget.tokens_reserved == 164
        return _create()

    _transport(monkeypatch, handle)
    result = await _admit(_registry().get("openai"), budget, trace, messages=messages)
    assert [path for path, _ in seen] == [COUNT_PATH, CREATE_PATH]
    sent_count, sent_create = (payload for _, payload in seen)
    assert sent_count == {
        "model": MODEL, "input": original, "reasoning": {"effort": "none"}, "truncation": "disabled",
    }
    assert sent_create == {
        **sent_count, "max_output_tokens": 64, "service_tier": "default",
        "store": False, "stream": False, "background": False,
    }
    assert result.text == '{"action":"pass"}'  # Reasoning is charged, not surfaced as answer text.
    assert result.output_tokens == 9
    assert budget.tokens_used == 109 and budget.tokens_reserved == budget.tokens_unknown == 0
    assert [row["state"] for row in trace] == ["count_dispatch", "count_settled", "dispatch", "settled"]
    assert len({row["count_id"] for row in trace}) == 1
    assert trace[1]["request_id"] == "count-fixture" and trace[-1]["request_id"] == "create-fixture"


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [
    lambda: httpx.Response(429), lambda: httpx.Response(307, headers={"Location": CREATE_PATH}),
    lambda: httpx.Response(200, text="not JSON"), lambda: _count(True), lambda: _count(-1),
    lambda: _count(272_001),
    lambda: httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": 10, "model": "other"}),
])
async def test_invalid_or_unverified_count_never_generates_or_retries(monkeypatch, response):
    paths = []

    def handle(request):
        paths.append(request.url.path)
        return response()

    _transport(monkeypatch, handle)
    budget = Budget(_config())
    trace = []
    with pytest.raises(ProviderError, match="input count|pricing band"):
        await _admit(_registry().get("openai"), budget, trace)
    assert paths == [COUNT_PATH]
    assert [row["state"] for row in trace] == ["count_dispatch", "count_settled"]
    assert trace[-1]["error"]
    assert budget.tokens_used == budget.tokens_reserved == budget.tokens_unknown == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("http_status", [307, 429])
async def test_generation_is_neither_redirected_nor_retried(monkeypatch, http_status):
    paths = []

    def handle(request):
        paths.append(request.url.path)
        if request.url.path == COUNT_PATH:
            return _count()
        return httpx.Response(http_status, headers={"Location": COUNT_PATH})

    _transport(monkeypatch, handle)
    budget = Budget(_config())
    trace = []
    with pytest.raises(ProviderError, match="valid usage"):
        await _admit(_registry().get("openai"), budget, trace)
    assert paths == [COUNT_PATH, CREATE_PATH]
    assert trace[-1]["usage"] == "unknown" and not budget.bound_violated
    assert budget.tokens_unknown == 164 and budget.tokens_reserved == budget.tokens_used == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("reported", [
    {"inp": 101}, {"inp": 99}, {"model": "undocumented-snapshot"},
    {"inp": 1, "out": 65}, {"tier": "priority"}, {"reasoning": 10},
])
async def test_usage_drift_preserves_reported_usage_and_blocks_later_generation(monkeypatch, reported):
    paths = []

    def handle(request):
        paths.append(request.url.path)
        return _count() if request.url.path == COUNT_PATH else _create(**reported)

    _transport(monkeypatch, handle)
    budget = Budget(_config())
    trace = []
    provider = _registry().get("openai")
    with pytest.raises(ProviderError, match="violated"):
        await _admit(provider, budget, trace)
    assert budget.tokens_used == reported.get("inp", 100) + reported.get("out", 9)
    assert trace[-1]["bound_violated"] and budget.tokens_reserved == budget.tokens_unknown == 0
    assert await _admit(provider, budget, trace) is None
    assert paths == [COUNT_PATH, CREATE_PATH]


@pytest.mark.asyncio
async def test_exact_budget_concurrent_admission_waits_then_denies_create(monkeypatch):
    budget = Budget(_config(budget_tokens=264))
    trace = []
    active = created = counted = 0
    all_counted = asyncio.Event()

    async def handle(request):
        nonlocal active, created, counted
        if request.url.path == COUNT_PATH:
            counted += 1
            if counted == 3:
                all_counted.set()
            return _count()
        created += 1
        active += 1
        assert active == 1 and budget.tokens_reserved == 164
        await all_counted.wait()
        await asyncio.sleep(.01)
        active -= 1
        return _create(out=0, reasoning=0) if created == 1 else _create(out=64)

    _transport(monkeypatch, handle)
    provider = _registry().get("openai")
    lock = asyncio.Lock()
    results = await asyncio.gather(*(_admit(provider, budget, trace, lock=lock) for _ in range(3)))
    assert sum(result is not None for result in results) == created == 2 and counted == 3
    assert [row["state"] for row in trace if not row["state"].startswith("count_")] == [
        "dispatch", "settled", "dispatch", "settled", "denied",
    ]
    assert budget.tokens_used == 264 and budget.tokens_reserved == budget.tokens_unknown == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", [COUNT_PATH, CREATE_PATH])
async def test_cancellation_keeps_only_a_dispatched_generation_allocation(monkeypatch, stage):
    waiting = asyncio.Event()
    trace = []

    async def handle(request):
        if request.url.path == stage:
            waiting.set()
            await asyncio.Event().wait()
        return _count()

    _transport(monkeypatch, handle)
    budget = Budget(_config())
    task = asyncio.create_task(_admit(_registry().get("openai"), budget, trace))
    await asyncio.wait_for(waiting.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert budget.tokens_reserved == budget.tokens_used == 0
    assert budget.tokens_unknown == (164 if stage == CREATE_PATH else 0)
    assert trace[-1]["error"] == "CancelledError"


@pytest.mark.asyncio
async def test_final_accounting_settles_unknown_and_canceled_sibling(monkeypatch, tmp_path):
    entered = asyncio.Event()
    creates = 0

    async def handle(request):
        nonlocal creates
        if request.url.path == COUNT_PATH:
            return _count()
        creates += 1
        if creates == 1:
            await entered.wait()
            return _create(usage=False)
        entered.set()
        await asyncio.Event().wait()

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "runs.sqlite", _registry())
    cfg = _config()
    manager.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    with pytest.raises(ProviderError, match="valid usage"):
        await TeamworkEngine(manager.store, manager.registry, tmp_path / "work").run(
            "r", cfg, should_stop=lambda: False,
        )
    run = manager.get("r")
    traces = [entry.payload for entry in manager.store.list_traces("r", kind="model_attempt")]
    dispatched = {row["attempt_id"] for row in traces if row["state"] == "dispatch"}
    settled = {row["attempt_id"] for row in traces if row["state"] == "settled"}
    assert dispatched == settled and len(settled) == creates == 2
    assert run.budget.tokens_unknown == 328 and run.budget.unknown_attempts == 2
    assert run.budget.tokens_used == run.budget.tokens_reserved == 0
    terminal = manager.store.list_events("r")[-1]
    assert terminal.kind == "run_failed" and terminal.payload["budget"] == run.budget.model_dump()


@pytest.mark.asyncio
async def test_routes_all_paid_phases_and_length_recovery_through_count(monkeypatch, tmp_path):
    paths = []

    def handle(request):
        paths.append(request.url.path)
        if request.url.path == COUNT_PATH:
            return _count()
        payload = json.loads(request.content)
        if payload["max_output_tokens"] == 1024:
            return _create(incomplete=True)
        return _create()

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "runs.sqlite", _registry())
    cfg = _config(
        max_tokens=2048, concurrency=1, blog_rounds=1, mentor_enabled=True,
        mentor_critique_rounds=1, mentor_revision_rounds=1,
    )
    manager.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    SwarmSpace(tmp_path / "work" / "r", ["a000", "a001", "a002"]).shared.write(
        "slides.md",
        "---\nmarp: true\n---\n\n# Opening\n\nStudents need a sourced 2026 briefing.\n\n---\n\n# Outlook\n\nResearchers should watch 2027 evaluation claims.\n",
        agent_id="a000",
        round_index=1,
    )
    _, metrics = await TeamworkEngine(manager.store, manager.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    )
    ledger = [entry.payload for entry in manager.store.list_traces("r", kind="model_attempt")]
    settled = [row for row in ledger if row["state"] == "settled"]
    assert {row["phase"] for row in settled} == {"main", "blog", "mentor", "mentor_revision"}
    assert paths == [COUNT_PATH, CREATE_PATH] * len(settled)
    assert len({row["count_id"] for row in settled}) == len(settled)
    assert {row["bound_tokens"] for row in settled if row["call"] == "length_recovery"} == {2148}
    assert metrics.tokens == 109 * len(settled)


SLIDES = (
    "---\nmarp: true\n---\n\n# Opening\n\nStudents need a sourced 2026 briefing.\n\n"
    "---\n\n# Outlook\n\nResearchers should watch 2027 evaluation claims.\n"
)
BLOG = "# What the team decided\n\nKeep confirmed findings apart from watch items.\n"


def _reply_text(text: str, *, incomplete: bool = False):
    response = _create(incomplete=incomplete)
    if incomplete:
        return response
    body = response.json()
    body["output"][1]["content"][0]["text"] = text
    return httpx.Response(200, json=body, headers={"x-request-id": "create-fixture"})


def _prompt_text(request: httpx.Request) -> str:
    payload = json.loads(request.content)
    return json.dumps(payload.get("input") or payload)


def _action_policy(messages_blob: str, *, draft: str, seen: set[tuple[str, str]]) -> str:
    found = __import__("re").search(r"You are (a\d+)", messages_blob)
    if found is None:
        return "Name the remaining gaps in the sourced deck."
    agent = found[1]
    stage = "blog" if "Blog round 1 " in messages_blob else "main" if "Round 1 " in messages_blob else "other"
    key = (agent, stage)
    if key in seen:
        return json.dumps({"actions": [{"action": "pass"}]})
    seen.add(key)
    if agent == "a000" and stage == "main":
        return json.dumps({"actions": [{
            "action": "tool",
            "tool": "fs_write",
            "args": {"path": "slides.md", "scope": "shared", "content": draft},
        }]})
    if agent == "a000" and stage == "blog":
        return json.dumps({"actions": [
            {"action": "tool", "tool": "fs_write", "args": {"path": "blog.md", "scope": "private", "content": BLOG}},
            {"action": "tool", "tool": "publish", "args": {"path": "blog.md"}},
        ]})
    return json.dumps({"actions": [{"action": "pass"}]})


@pytest.mark.asyncio
async def test_luna_runtime_positive_and_invalid_draft(monkeypatch, tmp_path):
    seen: set[tuple[str, str]] = set()

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        return _reply_text(_action_policy(_prompt_text(request), draft=SLIDES, seen=seen))

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "positive.sqlite", _registry())
    cfg = _config(blog_rounds=1, mentor_enabled=True, mentor_critique_rounds=1, mentor_revision_rounds=1, max_tokens=2048)
    manager.store.create_run(RunRecord(id="luna", config=cfg, status="running", created_at="t"))
    status, metrics = await manager.engine.run("luna", cfg, should_stop=lambda: False)
    replay = manager.replay("luna")
    teamwork = replay["teamwork"]
    assert status == "completed"
    assert metrics.task_success is True
    assert teamwork["deck_produced"] is True
    assert teamwork["artifact_structure"]["ok"] is True
    assert "Opening" in (manager.workspace_root / "luna" / "shared" / "slides.md").read_text(encoding="utf-8")
    prompts = [event for event in replay["events"] if event["kind"] == "prompt" and event["payload"].get("turn_id")]
    replies = [event for event in replay["events"] if event["kind"] == "reply" and event["payload"].get("attempt_id")]
    assert prompts and replies
    settled = [
        row["payload"] for row in replay["trace"]
        if row["kind"] == "model_attempt" and row["payload"].get("state") == "settled"
    ]
    assert settled
    assert all(row.get("route") == "responses" and row.get("count_id") for row in settled)
    analysis = await manager.analyze("luna")
    assert analysis.source in {"local", "mock"}
    assert analysis.evidence is not None
    assert analysis.cost_usd == 0

    bad_seen: set[tuple[str, str]] = set()

    def invalid(request):
        if request.url.path == COUNT_PATH:
            return _count()
        return _reply_text(_action_policy(_prompt_text(request), draft="x", seen=bad_seen))

    _transport(monkeypatch, invalid)
    negative = RunManager(tmp_path / "negative.sqlite", _registry())
    negative.store.create_run(RunRecord(id="bad", config=cfg, status="running", created_at="t"))
    bad_status, bad_metrics = await negative.engine.run("bad", cfg, should_stop=lambda: False)
    bad = negative.replay("bad")
    assert bad_status == "failed"
    assert bad_metrics.task_success is False
    assert bad["teamwork"]["deck_produced"] is False
    assert bad["teamwork"]["artifact_structure"]["reason"] == "placeholder"
    kinds = {event["kind"] for event in bad["events"]}
    assert "downstream_skipped" in kinds
    assert "mentor_critique" not in kinds
    assert "follow_up_started" not in kinds


@pytest.mark.asyncio
@pytest.mark.parametrize("blank", [True, False])
async def test_luna_blank_or_denied_mentor_is_not_success(monkeypatch, tmp_path, blank):
    seen: set[tuple[str, str]] = set()

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        blob = _prompt_text(request)
        if "You are a mentor" in blob:
            assert blank, "mentor was dispatched despite a denied reservation"
            return _reply_text(" \n")
        return _reply_text(_action_policy(blob, draft=SLIDES, seen=seen))

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "mentor.sqlite", _registry())
    cfg = _config(
        blog_rounds=1, mentor_enabled=True, mentor_critique_rounds=1, mentor_revision_rounds=1,
        max_tokens=2048, concurrency=1, budget_tokens=400_000 if blank else 2_400,
    )
    manager.store.create_run(RunRecord(id="mentor", config=cfg, status="running", created_at="t"))
    status, _metrics = await manager.engine.run("mentor", cfg, should_stop=lambda: False)
    replay = manager.replay("mentor")
    assert replay["teamwork"]["mentor_rounds"] == []
    assert not any(row["kind"] == "mentor_critique" for row in replay["events"] + replay["trace"])
    skip = next(row["payload"] for row in replay["events"] if row["kind"] == "downstream_skipped")
    assert skip["reason"] == ("mentor_empty_reply" if blank else "mentor_not_admitted")
    assert skip["turn_id"] == "mentor.1"
    if blank:
        assert status == "completed"
        assert replay["teamwork"]["deck_produced"] is True
    else:
        assert status == "budget_exhausted"
