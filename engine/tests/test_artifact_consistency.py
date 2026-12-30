"""Canonical artifact identity, finalized vs current evidence, and read-only replay."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.capstone.artifact import select_canonical_artifact, validate_deck_markdown
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.types import RunAnalysis, RunConfig, RunMetrics, RunRecord, SwarmMessage, TraceEntry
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

REVISED = """---
marp: true
title: Revised deck
---

Opening slide now names a later 2026 claim.

---

Second slide still names a 2027 watch item.
"""

COMMENTS_ONLY = """---
marp: true
---

<!-- hidden opening -->

---

<!-- hidden close -->
"""


class _Scripted:
    name = "openai"
    default_model = "stub"

    def __init__(self, writes: dict[str, str]) -> None:
        self.writes = writes
        self.calls = 0
        self.mentor_artifacts: list[str] = []

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, messages, *, model=None, max_tokens=256):
        self.calls += 1
        user = messages[-1].content
        if user.startswith("Critique round"):
            self.mentor_artifacts.append(user)
            text = "Name the remaining gaps."
        else:
            found = __import__("re").search(r"You are (a\d+)", messages[0].content)
            if found is None:
                text = "Name the remaining gaps."
            elif found[1] == "a000" and user.startswith("Round 1 "):
                actions = [
                    {
                        "action": "tool",
                        "tool": "fs_write",
                        "args": {"path": path, "scope": "shared", "content": content},
                    }
                    for path, content in self.writes.items()
                ]
                text = json.dumps({"actions": actions})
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


def _manager(writes: dict[str, str], *, mentor: bool = True):
    root = Path(tempfile.mkdtemp())
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _Scripted(writes)
    registry._providers["openai"] = provider
    manager = RunManager(root / "runs.sqlite", registry)
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": mentor,
        }
    )
    manager.store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    asyncio.run(manager.engine.run("r", config, should_stop=lambda: False))
    return manager, root, provider, config


def _workspace_digest(root: Path) -> dict[str, str]:
    rows = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rows[str(path.relative_to(root))] = sha256(path.read_bytes()).hexdigest()
    return rows


def test_comments_only_slide_bodies_are_rejected() -> None:
    report = validate_deck_markdown(COMMENTS_ONLY)
    assert report["ok"] is False
    assert report["reason"] == "too_few_slides"


def test_canonical_selection_prefers_the_first_valid_alias(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write("slides.md", "x", agent_id="a000", round_index=1)
    space.shared.write("deck.md", VALID, agent_id="a000", round_index=1)
    selected = select_canonical_artifact(space, ("slides.md", "deck.md", "presentation.md"))
    assert selected["path"] == "deck.md"
    assert selected["text"] == VALID
    assert selected["sha256"] == sha256(VALID.encode()).hexdigest()
    assert selected["authored"] is True


def test_alias_mismatch_uses_one_canonical_artifact_everywhere() -> None:
    manager, root, provider, _config = _manager({"slides.md": "x", "deck.md": VALID})
    try:
        record = manager.store.get_run("r")
        assert record is not None
        assert record.status == "completed"
        assert record.metrics is not None and record.metrics.task_success is True
        stored = manager.store.get_teamwork("r")
        assert stored is not None
        identity = stored["artifact_identity"]
        assert identity["path"] == "deck.md"
        assert identity["sha256"] == sha256(VALID.encode()).hexdigest()
        assert stored["deck_markdown"] == VALID
        assert stored["artifact_structure"]["ok"] is True
        assert stored["artifact_current"] is True
        assert stored["artifact_authored"] is True
        assert stored["quality_role"] == "diagnostic"
        assert provider.mentor_artifacts
        assert all("Opening slide with a sourced 2026 claim." in text for text in provider.mentor_artifacts)
        assert all("Artifact:\nx\n" not in text for text in provider.mentor_artifacts)
        view = manager.replay("r")["teamwork"]
        assert view["artifact_identity"]["path"] == "deck.md"
        assert view["deck_markdown"] == VALID
        assert view["current"]["artifact_identity"]["path"] == "deck.md"
        assert view["current"]["deck_markdown"] == VALID
        html = (root / "workspaces" / "r" / "shared" / "deck.html").read_text(encoding="utf-8")
        assert "Opening slide with a sourced 2026 claim." in html
        assert ">x<" not in html
    finally:
        manager.close()


def test_comments_only_draft_does_not_complete() -> None:
    manager, root, provider, _config = _manager({"slides.md": COMMENTS_ONLY})
    try:
        record = manager.store.get_run("r")
        assert record is not None
        assert record.status == "failed"
        assert record.stop_reason == "required_artifact_invalid"
        assert record.metrics is not None and record.metrics.task_success is False
        stored = manager.store.get_teamwork("r")
        assert stored is not None
        assert stored["deck_produced"] is False
        assert stored["artifact_structure"]["ok"] is False
        assert stored["deliverable"]["state"] == "invalid"
        assert stored["deliverable"]["path"] == "slides.md"
        assert "mentor_critique" not in [event.kind for event in manager.store.list_events("r")]
        assert provider.mentor_artifacts == []
        (root / "workspaces" / "r" / "shared" / "slides.md").write_text(VALID, encoding="utf-8")
        observation = manager.replay("r")["teamwork"]
        assert observation["current"]["deliverable"]["state"] == "present"
        assert observation["deliverable"] == stored["deliverable"]
        assert manager.replay("r", view="dashboard")["teamwork"]["deliverable"] == stored["deliverable"]
    finally:
        manager.close()


def test_tampered_deck_bytes_lose_current_authorship_without_rewriting_history() -> None:
    manager, root, _provider, _config = _manager({"slides.md": VALID})
    try:
        stored = manager.store.get_teamwork("r")
        assert stored is not None
        assert stored["artifact_authored"] is True
        finalized_digest = stored["artifact_identity"]["sha256"]
        path = root / "workspaces" / "r" / "shared" / "slides.md"
        path.write_text(VALID.replace("2026", "1999"), encoding="utf-8")
        view = manager.replay("r")["teamwork"]
        assert view["artifact_authored"] is True
        assert view["artifact_identity"]["sha256"] == finalized_digest
        assert view["deck_markdown"] == VALID
        current = view["current"]
        assert current["artifact_authored"] is False
        assert current["artifact_identity"]["bytes_match_ledger"] is False
        assert current["artifact_identity"]["sha256"] != finalized_digest
        assert view["identity_changed"] is True
        analysis = asyncio.run(manager.analyze("r"))
        shared = next(fact for fact in analysis.evidence if fact.label == "Shared result")
        assert finalized_digest[:12] in shared.detail
        assert manager.store.get_teamwork("r")["artifact_identity"]["sha256"] == finalized_digest
    finally:
        manager.close()


def test_revision_changes_current_identity_and_keeps_finalized_version() -> None:
    manager, root, _provider, _config = _manager({"slides.md": VALID})
    try:
        stored = manager.store.get_teamwork("r")
        assert stored is not None
        space = SwarmSpace(root / "workspaces" / "r", ["a000", "a001", "a002"])
        space.shared.write("slides.md", REVISED, agent_id="a000", round_index=9)
        view = manager.replay("r")["teamwork"]
        assert view["artifact_identity"]["sha256"] == stored["artifact_identity"]["sha256"]
        assert view["artifact_identity"]["version"] == stored["artifact_identity"]["version"]
        assert view["current"]["artifact_identity"]["sha256"] == sha256(REVISED.encode()).hexdigest()
        assert view["current"]["artifact_identity"]["version"] > stored["artifact_identity"]["version"]
        assert view["current"]["artifact_revision"] is True
        assert view["identity_changed"] is True
        assert view["deck_markdown"] == VALID
        assert view["current"]["deck_markdown"] == REVISED
        dashboard = manager.replay("r", view="dashboard")["teamwork"]
        assert dashboard["presentation"]["slides"][0]["html"].count("Opening slide with a sourced 2026 claim") == 1
        assert "Opening slide now names" not in dashboard["presentation"]["slides"][0]["html"]
    finally:
        manager.close()


def test_summary_and_read_endpoints_do_not_write_workspace() -> None:
    manager, root, _provider, _config = _manager({"slides.md": VALID}, mentor=False)
    try:
        shared = root / "workspaces" / "r" / "shared"
        html = shared / "deck.html"
        assert html.is_file()
        html.unlink()
        before = _workspace_digest(root / "workspaces" / "r")
        summary = manager.replay("r", view="summary")
        dashboard = manager.replay("r", view="dashboard")
        full = manager.replay("r")
        teamwork = manager.teamwork("r")
        analysis = asyncio.run(manager.analyze("r"))
        after = _workspace_digest(root / "workspaces" / "r")
        assert after == before
        assert not html.exists()
        assert summary["teamwork"]["deck_html"]
        assert full["teamwork"]["finalized"]["deck_html"]
        assert len(dashboard["teamwork"]["presentation"]["slides"]) == 2
        assert teamwork["teamwork"]["current"]["deck_html"] in {None, ""}
        assert analysis.evidence is not None
        stored_analysis = manager.store.get_run("r").analysis
        replay_analysis = manager.replay("r")["analysis"]
        endpoint = asyncio.run(manager.analyze("r"))
        assert replay_analysis["summary"] == endpoint.summary
        if stored_analysis is not None:
            assert manager.replay("r")["analysis_stored"]["summary"] == stored_analysis.summary
    finally:
        manager.close()


@pytest.mark.parametrize("change", ["artifact", "trace", "message"])
def test_dashboard_uses_finalized_evidence_until_its_inputs_change(monkeypatch, change):
    manager, root, _provider, _config = _manager({"slides.md": VALID}, mentor=False)
    try:
        asyncio.run(manager._analyze_quietly("r"))
        archive = manager.store.get_teamwork("r")
        assert archive["dashboard_evidence"]["files"]["slides.md"]
        loaded = set()
        for name in ("list_traces", "list_messages"):
            original = getattr(manager.store, name)

            def read(*args, loader=original, kind=name, **kwargs):
                loaded.add(kind)
                return loader(*args, **kwargs)

            monkeypatch.setattr(manager.store, name, read)

        first = manager.replay("r", view="dashboard")["teamwork"]
        assert loaded == set()
        assert first["runtime"] == archive["runtime"]
        assert first["identity_changed"] is False

        if change == "artifact":
            path = root / "workspaces" / "r" / "shared" / "slides.md"
            times = path.stat()
            path.write_text(VALID.replace("2026", "1999"), encoding="utf-8")
            os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
        elif change == "trace":
            manager.store.append_trace(TraceEntry(
                run_id="r", seq=manager.store.next_trace_seq("r"), ts="later", kind="handoff",
                payload={"round": 1, "from_agent": "a000", "to_agent": "a001", "path": "notes.md"},
            ))
        else:
            manager.store.append_message(SwarmMessage(
                run_id="r", id="late-message", round=1, sender="a000", recipients=["a001"], text="A late observation.",
            ))

        updated = manager.replay("r", view="dashboard")["teamwork"]
        assert loaded == {"list_traces", "list_messages"}
        assert updated["identity_changed"] is (change == "artifact")
        assert updated["presentation"] == first["presentation"]
        assert manager.store.get_teamwork("r") == archive
    finally:
        manager.close()


@pytest.mark.asyncio
async def test_legacy_replay_and_analysis_agree_without_accepting_old_verdicts(tmp_path) -> None:
    manager = RunManager(tmp_path / "runs.sqlite", None)
    try:
        run = RunRecord(
            id="legacy",
            status="completed",
            created_at="t",
            config=RunConfig(experiment="capstone_roundup", provider="openai"),
            metrics=RunMetrics(task_success=True),
        )
        manager.store.create_run(run)
        manager.store.save_teamwork(
            "legacy",
            {
                "deck_produced": True,
                "deck_markdown": VALID,
                "quality": {"score": 1.0},
                "blog_produced": True,
                "blog_quality": {"factual": True},
            },
        )
        old = RunAnalysis(
            source="llm",
            provider="openai",
            model="fixture",
            generated_at="t",
            score=1,
            summary="Task success!",
            communication="",
            handoffs="",
            interactions="",
            agent_performance="",
        )
        manager.store.save_analysis("legacy", old)
        replay = manager.replay("legacy")
        analysis = await manager.analyze("legacy")
        assert replay["analysis"]["summary"] == analysis.summary
        assert replay["analysis"]["summary"] != old.summary
        assert replay["analysis"]["evidence"]
        assert replay["analysis_stored"]["summary"] == old.summary
        assert manager.store.get_run("legacy").analysis.summary == old.summary
        view = replay["teamwork"]
        assert view["deck_markdown"] == VALID
        assert view["quality"]["score"] == 1.0
        assert view["quality_role"] == "diagnostic"
        assert view["evidence_view"] == "finalized"
        shared = next(fact for fact in analysis.evidence if fact.label == "Shared result")
        assert "quality check" in shared.detail
    finally:
        manager.close()
