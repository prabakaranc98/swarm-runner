"""Board and run-loop fixes. Offline fixtures only; no paid calls."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.capstone.prompts import BLOG_HELP, TOOLS_HELP, system_prompt
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_turn import parse_actions
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.recap import build_run_recap
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import AgentState, RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers import luna_responses
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderStatus

SLIDES = """---
marp: true
---

# Opening

Students need a sourced 2026 briefing.

---

# Outlook

Researchers should watch 2027 evaluation claims.
"""
BLOG = "# Team blog\n\nThe deck is in shared context.\n"
TOKEN = "private-note-17"
MODEL = luna_responses.LUNA_MODEL
COUNT_PATH = "/v1/responses/input_tokens"
CREATE_PATH = "/v1/responses"


def _agent(agent_id: str) -> AgentState:
    return AgentState(
        id=agent_id, role="teammate", private_goal="shared team goal",
        incentive="shared", stance="", payoff=0, messages_sent=0, memory=[],
    )


class _Script:
    name = "openai"
    default_model = "stub"

    def __init__(self, decide):
        self.decide = decide
        self.calls: list[dict[str, str]] = []

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, messages, *, model=None, max_tokens=256):
        found = re.search(r"You are (a\d+)", messages[0].content)
        user = messages[-1].content
        agent = found.group(1) if found else "mentor"
        self.calls.append({"agent": agent, "system": messages[0].content, "user": user})
        text = self.decide(agent, user, messages[0].content)
        return CompletionResult(
            text=text, provider="openai", model=model or "stub",
            input_tokens=20, output_tokens=8, latency_ms=1,
        )

    async def complete_once(self, messages, *, model, max_tokens):
        completion = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (20, 8), None, completion)


def _run(tmp_path: Path, provider: _Script, **overrides):
    store = RunStore(tmp_path / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = provider
    config = resolve_run_config({
        "experiment": "capstone_roundup",
        "provider": "openai",
        "model": "stub",
        "seed": 7,
        "n_agents": 3,
        "rounds": 1,
        "blog_rounds": 1,
        "mentor_enabled": False,
        "concurrency": 1,
        "budget_usd": 0,
        **overrides,
    })
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, _metrics = asyncio.run(
        TeamworkEngine(store, registry, tmp_path / "ws").run("r", config, should_stop=lambda: False)
    )
    return store, provider, status, config


def test_parser_accepts_meet_actions_and_rejects_bare_tools() -> None:
    meet = parse_actions('{"action":"meet","with":["a001"],"text":"Look at the outline."}')
    assert meet["actions"][0]["action"] == "meet"
    wrapped = parse_actions('{"action":"tool","tool":"meet","args":{"with":["a001"],"text":"Look."}}')
    assert wrapped["actions"][0] == {"action": "meet", "with": ["a001"], "text": "Look."}
    handoff = parse_actions('{"action":"tool","tool":"handoff","to":"a002","path":"notes.md","text":"Draft."}')
    assert handoff["actions"][0]["action"] == "handoff"
    assert handoff["actions"][0]["to"] == "a002"
    bare_claim = parse_actions('{"action":"claim","key":"slides.md"}')
    assert bare_claim["broken"] is True
    assert bare_claim["reason"] == "bare_tool"
    assert '{"action":"tool","tool":"claim","args":{...}}' in bare_claim["error"]
    bare_memory = parse_actions('{"action":"memory_read"}')
    assert bare_memory["reason"] == "bare_tool"
    assert "memory_read is a tool" in bare_memory["error"]
    assert parse_actions('{"action":"fly"}')["reason"] == "unsupported_action"


def test_publish_shared_path_or_explains_shared_write(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.write_shared("a000", "blog.md", BLOG, round_index=1)
    published = space.publish("a000", "blog.md", round_index=1)
    assert published["already_shared"] is True
    assert space.shared.read("blog.md", limit=0) == BLOG
    with pytest.raises((FileNotFoundError, ValueError), match="fs_write scope shared"):
        space.publish("a001", "blog.md", round_index=1)
    missing = SwarmSpace(tmp_path / "missing", ["a000"])
    with pytest.raises(FileNotFoundError, match="fs_write scope shared"):
        missing.publish("a000", "blog.md", round_index=1)


def test_prompts_mention_private_say_and_critic_without_assigning_jobs() -> None:
    assert "named to" in TOOLS_HELP or "name to" in TOOLS_HELP
    assert "critic will review" in TOOLS_HELP.lower()
    assert "Critic notes will arrive on the board" in TOOLS_HELP
    assert "Meet and handoff are actions" in TOOLS_HELP
    assert "Respect the run brief and any personal goal" in TOOLS_HELP
    assert "critic will review" in BLOG_HELP.lower()
    prompt = system_prompt(_agent("a000"), resolve_run_config({
        "experiment": "capstone_roundup", "provider": "mock", "n_agents": 3,
    }))
    assert "You are a000" in prompt
    assert "Nobody assigned you a job" not in prompt
    assigned = resolve_run_config({"experiment": "capstone_roundup", "n_agents": 3,
                                   "agent_goals": {"a000": "Check the event dates"}})
    text = system_prompt(_agent("a000"), assigned)
    assert "Check the event dates" in text and "Nobody assigned you a job" not in text


def test_private_say_meet_handoff_and_search_share(tmp_path, monkeypatch) -> None:
    seen = {"said": False, "acted": False, "searched": False}

    def decide(agent, user, _system):
        if agent == "a000" and "Round 1 of" in user and not seen["searched"]:
            seen["searched"] = True
            return json.dumps({"actions": [{"action": "tool", "tool": "web_search", "args": {"query": "AI 2026"}}]})
        if agent == "a000" and "Round 1 of" in user and "search/a000.md" in user and not seen["said"]:
            seen["said"] = True
            return json.dumps({"actions": [
                {"action": "say", "to": "a001", "text": TOKEN},
                {"action": "tool", "tool": "fs_write", "args": {
                    "path": "slides.md", "scope": "shared", "content": SLIDES,
                }},
            ]})
        if agent == "a000" and "Blog round" in user and not seen["acted"]:
            seen["acted"] = True
            return json.dumps({"actions": [
                {"action": "tool", "tool": "fs_write", "args": {
                    "path": "notes/token.md", "scope": "private", "content": TOKEN,
                }},
                {"action": "meet", "with": ["a001"], "text": "Check the token."},
            ]})
        if agent == "a000" and "Blog round" in user and seen["acted"]:
            return json.dumps({"actions": [
                {"action": "handoff", "to": "a001", "path": "notes/token.md", "text": "Token file."},
            ]})
        return json.dumps({"actions": [{"action": "pass"}]})

    def fake_live(query: str):
        return [{"title": "Index", "snippet": query, "url": "https://example.com/ai-2026"}]

    monkeypatch.setattr("swarm_lab.harness.tools._live_search", fake_live)
    store, provider, status, _config = _run(tmp_path, _Script(decide), blog_rounds=1)
    assert status in {"completed", "failed"}
    a001 = [call["user"] for call in provider.calls if call["agent"] == "a001"]
    a002 = [call["user"] for call in provider.calls if call["agent"] == "a002"]
    assert a001 and a002
    a001_main = next(text for text in a001 if "Round 1 of" in text)
    a002_main = next(text for text in a002 if "Round 1 of" in text)
    heard_a001 = a001_main.split("Latest teammate updates:")[-1].split("Last tool result:")[0]
    heard_a002 = a002_main.split("Latest teammate updates:")[-1].split("Last tool result:")[0]
    assert TOKEN in heard_a001
    assert TOKEN not in heard_a002
    stored = store.list_messages("r")
    private = next(message for message in stored if message.text == TOKEN)
    assert private.recipients == ["a001"]
    meet_prompt = next(text for text in a001 if "Check the token." in text)
    assert "Latest teammate updates:" in meet_prompt
    assert all(
        "Check the token." not in text.split("Latest teammate updates:")[-1].split("Last tool result:")[0]
        for text in a002
    )
    assert any("Handed to you" in text and "notes/token.md" in text for text in a001)
    assert all("Handed to you" not in text for text in a002)
    # Scope must survive follow-up recaps, including system text and shared output.
    assert any("Blog round" in text for text in a002)
    restricted = (TOKEN, "Check the token.", "Token file.", "notes/token.md")
    public = (tmp_path / "ws" / "r" / "shared" / "trace-recap.md").read_text()
    for value in restricted:
        assert all(value not in call[field] for call in provider.calls
                   if call["agent"] == "a002" for field in ("system", "user"))
        assert value not in public
    assert "slides.md" in public
    a000_later = [call["user"] for call in provider.calls if call["agent"] == "a000"]
    assert any("https://example.com/ai-2026" in text for text in a000_later)
    private = tmp_path / "ws" / "r" / "agents" / "a000" / "search" / "last.md"
    assert private.is_file()
    assert "https://example.com/ai-2026" in private.read_text(encoding="utf-8")
    shared = tmp_path / "ws" / "r" / "shared" / "search" / "a000.md"
    assert shared.is_file()
    assert "https://example.com/ai-2026" in shared.read_text(encoding="utf-8")
    assert "searcher: a000" in shared.read_text(encoding="utf-8")
    teammate_listing = next(text for text in a001 if "search/a000.md" in text)
    shared_block = teammate_listing.split("Shared context:")[-1].split("Changed:")[0]
    assert "search/a000.md" in shared_block
    assert "author a000" in shared_block
    assert "https://example.com/ai-2026" not in shared_block
    meetings = [entry.payload for entry in store.list_traces("r", kind="meeting")]
    assert meetings and meetings[0]["attendees"] == ["a001"]
    handoffs = store.list_handoffs("r") if hasattr(store, "list_handoffs") else [
        entry.payload for entry in store.list_traces("r", kind="handoff")
    ]
    assert handoffs


def test_blog_recap_includes_current_blog_writes(tmp_path) -> None:
    wrote_blog = {"done": False}

    def decide(agent, user, _system):
        if "Round 1 of" in user and agent == "a000" and "slides.md" not in user.split("Shared context:")[-1]:
            return json.dumps({"actions": [{
                "action": "tool", "tool": "fs_write",
                "args": {"path": "slides.md", "scope": "shared", "content": SLIDES},
            }]})
        if "Blog round" in user and agent == "a000" and not wrote_blog["done"]:
            wrote_blog["done"] = True
            return json.dumps({"actions": [{
                "action": "tool", "tool": "fs_write",
                "args": {"path": "blog.md", "scope": "shared", "content": BLOG},
            }]})
        return json.dumps({"actions": [{"action": "pass"}]})

    _store, provider, _status, _config = _run(tmp_path, _Script(decide))
    later = [call["user"] for call in provider.calls if call["agent"] == "a001" and "Blog round" in call["user"]]
    assert later
    recap = later[0]
    assert "blog.md" in recap
    assert "last writer a000" in recap
    assert "a000:" in recap
    assert "0 files" not in recap.split("a000:")[1].split("\n")[0]


def test_recap_builder_counts_blog_writes() -> None:
    recap = build_run_recap(
        observation={
            "work_split": [
                {"agent_id": "a000", "inferred_role": "writing", "files_written": 1, "messages": 0},
                {"agent_id": "a001", "inferred_role": "idle", "files_written": 0, "messages": 0},
            ],
            "writers": [{"path": "blog.md", "last_writer": "a000", "scope": "shared"}],
            "deck_produced": True,
        },
        traces=[],
        messages=[],
        agents=[_agent("a000"), _agent("a001")],
    )
    assert "blog.md: last writer a000" in recap
    assert "a000: contributed to 1 shared file" in recap


def _luna_config(**overrides):
    return resolve_run_config({
        "experiment": "capstone_roundup", "provider": "openai", "model": MODEL,
        "luna_responses": True, "n_agents": 3, "rounds": 1, "max_tokens": 64,
        "blog_rounds": 1, "mentor_enabled": True, "mentor_critique_rounds": 1,
        "mentor_revision_rounds": 1, "concurrency": 1, "budget_usd": 0, "budget_tokens": 20_000,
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
async def test_luna_timeout_retries_then_continues_without_stopping_admission(monkeypatch):
    creates = {"n": 0}

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        creates["n"] += 1
        if creates["n"] == 1:
            raise httpx.ReadTimeout("fixture timeout")
        return _create()

    _transport(monkeypatch, handle)
    budget = Budget(_luna_config())
    trace = []
    result = await complete_admitted(
        _luna_registry().get("openai"),
        [ChatMessage(role="user", content="Draft with evidence.")],
        model=MODEL, max_tokens=64, attempts=4, budget=budget, lock=asyncio.Lock(),
        provider_name="openai", attempt_trace=trace.append, use_luna_responses=True,
    )
    assert result is not None and result.text == '{"action":"pass"}'
    assert creates["n"] == 2
    assert budget.tokens_unknown == 164
    assert budget.exhausted is False
    assert any(row.get("error") == "ProviderError" and row.get("usage") == "unknown" for row in trace)


@pytest.mark.asyncio
async def test_luna_timeout_records_failed_turn_and_mentor_still_starts(monkeypatch, tmp_path):
    creates = {"n": 0}

    def handle(request):
        if request.url.path == COUNT_PATH:
            return _count()
        creates["n"] += 1
        payload = json.loads(request.content)
        blob = json.dumps(payload.get("input") or [])
        if creates["n"] <= 2:
            raise httpx.ReadTimeout("fixture timeout")
        if "You are a mentor" in blob:
            return _create("Name the remaining gaps.")
        return _create()

    _transport(monkeypatch, handle)
    manager = RunManager(tmp_path / "runs.sqlite", _luna_registry())
    cfg = _luna_config()
    manager.store.create_run(RunRecord(id="r", config=cfg, status="running", created_at="t"))
    SwarmSpace(tmp_path / "work" / "r", ["a000", "a001", "a002"]).shared.write(
        "slides.md", SLIDES, agent_id="a000", round_index=1,
    )
    status, _metrics = await TeamworkEngine(manager.store, manager.registry, tmp_path / "work").run(
        "r", cfg, should_stop=lambda: False,
    )
    run = manager.get("r")
    events = manager.store.list_events("r")
    kinds = {event.kind for event in events}
    assert run.budget.tokens_unknown > 0
    assert run.budget.exhausted is False
    assert any(event.payload.get("reason") == "generation_timeout" for event in events if event.kind == "reply")
    assert "mentor_critique" in kinds
    assert status == "completed"
    assert creates["n"] > 2


def test_shared_recaps_require_public_scope_even_when_display_paths_collide(tmp_path):
    from types import SimpleNamespace
    from swarm_lab.harness.observe import file_writers
    from swarm_lab.harness.recap import shared_activity, trace_recap_markdown

    space = SwarmSpace(tmp_path, ["author", "reader"])
    space.shared.write("agents/reader/report", "public", agent_id="author", round_index=1)
    space.agent("reader").write("report", "restricted-body", agent_id="reader", round_index=1)
    space.agent("reader").write("restricted-name", "draft", agent_id="reader", round_index=1)
    writers = file_writers(space.shared, space)
    shared, = [row for row in writers if row["scope"] == "shared"]
    assert shared["writes"] == {"author": 1}
    observation = dict(writers=[*writers, {"path": "restricted-legacy", "last_writer": "reader"}],
                       work_split=[{"agent_id": "reader", "inferred_role": "restricted-role",
                                    "files_written": 92, "messages": 81}],
                       leaders=["restricted-lead"], free_riders=["restricted-rider"],
                       meetings=[{"text": "restricted-note"}])
    traces = [SimpleNamespace(kind=kind, payload={"kind": "disagreement", "text": "restricted-note"})
              for kind in ("meeting", "handoff", "interaction")]
    args = dict(observation=observation, traces=traces, messages=[], agents=[_agent("reader")])
    for text in (build_run_recap(**args), trace_recap_markdown(**args, prompt_condition="implicit")):
        assert "restricted" not in text and text.count("agents/reader/report") == 1
        assert "author" in text
        assert "92" not in text and "81" not in text and "handoffs" not in text
    assert shared_activity(observation) == {"work_split": [{"agent_id": "reader"}]}


@pytest.mark.parametrize("hits", [False, True])
def test_private_search_disables_query_and_hit_publication(tmp_path, monkeypatch, hits):
    monkeypatch.setattr("swarm_lab.experiments.capstone.plugin.CapstonePlugin.search", lambda self, q: [])
    query = "private-query-river-173"
    url = "https://example.org/river-174"
    searched = False

    def decide(agent, user, _system):
        nonlocal searched
        if agent == "a000" and "Round 1 of" in user and not searched:
            searched = True
            return json.dumps({"actions": [{"action": "tool", "tool": "web_search", "args": {"query": query}}]})
        return json.dumps({"actions": [{"action": "pass"}]})

    monkeypatch.setattr("swarm_lab.harness.tools._live_search",
                        lambda q: [{"title": "River", "snippet": q, "url": url}] if hits else [])
    store, provider, _, cfg = _run(tmp_path, _Script(decide), share_search_results=False)
    assert searched and not cfg.share_search_results
    assert any(t.payload.get("tool") == "web_search" and t.payload.get("ok")
               for t in store.list_traces("r", kind="tool_call"))
    root = tmp_path / "ws" / "r"
    if hits:
        assert url in (root / "agents/a000/search/last.md").read_text()
    assert not (root / "shared/search/a000.md").exists()
    peers = [call for call in provider.calls if call["agent"] in ("a001", "a002")]
    assert peers and any("stay off the shared board" in call["system"] for call in peers)
    for call in peers:
        for key in ("system", "user"):
            assert all(s not in call[key] for s in (query, url, "search/a000.md", "Search hits are written"))
    assert query not in (root / "shared/trace-recap.md").read_text()


def test_reservations_are_public_and_refuse_private_scope(tmp_path):
    from swarm_lab.harness.kit import default_kit
    from swarm_lab.harness.tools import run_agent_tool
    from swarm_lab.harness.workspace import SwarmSpace

    space = SwarmSpace(tmp_path, ["east", "west"])
    spec = default_kit().get("claim")
    assert (spec.scope, spec.effect) == ("shared", "board")

    def claim(**args):
        return run_agent_tool(space, agent_id="east", round_index=1, tool="claim",
                              args=args, live_search=False)

    assert claim(key="rehearsal.md", scope="private")["error_code"] == "invalid_scope"
    assert not space.claims
    for key, options in (("music.md", {}), ("lighting.md", {"scope": "shared"})):
        result = claim(key=key, **options)
        assert result["ok"] and result["result"]["scope"] == "shared"
        assert space.claims[key]["agent_id"] == "east"


@pytest.mark.parametrize("schedule, early, writer", [
    ("rounds", False, None), ("independent", False, None), ("rounds", True, None),
    ("independent", True, None), ("rounds", True, "a001"),
])
def test_objective_closes_new_calls_without_cutting_off_current_reply(tmp_path, schedule, early, writer):
    """Protocol boundary check only. Behavioral evidence comes from the live campaign."""
    from swarm_lab import sdk
    from swarm_lab.experiments.registry import REGISTERED_STUDIES, TEAMWORK_PLUGINS
    key = "close_after_valid_document"

    def decide(*_):
        if len(provider.calls) > 1:
            return json.dumps({"actions": [{"action": "pass"}]})
        return json.dumps({"actions": [
            {"action": "tool", "tool": "fs_write",
             "args": {"scope": "shared", "path": "score.txt", "content": "verified"}},
            {"action": "tool", "tool": "memory_write", "args": {"key": "receipt", "value": "saved"}},
        ]})

    provider = _Script(decide)
    try:
        sdk.register_document(key, goal="Publish the score", output="score.txt",
                              check=lambda s: None if s.strip() == "verified" else "Incorrect",
                              stop_when_valid=early)
        store, _, status, _ = _run(tmp_path, provider, experiment=key, n_agents=2, rounds=3,
                                   scheduling=schedule, speak_policy="all", final_writer=writer)
        calls = [t.payload for t in store.list_traces("r", kind="tool_call")]
        assert status == "completed"
        assert any(t["tool"] == "memory_write" and t["ok"] for t in calls)
        assert (len(provider.calls) == 1) is (early and not writer)
        if writer:
            assert any("You are the final writer" in c["system"] for c in provider.calls)
    finally:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


def test_follow_up_projection_is_stable_across_recovery():
    from swarm_lab.harness.recap import shared_activity

    legacy = {"work_split": [{"agent_id": "lead", "files_written": 47, "messages": 55}]}
    assert shared_activity(legacy) == {"work_split": [{"agent_id": "lead"}]}
    public = shared_activity(dict(legacy, writers=[
        {"scope": "private", "path": "draft", "writes": {"lead": 3}},
        {"scope": "shared", "path": "public", "writes": {"lead": 2}},
    ]))
    assert public == {"work_split": [{"agent_id": "lead", "shared_file_count": 1}]}
    assert public == shared_activity(public)


def test_ownership_loss_is_distinct_from_a_bad_answer(tmp_path, monkeypatch):
    from swarm_lab.harness.activations import OwnershipLost

    async def expired(*args, **kwargs):
        raise OwnershipLost("Expired")

    monkeypatch.setattr(TeamworkEngine, "_run", expired)
    with pytest.raises(OwnershipLost):
        _run(tmp_path, _Script(None))
    assert RunStore(tmp_path / "runs.sqlite").get_run("r").stop_reason == "activation_ownership_lost"


@pytest.fixture
def exhibition():
    from swarm_lab import sdk
    from swarm_lab.experiments.registry import REGISTERED_STUDIES, TEAMWORK_PLUGINS
    key = "exhibition_catalog"
    try:
        yield sdk.register_document(key, goal="Publish the opening time", output="catalog.md",
                                    check=lambda text: None if "noon" in text else "Check the time")
    finally:
        REGISTERED_STUDIES.pop(key, None)
        TEAMWORK_PLUGINS.pop(key, None)


@pytest.mark.parametrize("read", ["fs_read", "inspect_artifact"])
def test_conflict_retains_private_draft_until_new_decision(tmp_path, exhibition, read):
    args = dict(path="catalog.md", scope="shared")

    def decide(agent, user, system):
        first = sum(c["agent"] == agent for c in provider.calls) == 1
        if agent == "a000" and not first:
            return "pass"
        actions = []
        if agent == "a001" and first:
            actions.append(dict(action="tool", tool=read, args=args if read == "fs_read" else {}))
        body = "Opening at noon" if agent == "a000" else "Private proposal for noon"
        actions.append(dict(action="tool", tool="fs_write", args=dict(args, content=body)))
        return json.dumps(dict(actions=actions))

    provider = _Script(decide)
    store, _, status, _ = _run(tmp_path, provider, experiment=exhibition, n_agents=2, rounds=2,
                               scheduling="rounds", speak_policy="all", context_policy=dict(calls_per_turn=1))
    writes = [t.payload for t in store.list_traces("r", kind="tool_call") if t.payload["tool"] == "fs_write"]
    assert [w["ok"] for w in writes] == [True, False, True]
    assert status == "completed"
    drafts = [c for c in provider.calls if "Private unsaved edit" in c["user"]]
    assert [c["agent"] for c in drafts] == ["a001"]
    assert "Private proposal for noon" in drafts[0]["user"]


@pytest.mark.parametrize("verdict,expected", [
    ("approve", "completed"), ("challenge", "failed"), ("overflow", "failed"), ("duplicate", "failed")
])
def test_final_approval_gate(tmp_path, exhibition, verdict, expected):
    def decide(agent, user, system):
        if "independent final reviewer" in system:
            raw = json.dumps(dict(verdict="approve" if verdict != "challenge" else verdict, quote="noon",
                                  reason="Checked this against the venue schedule."))
            if verdict == "overflow":
                return raw + " " * 30000 + "{}"
            if verdict == "duplicate":
                return '{"verdict":"challenge",' + raw[1:]
            return raw
        if len(provider.calls) == 1:
            return json.dumps(dict(action="tool", tool="fs_write",
                                   args=dict(path="catalog.md", scope="shared", content="Open at noon")))
        return "pass"

    provider = _Script(decide)
    policy = dict(track_changes=True, response_round=True, peer_critique=True, final_check=True,
                  require_final_approval=True, review_reference="curator-only-schedule", calls_per_turn=2)
    store, _, status, _ = _run(tmp_path, provider, experiment=exhibition, n_agents=2, rounds=4,
                               scheduling="rounds", speak_policy="all", context_policy=policy)
    assert status == expected
    assert sum("curator-only-schedule" in c["user"] for c in provider.calls) == 1
    assert all(("curator-only-schedule" in str(c)) == ("independent final reviewer" in c["system"])
               for c in provider.calls)
    if expected == "failed":
        assert store.get_run("r").stop_reason == "final_approval_missing"
