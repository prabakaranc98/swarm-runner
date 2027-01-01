"""Regressions for the three lab element gaps. No network and no paid calls."""

import asyncio
import tempfile
from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus


def test_inspect_artifact_defaults_to_shared_scope(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write(
        "slides.md",
        "---\nmarp: true\n---\n\n# Shared draft\n",
        agent_id="a000",
        round_index=1,
    )
    outcome = run_agent_tool(
        space,
        agent_id="a000",
        round_index=1,
        tool="inspect_artifact",
        args={"path": "slides.md"},
        live_search=False,
    )
    assert outcome["ok"] is True
    assert outcome["result"]["scope"] == "shared"
    assert outcome["result"]["rendered_path"] == "deck.html"


class _BoundedStub:
    name = "openai"
    default_model = "stub"

    def available(self) -> bool:
        return True

    def status(self) -> ProviderStatus:
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000


class _Boom(_BoundedStub):
    async def complete_once(self, messages, *, model, max_tokens):
        raise ProviderError("stub provider failure")


class _Talk(_BoundedStub):
    async def complete_once(self, messages, *, model, max_tokens):
        return AttemptReply(
            model, (20, 2), None,
            CompletionResult(
                text="ok", provider="openai", model=model, input_tokens=20, output_tokens=2, latency_ms=1,
            ),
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
            "mentor_enabled": False,
            "rounds": 1,
            **overrides,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    error = None
    status = None
    try:
        status, _metrics = asyncio.run(
            TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
        )
    except ProviderError as exc:
        error = exc
    return store, root, status, error


def test_provider_failure_records_run_failed_without_seq_collision() -> None:
    store, _root, status, error = _run(_Boom())
    assert isinstance(error, ProviderError)
    record = store.get_run("r")
    assert record is not None
    assert record.status == "failed"
    assert record.error == "stub provider failure"
    events = store.list_events("r")
    assert events[-1].kind == "run_failed"
    seqs = [event.seq for event in events]
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))
    assert status is None


def test_talk_only_capstone_does_not_complete_without_a_deck() -> None:
    store, root, status, error = _run(_Talk())
    assert error is None
    assert status == "failed"
    record = store.get_run("r")
    assert record is not None
    assert record.status == "failed"
    assert record.stop_reason == "required_artifact_missing"
    shared = root / "ws" / "r" / "shared"
    assert not (shared / "slides.md").exists()
    assert record.error and "slides.md" in record.error


def test_old_completed_run_without_a_deck_still_reads() -> None:
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    config = resolve_run_config({"experiment": "capstone_roundup", "provider": "mock", "seed": 1})
    store.create_run(
        RunRecord(
            id="old",
            status="completed",
            config=config,
            created_at="t",
            stop_reason="rounds_completed",
        )
    )
    record = store.get_run("old")
    assert record is not None
    assert record.status == "completed"
    assert record.stop_reason == "rounds_completed"


def test_html_inspection_is_read_only_and_bound_to_requested_page(tmp_path):
    space = SwarmSpace(tmp_path / "pages", ["author"])
    space.shared.write("concert.html", "<h1>Quartet</h1>", agent_id="author", round_index=1)

    def inspect(path):
        outcome = run_agent_tool(space, agent_id="author", round_index=2, tool="inspect_artifact",
                                 args={"path": path}, live_search=False)
        assert outcome["ok"]
        assert outcome["result"]["rendered_path"] == path
        return outcome["result"]["rendered_excerpt"]

    assert "Quartet" in inspect("concert.html")
    assert not (space.shared.root / "view.html").exists()
    space.shared.write("view.html", "<h1>Other</h1>", agent_id="author", round_index=2)
    space.shared.write("design.md", "Lighting", agent_id="author", round_index=2)
    space.shared.write("lunchbox.html", "<h1>Unrelated</h1>", agent_id="author", round_index=2)
    assert "Quartet" in inspect("concert.html")
    assert "Lighting" in inspect("design.md")
    assert "Other" in inspect("view.html")
