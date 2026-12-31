"""Capstone structural draft checks. No network and no paid calls."""

import asyncio
import json
import tempfile
from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.capstone.artifact import validate_deck_markdown, validate_shared_deck
from swarm_lab.experiments.capstone.mock import SLIDES_DRAFT, SLIDES_REVIEWED, SLIDES_REVISED
from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus

VALID = """---
marp: true
title: Ordinary deck
---

Opening slide with a sourced 2026 claim.

---

Second slide names a 2027 watch item.
"""

COMMENT_FORM = """# Opening title
<!-- marp: true -->
<!-- theme: default -->

Opening slide with a sourced 2026 claim.

---

Second slide names a 2027 watch item.
"""

NO_MARP_DIRECTIVE = """# Opening title

Opening slide with a sourced 2026 claim.

---

Second slide names a 2027 watch item.
"""


def test_mock_decks_remain_structurally_valid() -> None:
    for deck in (SLIDES_DRAFT, SLIDES_REVIEWED, SLIDES_REVISED, VALID):
        report = validate_deck_markdown(deck)
        assert report["ok"] is True
        assert report["reason"] is None
        assert report["slide_bodies"] >= 2


def test_html_comment_marp_directive_is_accepted_and_missing_directive_is_rejected() -> None:
    accepted = validate_deck_markdown(COMMENT_FORM)
    assert accepted["ok"] is True
    assert accepted["reason"] is None
    assert accepted["slide_bodies"] >= 2
    rejected = validate_deck_markdown(NO_MARP_DIRECTIVE)
    assert rejected["ok"] is False
    assert rejected["reason"] == "not_marp"
    assert rejected["detail"]


def test_empty_whitespace_placeholder_and_one_character_are_rejected() -> None:
    cases = {
        "": "empty",
        "   \n\t": "empty",
        "x": "placeholder",
        "# x": "placeholder",
        "TODO": "placeholder",
        "draft": "placeholder",
        "---\nmarp: true\n---\n\n# Draft\n": "placeholder",
        "---\nmarp: true\n---\n\n# Only one real slide body here.\n": "too_few_slides",
        "---\nmarp: true\n---\n\n<!-- hidden opening -->\n\n---\n\n<!-- hidden close -->\n": "too_few_slides",
        "# Opening\n\nA sourced claim.\n\n---\n\n# Outlook\n\nA watch item.\n": "not_marp",
    }
    for text, reason in cases.items():
        report = validate_deck_markdown(text)
        assert report["ok"] is False
        assert report["reason"] == reason
        assert report["detail"]


def test_shared_names_accept_the_first_valid_required_file(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write("slides.md", "x", agent_id="a000", round_index=1)
    space.shared.write("deck.md", VALID, agent_id="a000", round_index=1)
    report = validate_shared_deck(space, ("slides.md", "deck.md", "presentation.md"))
    assert report["ok"] is True
    assert report["path"] == "deck.md"


def test_capstone_review_checks_links_on_evidence_slides_and_pairs_methods_with_limits(tmp_path) -> None:
    to_review = """---
marp: true
---

# 2026 results
We used a baseline.

---

# 2027 forecast
Two speculative scenarios.

---

# Sources and limitations
[Study A](https://example.com/a) and [Study B](https://example.com/b).
"""
    space = SwarmSpace(tmp_path, ["a000"])
    plugin = CapstonePlugin()
    space.shared.write("slides.md", "draft", agent_id="a000", round_index=1)
    space.shared.write("deck.md", to_review, agent_id="a000", round_index=1)
    assert not any(check["met"] for check in plugin.review_draft(space.shared)[:3])

    revised = to_review.replace("We used a baseline.", (
        "We used a baseline from [Study A](https://example.com/a) and "
        "[Study B](https://example.com/b). A limitation was the size of the sample."
    )).replace("Two speculative scenarios.", "Watch the measured tool failure threshold.")
    space.shared.write("deck.md", revised, agent_id="a000", round_index=2)
    assert all(check["met"] for check in plugin.review_draft(space.shared))


class _Write:
    name = "openai"
    default_model = "stub"

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, messages, *, model=None, max_tokens=256):
        self.calls += 1
        found = __import__("re").search(r"You are (a\d+)", messages[0].content)
        if found is None:
            text = "Name the remaining gaps."
        elif found[1] == "a000" and messages[-1].content.startswith("Round 1 "):
            text = json.dumps({"actions": [{
                "action": "tool",
                "tool": "fs_write",
                "args": {"path": "slides.md", "scope": "shared", "content": self.content},
            }]})
        else:
            text = json.dumps({"actions": [{"action": "pass"}]})
        return CompletionResult(
            text=text,
            provider="openai",
            model=model or "stub",
            input_tokens=20,
            output_tokens=8,
            latency_ms=1,
        )

    async def complete_once(self, messages, *, model, max_tokens):
        completion = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (20, 8), None, completion)


