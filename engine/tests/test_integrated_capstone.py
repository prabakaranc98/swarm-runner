"""No-network capstone fixture for the integrated trace, provenance, and budget."""

import json
import re

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.context import PROMPT_CHARS
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.types import RunRecord
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult

BLOG = "# What the team decided\n\nKeep confirmed findings apart from watch items.\n"
SLIDES = "---\nmarp: true\n---\n\n# Integrated draft\n\nThe first slide keeps a sourced 2026 claim.\n\n---\n\n# Outlook\n\nThe second slide names a 2027 watch item.\n"


def tool(name, **args):
    return {"action": "tool", "tool": name, "args": args}


class _Strict:
    name = "openai"
    default_model = "fixture"

    def __init__(self, policy):
        self.policy = policy
        self.calls = 0

    def available(self):
        return True

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, *args, **kwargs):
        pytest.fail("unbounded completion was dispatched")

    async def complete_once(self, messages, *, model, max_tokens):
        self.calls += 1
        text = self.policy(messages)
        completion = CompletionResult(
            text=text,
            provider="openai",
            model=model,
            input_tokens=20,
            output_tokens=8,
            latency_ms=1,
        )
        return AttemptReply(model, (20, 8), None, completion)


def _positive(messages):
    found = re.search(r"You are (a\d+)", messages[0].content)
    if found is None:
        return "The draft is present. Name the remaining gaps."
    prompt = messages[-1].content
    agent = found[1]
    stage = prompt.splitlines()[0]
    actions = [{"action": "pass"}]
    if agent == "a000" and stage.startswith("Round 1 "):
        actions = [tool("fs_write", path="slides.md", scope="shared", content=SLIDES)]
    elif agent == "a000" and stage.startswith("Blog round 1 "):
        actions = [tool("fs_write", path="blog.md", content=BLOG), tool("publish", path="blog.md")]
    return json.dumps({"actions": actions})


def _talk(messages):
    if re.search(r"You are (a\d+)", messages[0].content) is None:
        return "The draft is missing."
    return json.dumps({"actions": [{"action": "say", "text": "Still talking."}]})


async def _run(tmp_path, policy, **overrides):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _Strict(policy)
    registry._providers["openai"] = provider
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config({
        "experiment": "capstone_roundup",
        "provider": "openai",
        "model": "fixture",
        "n_agents": 3,
        "rounds": 1,
        "mentor_enabled": True,
        "purpose": "work",
        "budget_usd": 0,
        **overrides,
    })
    manager.store.create_run(RunRecord(id="integrated", status="running", config=config, created_at="t"))
    status, _metrics = await manager.engine.run("integrated", config, should_stop=lambda: False)
    return manager, provider, status, config


@pytest.mark.asyncio
async def test_integrated_positive_and_negative_capstone(tmp_path):
    manager, provider, status, config = await _run(tmp_path / "positive", _positive)
    record = manager.store.get_run("integrated")
    assert record is not None
    assert config.budget_tokens == 400_000
    assert record.budget is not None
    assert record.budget.strict_tokens is True
    assert record.budget.budget_tokens == 400_000
    assert 0 < record.budget.tokens_used <= 400_000
    assert status in {"completed", "failed", "budget_exhausted"}

    shared = manager.workspace_root / "integrated" / "shared"
    raw_slides = (shared / "slides.md").read_text(encoding="utf-8")
    raw_blog = (shared / "blog.md").read_text(encoding="utf-8")
    raw_recap = (shared / "trace-recap.md").read_text(encoding="utf-8")
    assert "Integrated draft" in raw_slides
    assert raw_blog == BLOG
    assert raw_recap.startswith("# Generated trace recap")

    replay = manager.replay("integrated")
    view = replay["teamwork"]
    assert view["blog_status"] == "agent_authored"
    assert view["blog_markdown"] == BLOG
    assert view["trace_recap_path"] == "trace-recap.md"
    assert view["blog_provenance"]["sha256"]
    events = replay["events"]
    assert any(event["kind"] == "follow_up_started" for event in events)
    assert any(event["kind"] == "mentor_critique" for event in events)
    assert "downstream_skipped" not in {event["kind"] for event in events}
    prompts = [event for event in events if event["kind"] == "prompt"]
    assert prompts
    for event in prompts:
        messages = event["payload"]["messages"]
        blob = "\n".join(item["content"] for item in messages)
        assert sum(len(item["content"]) for item in messages) <= PROMPT_CHARS
        for ref in event["payload"].get("input_refs") or []:
            assert ref in blob
    attempts = [entry["payload"] for entry in replay["trace"] if entry["kind"] == "model_attempt"]
    settled = [entry for entry in attempts if entry["state"] == "settled"]
    assert settled
    assert len(settled) == provider.calls
    assert {entry["phase"] for entry in settled} >= {"main", "blog", "mentor"}

    negative, talk, neg_status, _config = await _run(tmp_path / "negative", _talk)
    neg = negative.store.get_run("integrated")
    assert neg is not None
    assert neg_status == "failed"
    assert neg.stop_reason == "required_artifact_missing"
    assert neg.budget is not None
    assert neg.budget.strict_tokens is True
    assert neg.budget.tokens_used <= 400_000
    neg_events = negative.store.list_events("integrated")
    kinds = [event.kind for event in neg_events]
    assert "downstream_skipped" in kinds
    assert "follow_up_started" not in kinds
    assert "mentor_critique" not in kinds
    assert not (negative.workspace_root / "integrated" / "shared" / "slides.md").exists()
    assert talk.calls == len([event for event in neg_events if event.kind == "prompt"])
