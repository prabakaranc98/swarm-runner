"""An unused claim must not keep a missing file looking owned. No paid calls."""

import asyncio
import json
import re
import tempfile
from pathlib import Path

from swarm_lab.config import Settings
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


class _ClaimThenPass:
    name = "openai"
    default_model = "stub"

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []
        self.claimed = False
        self.wrote = False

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
        self.calls.append({"agent": agent, "user": user})
        if agent == "a000" and "Round 1 of" in user and not self.claimed:
            self.claimed = True
            text = json.dumps({"actions": [{"action": "tool", "tool": "claim", "args": {"key": "slides.md"}}]})
        elif (
            agent == "a001"
            and "Round 1 of" in user
            and not self.wrote
            and "Missing from shared context: slides.md" in user
            and "slides.md claimed by a000" not in user
        ):
            self.wrote = True
            text = json.dumps({"actions": [{
                "action": "tool",
                "tool": "fs_write",
                "args": {"path": "slides.md", "scope": "shared", "content": DECK},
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


def test_unfulfilled_claim_leaves_the_missing_file_writable(tmp_path) -> None:
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = _ClaimThenPass()
    registry._providers["openai"] = provider
    config = resolve_run_config(
        {
            "experiment": "capstone_roundup",
            "provider": "openai",
            "model": "gpt-4o-2024-08-06",
            "seed": 7,
            "n_agents": 3,
            "rounds": 1,
            "mentor_enabled": False,
            "concurrency": 1,
            "budget_usd": 0,
        }
    )
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    status, _metrics = asyncio.run(
        TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False)
    )
    record = store.get_run("r")
    assert record is not None
    claims = [
        entry.payload
        for entry in store.list_traces("r", kind="tool_call")
        if entry.payload.get("tool") == "claim"
    ]
    writes = [
        entry.payload
        for entry in store.list_traces("r", kind="tool_call")
        if entry.payload.get("tool") == "fs_write"
    ]
    assert claims and claims[0]["agent_id"] == "a000" and claims[0]["ok"] is True
    a001_prompts = [call["user"] for call in provider.calls if call["agent"] == "a001"]
    assert a001_prompts
    assert "Missing from shared context: slides.md" in a001_prompts[0]
    assert "slides.md claimed by a000" not in a001_prompts[0]
    assert writes and writes[0]["agent_id"] == "a001" and writes[0]["ok"] is True
    assert (root / "ws" / "r" / "shared" / "slides.md").read_text(encoding="utf-8") == DECK
    assert status in {"completed", "failed"}
    assert record.budget is not None
    assert record.budget.tokens_used > 0


def test_held_claim_stale_write_and_omitted_scope_still_hold(tmp_path) -> None:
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
    blocked = run_agent_tool(
        space,
        agent_id="a001",
        round_index=1,
        tool="fs_write",
        args={"path": "slides.md", "scope": "shared", "content": DECK},
        live_search=False,
    )
    assert blocked["ok"] is False
    assert "claimed by a000" in blocked["error"]

    omitted = run_agent_tool(
        space,
        agent_id="a000",
        round_index=1,
        tool="fs_write",
        args={"path": "notes.md", "content": "private note"},
        live_search=False,
    )
    assert omitted["ok"] is False
    assert "name shared or private" in omitted["error"]

    space.release_unfulfilled_claims("a000")
    first = run_agent_tool(
        space,
        agent_id="a000",
        round_index=1,
        tool="fs_write",
        args={"path": "slides.md", "scope": "shared", "content": DECK},
        live_search=False,
    )
    assert first["ok"] is True
    stale = run_agent_tool(
        space,
        agent_id="a001",
        round_index=1,
        tool="fs_write",
        args={"path": "slides.md", "scope": "shared", "content": DECK + "\nLater.\n"},
        live_search=False,
    )
    assert stale["ok"] is False
    assert space.shared.read("slides.md", limit=0) == DECK
