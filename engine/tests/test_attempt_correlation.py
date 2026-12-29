"""Strict attempts stay linked to the turn that accepted them. No network."""

import json

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.types import RunRecord
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult

SLIDES = "---\nmarp: true\n---\n\n# Linked draft\n\nThe first slide keeps a sourced 2026 claim.\n\n---\n\n# Outlook\n\nThe second slide names a 2027 watch item.\n"


class _Linked:
    name = "openai"
    default_model = "fixture"

    def available(self):
        return True

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete(self, *args, **kwargs):
        pytest.fail("unbounded completion was dispatched")

    async def complete_once(self, messages, *, model, max_tokens):
        found = __import__("re").search(r"You are (a\d+)", messages[0].content)
        if found is None:
            text = "Name the remaining gaps."
        elif found[1] == "a000" and messages[-1].content.startswith("Round 1 "):
            text = json.dumps({"actions": [{
                "action": "tool",
                "tool": "fs_write",
                "args": {"path": "slides.md", "scope": "shared", "content": SLIDES},
            }]})
        else:
            text = json.dumps({"actions": [{"action": "pass"}]})
        completion = CompletionResult(
            text=text, provider="openai", model=model, input_tokens=20, output_tokens=8, latency_ms=1,
        )
        return AttemptReply(model, (20, 8), "fixture-id", completion)


@pytest.mark.asyncio
async def test_model_attempt_links_to_turn_and_accepted_reply(tmp_path):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = _Linked()
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config({
        "experiment": "capstone_roundup",
        "provider": "openai",
        "model": "fixture",
        "n_agents": 3,
        "rounds": 1,
        "blog_rounds": 1,
        "mentor_enabled": True,
        "mentor_critique_rounds": 1,
        "mentor_revision_rounds": 1,
        "purpose": "work",
        "budget_usd": 0,
    })
    manager.store.create_run(RunRecord(id="link", status="running", config=config, created_at="t"))
    await manager.engine.run("link", config, should_stop=lambda: False)

    attempts = [entry.payload for entry in manager.store.list_traces("link", kind="model_attempt")]
    settled = [row for row in attempts if row["state"] == "settled"]
    assert settled
    assert all(row.get("turn_id") for row in settled)
    replies = [event.payload for event in manager.store.list_events("link") if event.kind == "reply"]
    assert replies
    by_attempt = {row["attempt_id"]: row for row in settled}
    for reply in replies:
        assert reply["attempt_id"] in by_attempt
        assert by_attempt[reply["attempt_id"]]["turn_id"] == reply["turn_id"]
    critiques = [event.payload for event in manager.store.list_events("link") if event.kind == "mentor_critique"]
    assert critiques
    assert critiques[0]["turn_id"] == "mentor.1"
    assert critiques[0]["attempt_id"] in by_attempt
    prompts = [event.payload for event in manager.store.list_events("link") if event.kind == "prompt"]
    assert prompts
    assert all(sum(len(item["content"]) for item in row["messages"]) <= 12_000 for row in prompts)
