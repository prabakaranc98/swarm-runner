"""Phase gates and bounded prompt context. No network and no paid calls."""

import asyncio
import tempfile
from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.context import (
    CRITIQUE_CHARS,
    LISTING_CHARS,
    PROMPT_CHARS,
    RECAP_CHARS,
    TOOL_RESULT_CHARS,
    bound_text,
    bound_tool_result,
    prompt_chars,
)
from swarm_lab.harness.mentor import mentor_messages
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import RunRecord
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus


class _Talk:
    name = "openai"
    default_model = "stub"

    def __init__(self) -> None:
        self.calls = 0
        self.prompts: list[int] = []

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, messages, *, model=None, max_tokens=256):
        self.calls += 1
        self.prompts.append(sum(len(item.content) for item in messages))
        return CompletionResult(
            text="ok",
            provider="openai",
            model=model or "stub",
            input_tokens=20,
            output_tokens=2,
            latency_ms=1,
        )

    async def complete_once(self, messages, *, model, max_tokens):
        completion = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(
            model,
            (completion.input_tokens, completion.output_tokens),
            None,
            completion,
        )


class _DeckThenTalk(_Talk):
    async def complete(self, messages, *, model=None, max_tokens=256):
        self.calls += 1
        self.prompts.append(sum(len(item.content) for item in messages))
        blob = "\n".join(item.content for item in messages)
        if "slides.md" not in blob or "Missing from shared context" in blob:
            text = (
                'Write the deck.\n{"action":"tool","tool":"fs_write","args":'
                '{"path":"slides.md","scope":"shared","content":"---\\nmarp: true\\n---\\n\\n# Opening\\n\\nStudents need a sourced 2026 briefing.\\n\\n---\\n\\n# Outlook\\n\\nResearchers should watch 2027 evaluation claims.\\n"}}'
            )
        else:
            text = "ok"
        return CompletionResult(
            text=text,
            provider="openai",
            model=model or "stub",
            input_tokens=20,
            output_tokens=8,
            latency_ms=1,
        )


def _run(provider, **overrides):
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = provider
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": True,
            **overrides,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, _metrics = asyncio.run(
        TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
    )
    return store, root, status, config


def test_absent_draft_skips_downstream_model_calls() -> None:
    provider = _Talk()
    store, root, status, config = _run(provider)
    assert status == "failed"
    record = store.get_run("r")
    assert record is not None
    assert record.status == "failed"
    assert record.stop_reason == "required_artifact_missing"
    events = store.list_events("r")
    kinds = [event.kind for event in events]
    assert "downstream_skipped" in kinds
    assert "follow_up_started" not in kinds
    assert "mentor_critique" not in kinds
    phases = {
        event.payload.get("phase") or "main"
        for event in events
        if event.kind == "round_started"
    }
    assert phases == {"main"}
    skip = next(event for event in events if event.kind == "downstream_skipped")
    assert skip.payload["reason"] == "required_artifact_missing"
    assert "slides.md" in skip.payload["missing"]
    main_prompts = [event for event in events if event.kind == "prompt"]
    assert provider.calls == len(main_prompts)
    assert not (root / "ws" / "r" / "shared" / "slides.md").exists()
    assert config.budget_tokens == 2_000_000


def test_present_draft_still_runs_blog_and_mentor() -> None:
    provider = _DeckThenTalk()
    store, root, status, _config = _run(provider, mentor_enabled=True)
    shared = root / "ws" / "r" / "shared"
    assert (shared / "slides.md").is_file()
    events = store.list_events("r")
    kinds = [event.kind for event in events]
    assert "downstream_skipped" not in kinds
    assert "follow_up_started" in kinds
    assert "mentor_critique" in kinds
    phases = {
        event.payload.get("phase")
        for event in events
        if event.kind == "round_started"
    }
    assert "blog" in phases
    assert "mentor_revision" in phases
    assert status in {"completed", "failed", "budget_exhausted"}
    assert provider.calls > 0


def test_worst_case_context_stays_bounded_and_keeps_goal_change_and_error() -> None:
    goal = "Goal: produce the shared deck"
    notice = "Changed: slides.md v3 by a001"
    error = "Error: slides.md is missing"
    huge = "x" * 50_000
    listing = bound_text(
        f"{goal}\n{notice}\n{huge}",
        LISTING_CHARS,
        durable="shared file ledger",
        keep=[goal, notice],
    )
    recap = bound_text(huge, RECAP_CHARS, durable="run traces", keep=[goal])
    critique = bound_text(huge, CRITIQUE_CHARS, durable="mentor_critique event 1")
    tool = bound_tool_result(
        '{"ok": false, "error": "slides.md is missing", "content": "' + huge + '"}',
        durable="memory/last-tool-result.txt",
    )
    mentor = mentor_messages(deck=huge, blog=huge, critique_round=1)
    assert len(listing) <= LISTING_CHARS + 80
    assert len(recap) <= RECAP_CHARS + 80
    assert len(critique) <= CRITIQUE_CHARS + 80
    assert len(tool) <= TOOL_RESULT_CHARS + 120
    assert goal in listing
    assert notice in listing
    assert "shared file ledger" in listing
    assert "run traces" in recap
    assert error in tool
    assert "memory/last-tool-result.txt" in tool
    assert prompt_chars(mentor) < PROMPT_CHARS
    assert "shared artifact file" in mentor[1].content
    assert "shared/blog.md" in mentor[1].content

    provider = _DeckThenTalk()
    store, _root, _status, _config = _run(provider)
    prompts = [event for event in store.list_events("r") if event.kind == "prompt"]
    assert prompts
    sizes = []
    for event in prompts:
        messages = event.payload.get("messages") or []
        size = sum(len(str(item.get("content") or "")) for item in messages)
        sizes.append(size)
        blob = "\n".join(str(item.get("content") or "") for item in messages)
        assert "Shared objective:" in blob or "Follow-up objective:" in blob or "Goal:" in blob
        assert size <= PROMPT_CHARS
    assert max(sizes) <= PROMPT_CHARS
