"""Trace-backed agency and context fixes. Offline fixtures only; no paid calls."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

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
from swarm_lab.providers import bounded, luna_responses
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus

MODEL = luna_responses.LUNA_MODEL
COUNT_PATH = "/v1/responses/input_tokens"
CREATE_PATH = "/v1/responses"
SLIDES = """---
marp: true
---

# Opening

Students need a sourced 2026 briefing.

---

# Outlook

Researchers should watch 2027 evaluation claims.
"""


def _luna_config(**overrides):
    return resolve_run_config({
        "experiment": "capstone_roundup", "provider": "openai", "model": MODEL,
        "luna_responses": True, "n_agents": 3, "rounds": 2, "max_tokens": 2048,
        "blog_rounds": 1, "mentor_enabled": False, "concurrency": 1,
        "budget_usd": 0, "budget_tokens": 200_000, "retry_attempts": 4,
        **overrides,
    })


def _luna_registry():
    return ProviderRegistry(Settings(
        _env_file=None, openai_api_key="not-a-key", mistral_api_key="",
        openai_luna_responses_account_verified=True,
    ))


def _count(inp=100):
    return httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": inp},
                          headers={"x-request-id": "count-fixture"})


def _create(text='{"action":"pass"}'):
    return httpx.Response(200, json={
        "object": "response", "model": MODEL, "service_tier": "default", "status": "completed",
        "output": [{"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": text},
        ]}],
        "usage": {
            "input_tokens": 100, "output_tokens": 9, "total_tokens": 109,
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }, headers={"x-request-id": "create-fixture"})


def _transport(monkeypatch, handler):
    def fake(*, retries):
        assert retries == 0
        return httpx.MockTransport(handler)

    monkeypatch.setattr(luna_responses.httpx, "AsyncHTTPTransport", fake)


@pytest.mark.asyncio
async def test_hung_luna_generate_fails_near_wall_clock_and_can_retry(monkeypatch):
    monkeypatch.setattr(bounded, "GENERATE_WALL_CLOCK_S", 0.2)
    creates = {"n": 0}

    async def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        creates["n"] += 1
        if creates["n"] == 1:
            await asyncio.sleep(1.0)
        return _create()

    _transport(monkeypatch, handle)
    budget = Budget(_luna_config())
    started = time.perf_counter()
    result = await complete_admitted(
        _luna_registry().get("openai"),
        [ChatMessage(role="user", content="Draft with evidence.")],
        model=MODEL, max_tokens=2048, attempts=4, budget=budget, lock=asyncio.Lock(),
        provider_name="openai", attempt_trace=lambda _row: None, use_luna_responses=True,
    )
    elapsed = time.perf_counter() - started
    assert result is not None and result.text == '{"action":"pass"}'
    assert creates["n"] == 2
    assert elapsed < 0.8
    assert budget.exhausted is False


@pytest.mark.asyncio
async def test_hung_strict_provider_fails_near_wall_clock(monkeypatch):
    monkeypatch.setattr(bounded, "GENERATE_WALL_CLOCK_S", 0.2)

    class Hung:
        name = "openai"
        default_model = "gpt-4o-2024-08-06"

        def strict_bound(self, model, max_tokens):
            return 128_000 + max_tokens

        async def complete_once(self, messages, *, model, max_tokens):
            await asyncio.sleep(1.0)
            return AttemptReply(model, (8, 4), None, CompletionResult(
                text='{"action":"pass"}', provider="openai", model=model,
                input_tokens=8, output_tokens=4, latency_ms=1,
            ))

    started = time.perf_counter()
    with pytest.raises(Exception, match="TimeoutException"):
        await complete_admitted(
            Hung(),
            [ChatMessage(role="user", content="Draft with evidence.")],
            model="gpt-4o-2024-08-06", max_tokens=2048, attempts=1,
            budget=Budget(resolve_run_config({
                "experiment": "capstone_roundup", "provider": "openai",
                "model": "gpt-4o-2024-08-06", "n_agents": 3, "max_tokens": 2048,
                "budget_usd": 0, "budget_tokens": 200_000,
            })),
            lock=asyncio.Lock(), provider_name="openai",
            attempt_trace=lambda _row: None,
        )
    assert time.perf_counter() - started < 0.8


def test_ordinary_turns_use_configured_max_tokens(tmp_path, monkeypatch):
    seen = []

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        payload = json.loads(request.content)
        seen.append(payload["max_output_tokens"])
        return _create()

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "runs.sqlite", _luna_registry())
    cfg = _luna_config(rounds=1, retry_attempts=1)
    manager.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    SwarmSpace(tmp_path / "work" / "r", ["a000", "a001", "a002"]).shared.write(
        "slides.md", SLIDES, agent_id="a000", round_index=1,
    )
    asyncio.run(TeamworkEngine(manager.store, manager.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    ))
    assert seen
    assert all(value == 2048 for value in seen)


def test_search_hits_are_listed_on_the_shared_board_without_prompt_bodies(tmp_path, monkeypatch):
    hits = [{"title": "Index", "snippet": "secret-hit-body", "url": "https://example.com/ai-2026"}]

    def fake_live(query: str):
        return hits

    monkeypatch.setattr("swarm_lab.harness.tools._live_search", fake_live)
    prompts: dict[str, list[str]] = {"a000": [], "a001": []}

    class Script:
        name = "openai"
        default_model = "stub"

        def available(self):
            return True

        def status(self):
            return ProviderStatus(name="openai", available=True, default_model="stub")

        def strict_bound(self, model, max_tokens):
            return 2_000 if model and 0 < max_tokens <= 4_096 else None

        async def complete(self, messages, *, model=None, max_tokens=256):
            user = messages[-1].content
            agent = "a000" if "You are a000" in messages[0].content else (
                "a001" if "You are a001" in messages[0].content else "a002"
            )
            prompts.setdefault(agent, []).append(user)
            if agent == "a000" and "Round 1 of" in user and "search/a000.md" not in user:
                text = json.dumps({"actions": [{"action": "tool", "tool": "web_search", "args": {"query": "AI 2026"}}]})
            elif agent == "a000" and "slides.md" not in user.split("Shared context:")[-1]:
                text = json.dumps({"actions": [{
                    "action": "tool", "tool": "fs_write",
                    "args": {"path": "slides.md", "scope": "shared", "content": SLIDES},
                }]})
            else:
                text = json.dumps({"actions": [{"action": "pass"}]})
            return CompletionResult(
                text=text, provider="openai", model=model or "stub",
                input_tokens=20, output_tokens=8, latency_ms=1,
            )

        async def complete_once(self, messages, *, model, max_tokens):
            completion = await self.complete(messages, model=model, max_tokens=max_tokens)
            return AttemptReply(model, (20, 8), None, completion)

    store = __import__("swarm_lab.harness.store", fromlist=["RunStore"]).RunStore(tmp_path / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = Script()
    config = resolve_run_config({
        "experiment": "capstone_roundup", "provider": "openai", "model": "stub",
        "n_agents": 3, "rounds": 1, "blog_rounds": 1, "mentor_enabled": False,
        "concurrency": 1, "budget_usd": 0, "max_tokens": 2048,
    })
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    asyncio.run(TeamworkEngine(store, registry, tmp_path / "ws").run("r", config, should_stop=lambda: False))
    shared = tmp_path / "ws" / "r" / "shared" / "search" / "a000.md"
    assert shared.is_file()
    body = shared.read_text(encoding="utf-8")
    assert "https://example.com/ai-2026" in body
    assert "searcher: a000" in body
    teammate = next(text for text in prompts["a001"] if "Round 1 of" in text)
    assert "search/a000.md" in teammate
    assert "author a000" in teammate
    listing = teammate.split("Shared context:")[-1]
    assert "secret-hit-body" not in listing
    assert "https://example.com/ai-2026" not in listing.split("Last tool result:")[0]


@pytest.mark.asyncio
async def test_timeout_and_invalid_reply_keep_the_agent_on_the_goal(monkeypatch, tmp_path):
    creates = {"n": 0}

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        creates["n"] += 1
        payload = json.loads(request.content)
        blob = json.dumps(payload.get("input") or [])
        if creates["n"] == 1:
            raise httpx.ReadTimeout("fixture timeout")
        if "You are a001" in blob and creates["n"] == 2:
            return _create('{"action":"claim","key":"slides.md"}')
        if "slides.md" not in blob and "You are a000" in blob:
            return _create(json.dumps({"actions": [{
                "action": "tool", "tool": "fs_write",
                "args": {"path": "slides.md", "scope": "shared", "content": SLIDES},
            }]}))
        return _create()

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "runs.sqlite", _luna_registry())
    cfg = _luna_config(rounds=2, retry_attempts=1)
    manager.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    status, _metrics = await TeamworkEngine(manager.store, manager.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    )
    events = manager.store.list_events("r")
    prompts = [event for event in events if event.kind == "prompt"]
    timeout_replies = [
        event for event in events
        if event.kind == "reply" and event.payload.get("reason") == "generation_timeout"
    ]
    invalid_replies = [
        event for event in events
        if event.kind == "reply" and event.payload.get("parse") == "invalid"
    ]
    assert timeout_replies
    timed_agent = timeout_replies[0].agent_id
    later = [
        event for event in prompts
        if event.agent_id == timed_agent and event.seq > timeout_replies[0].seq
    ]
    assert later
    later_text = json.dumps(later[0].payload)
    assert "Shared objective:" in later_text
    assert "AI 2026" in later_text
    assert invalid_replies
    invalid_agent = invalid_replies[0].agent_id
    after_invalid = [
        event for event in prompts
        if event.agent_id == invalid_agent and event.seq > invalid_replies[0].seq
    ]
    assert after_invalid
    invalid_text = json.dumps(after_invalid[0].payload)
    assert "Shared objective:" in invalid_text
    assert "claim is a tool" in invalid_text
    assert status in {"completed", "failed"}
    assert creates["n"] > 2