def _run(content: str):
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _Write(content)
    registry._providers["openai"] = provider
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": True,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, metrics = asyncio.run(
        TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
    )
    return store, root, status, metrics, provider, config


def test_invalid_drafts_skip_critique_and_do_not_complete() -> None:
    for content in ("", "   ", "x", "TODO", "---\nmarp: true\n---\n\n# Draft\n"):
        store, root, status, metrics, provider, _config = _run(content)
        record = store.get_run("r")
        assert record is not None
        assert status == "failed"
        assert record.status == "failed"
        reason = "required_artifact_invalid" if content.strip() else "required_artifact_missing"
        assert record.stop_reason == reason
        assert metrics.task_success is False
        events = store.list_events("r")
        kinds = [event.kind for event in events]
        assert "downstream_skipped" in kinds
        assert "follow_up_started" not in kinds
        assert "mentor_critique" not in kinds
        skip = next(event for event in events if event.kind == "downstream_skipped")
        assert skip.payload["reason"] == reason
        assert skip.payload["artifact_reason"]
        teamwork = store.get_teamwork("r")
        assert teamwork is not None
        assert teamwork["deck_produced"] is False
        assert teamwork["artifact_structure"]["ok"] is False
        assert teamwork["quality_is_structural"] is False
        main_prompts = [event for event in events if event.kind == "prompt"]
        assert provider.calls == len(main_prompts)
        assert (root / "ws" / "r" / "shared" / "slides.md").is_file() == bool(content.strip())


def test_valid_draft_can_run_downstream_and_reports_structure_apart_from_quality() -> None:
    store, root, status, metrics, provider, _config = _run(VALID)
    record = store.get_run("r")
    assert record is not None
    assert status in {"completed", "failed", "budget_exhausted"}
    events = store.list_events("r")
    kinds = [event.kind for event in events]
    assert "downstream_skipped" not in kinds
    assert "follow_up_started" in kinds
    assert "mentor_critique" in kinds
    teamwork = store.get_teamwork("r")
    assert teamwork is not None
    assert teamwork["artifact_structure"]["ok"] is True
    assert teamwork["deck_produced"] is True
    assert teamwork["artifact_rendered"] is True
    assert teamwork["artifact_current"] is True
    assert teamwork["artifact_authored"] is True
    assert teamwork["quality_is_structural"] is False
    assert "score" in (teamwork.get("quality") or {})
    assert metrics.task_success is True
    assert (root / "ws" / "r" / "shared" / "slides.md").read_text(encoding="utf-8") == VALID
    assert provider.calls > 0


def test_replay_refresh_keeps_structure_separate_from_quality(tmp_path) -> None:
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = _Write("x")
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": True,
        }
    )
    manager.store.create_run(RunRecord(id="one", status="running", config=config, created_at="t"))
    asyncio.run(manager.engine.run("one", config, should_stop=lambda: False))
    view = manager.replay("one")["teamwork"]
    assert view["deck_produced"] is False
    assert view["artifact_structure"]["reason"] == "placeholder"
    assert view["artifact_rendered"] is True
    assert view["quality_is_structural"] is False
    plugin = CapstonePlugin()
    space = SwarmSpace(tmp_path / "one", ["a000", "a001", "a002"])
    report = plugin.required_artifact_report(space)
    assert report["ok"] is False
