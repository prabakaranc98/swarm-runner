"""fs_write must name shared or private. No network and no paid calls."""

import asyncio
import json
import tempfile
from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.capstone.artifact import validate_shared_deck
from swarm_lab.experiments.capstone.prompts import TOOLS_HELP
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus

DECK = """---
marp: true
title: Ordinary deck
---

Opening slide with a sourced 2026 claim.

---

Second slide names a 2027 watch item.
"""


def _write(space: SwarmSpace, agent_id: str, **args):
    return run_agent_tool(
        space,
        agent_id=agent_id,
        round_index=1,
        tool="fs_write",
        args=args,
        live_search=False,
    )


def test_omitted_scope_is_rejected_and_does_not_hide_a_private_deck(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    omitted = _write(space, "a000", path="slides.md", content=DECK)
    assert omitted["ok"] is False
    assert "name shared or private" in omitted["error"]
    assert not (space.agent("a000").root / "slides.md").exists()
    assert not (space.shared.root / "slides.md").exists()
    assert validate_shared_deck(space, ("slides.md", "deck.md", "presentation.md"))["ok"] is False

    private = _write(space, "a000", path="slides.md", scope="private", content=DECK)
    assert private["ok"] is True
    assert (space.agent("a000").root / "slides.md").read_text(encoding="utf-8") == DECK
    assert not (space.shared.root / "slides.md").exists()
    assert validate_shared_deck(space, ("slides.md", "deck.md", "presentation.md"))["ok"] is False
    listing = space.combined_listing("a001")
    assert "slides.md" not in listing

    shared = _write(space, "a000", path="slides.md", scope="shared", content=DECK)
    assert shared["ok"] is True
    assert validate_shared_deck(space, ("slides.md", "deck.md", "presentation.md"))["ok"] is True
    assert "slides.md" in space.combined_listing("a001")


def test_named_scope_keeps_claim_and_stale_write_refusal(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    claimed = run_agent_tool(
        space,
        agent_id="a000",
        round_index=1,
        tool="claim",
        args={"key": "slides.md"},
        live_search=False,
    )
    assert claimed["ok"] is True
    blocked = _write(space, "a001", path="slides.md", scope="shared", content=DECK)
    assert blocked["ok"] is False
    assert "claimed by a000" in blocked["error"]

    first = _write(space, "a000", path="slides.md", scope="shared", content=DECK)
    assert first["ok"] is True
    stale = _write(space, "a001", path="slides.md", scope="shared", content=DECK + "\nLater.\n")
    assert stale["ok"] is False
    assert space.shared.read("slides.md", limit=0) == DECK


def test_capstone_help_requires_named_write_scope() -> None:
    assert "fs_write must name scope shared or private" in TOOLS_HELP
    assert '"scope":"private"' in TOOLS_HELP
    assert '"path":"notes/research.md","content"' not in TOOLS_HELP


class _OmitScope:
    name = "openai"
    default_model = "stub"

    def __init__(self) -> None:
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
                "args": {"path": "slides.md", "content": DECK},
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


def test_live_omitted_scope_write_fails_closed_without_a_shared_deck() -> None:
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _OmitScope()
    registry._providers["openai"] = provider
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": False,
            "budget_usd": 0,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, _metrics = asyncio.run(
        TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
    )
    record = store.get_run("r")
    assert record is not None
    assert status == "failed"
    assert record.stop_reason == "required_artifact_missing"
    writes = [
        entry.payload
        for entry in store.list_traces("r", kind="tool_call")
        if entry.payload.get("tool") == "fs_write"
    ]
    assert writes
    assert all(row["ok"] is False for row in writes)
    assert all("name shared or private" in str(row.get("error") or "") for row in writes)
    assert not (root / "ws" / "r" / "shared" / "slides.md").exists()
    assert not (root / "ws" / "r" / "agents" / "a000" / "slides.md").exists()
    assert record.budget is not None
    assert record.budget.tokens_used > 0
