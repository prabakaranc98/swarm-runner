import json
import re
from hashlib import sha256

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.artifact_provenance import blog_artifacts
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult


NOTE = "notes/decision.md"
BLOG = "# What the team decided\n\nKeep confirmed findings apart from watch items.\n"
SECRET = "PRIVATE-NOT-PART-OF-THE-ACTIONS"


def tool(name, *, uses=(), **args):
    return {"action": "tool", "tool": name, "args": args, "uses": list(uses)}


class FixtureProvider:
    """Exercises the provider-backed path locally. Never calls a model or the web."""

    name = "openai"
    default_model = "fixture"

    def __init__(self):
        self.steps = {}

    def available(self):
        return True

    def strict_bound(self, model, max_tokens):
        return 2_000 if model and 0 < max_tokens <= 4_096 else None

    async def complete_once(self, messages, *, model, max_tokens):
        completion = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(
            model,
            (completion.input_tokens, completion.output_tokens),
            None,
            completion,
        )

    async def complete(self, messages, *, model=None, max_tokens=256):
        prompt = messages[-1].content
        agent = re.search(r"You are (a\d+)", messages[0].content)[1]
        stage = next((line for line in prompt.splitlines() if line.startswith(("Round ", "Blog round "))), "")
        key = (agent, stage)
        step = self.steps.get(key, 0)
        self.steps[key] = step + 1
        refs = re.findall(r'"read_ref": "([^"]+)"', prompt)
        actions = [{"action": "pass"}]
        if agent == "a000" and stage.startswith("Round 1 ") and step == 0:
            actions = [
                tool("claim", key=NOTE),
                tool("fs_write", path="slides.md", scope="shared", content="---\nmarp: true\n---\n\n# Presentation\n\nThe first slide keeps a sourced 2026 claim.\n\n---\n\n# Outlook\n\nThe second slide names a 2027 watch item.\n"),
                tool("fs_write", path=NOTE, scope="shared", content="Separate confirmed findings from watch items."),
                {"action": "handoff", "path": NOTE, "to": "a001", "text": "Read the decision."},
            ]
        elif agent == "a001" and stage.startswith("Round 2 "):
            if step == 0:
                actions = [tool("fs_read", path=NOTE), tool("fs_read", path=NOTE, scope="shared")]
            elif step == 1:
                assert len(refs) == 2
                actions = [tool("memory_write", key="decision:scope", value="Keep separate sections.", uses=[*refs, "made-up"])]
            elif step == 2:
                actions = [tool("memory_read", key="decision:scope")]
            elif step == 3:
                assert len(refs) == 1
                actions = [tool("fs_write", path="notes/applied.md", scope="private", content="Confirmed | Watch items", uses=refs)]
        elif agent == "a000" and stage.startswith("Blog round 1 ") and step == 0:
            actions = [tool("fs_write", path="blog.md", scope="private", content=BLOG), tool("publish", path="blog.md")]
        return CompletionResult(
            text=SECRET + "\n" + json.dumps({"reasoning": SECRET, "actions": actions}),
            provider="openai", model=model or "fixture", input_tokens=25, output_tokens=25, latency_ms=1,
        )


@pytest.mark.asyncio
async def test_published_blog_and_read_use_chains_survive_replay(tmp_path):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = FixtureProvider()
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config({
        "experiment": "capstone_roundup", "provider": "openai", "rounds": 2,
        "mentor_enabled": False, "purpose": "work",
    })
    run_id = "artifact-check"
    manager.store.create_run(RunRecord(id=run_id, status="running", config=config, created_at="t"))
    await manager.engine.run(run_id, config, should_stop=lambda: False)

    replay = manager.replay(run_id)
    view = replay["teamwork"]
    assert view["blog_produced"] and view["blog_markdown"] == BLOG
    assert view["trace_recap_path"] == "trace-recap.md"
    assert view["trace_recap_markdown"].startswith("# Generated trace recap")
    assert manager.replay(run_id, view="summary")["teamwork"]["blog_provenance"] == view["blog_provenance"]

    traces = [entry["payload"] for entry in replay["trace"] if entry["kind"] == "tool_call"]
    by_id = {row["action_id"]: row for row in traces}
    handoff = next(entry["payload"] for entry in replay["trace"] if entry["kind"] == "handoff")
    private_read = next(row for row in traces if row["tool"] == "fs_read" and row["scope"] == "private")
    shared_read = next(row for row in traces if row["tool"] == "fs_read" and row["scope"] == "shared")
    assert handoff["from_agent"] == "a000"
    assert handoff["to_agent"] == private_read["agent_id"] == shared_read["agent_id"] == "a001"
    assert handoff["recipient_write_id"] == private_read["result"]["write_id"]
    assert handoff["handoff_id"] == private_read["result"]["handoff_id"]
    assert handoff["source_write_id"] == shared_read["result"]["write_id"]
    assert any(msg["id"] == handoff["message_id"] for msg in replay["messages"])

    journal_write = next(row for row in traces if row["tool"] == "memory_write")
    journal_read = next(row for row in traces if row["tool"] == "memory_read")
    applied = next(row for row in traces if row["args"].get("path") == "notes/applied.md")
    assert set(journal_write["uses"]) == {private_read["action_id"], shared_read["action_id"]}
    assert journal_read["result"]["memory_refs"] == [journal_write["action_id"]]
    assert applied["uses"] == [journal_read["action_id"]]
    events = replay["events"]
    assert any(
        row["kind"] == "action" and row["payload"]["action_id"] == handoff["handoff_id"] and row["payload"]["ok"]
        for row in events
    )
    for action in (journal_write, applied):
        prompt = next(row["payload"] for row in events if row["kind"] == "prompt" and row["payload"]["turn_id"] == action["turn_id"])
        assert set(action["uses"]) <= set(prompt["input_refs"])
        assert all(ref in prompt["messages"][-1]["content"] for ref in action["uses"])
        assert any(row["kind"] == "reply" and row["payload"]["turn_id"] == action["turn_id"] for row in events)

    source = view["blog_provenance"]
    assert source["source_action_id"] != source["action_id"]
    assert by_id[source["action_id"]]["result"]["wrote"]["source_write_id"] == source["source_write_id"]
    assert source["sha256"] == sha256(BLOG.encode()).hexdigest()
    replies = [row["payload"] for row in replay["events"] if row["kind"] == "reply"]
    assert replies
    assert all(SECRET not in row["text"] for row in replies)
    assert any(SECRET in row.get("provider_text", "") for row in replies)
    assert not any(entry["kind"] == "reasoning" for entry in replay["trace"])

    # A filesystem mutation or a ledger-only write cannot impersonate the producing action.
    workspace = manager.workspace_root / run_id / "shared"
    (workspace / "blog.md").write_text("Replaced after the run.", encoding="utf-8")
    flat = manager.replay(run_id, view="summary")["teamwork"]
    assert flat["blog_status"] == "agent_authored" and flat["blog_produced"]
    assert flat["blog_markdown"] == BLOG
    current = flat["current"]
    assert current["blog_status"] == "unverified" and not current["blog_produced"]
    assert current["blog_markdown"] is None and current["trace_recap_markdown"]


def test_missing_and_historical_observer_blog_are_not_credited(tmp_path):
    space = SwarmSpace(tmp_path, ["a000"])
    fields = blog_artifacts(space, ("blog.md",), [])
    assert fields["blog_status"] == "missing" and not fields["blog_produced"]
    (space.shared.root / "blog.md").write_text("Historical generated recap.", encoding="utf-8")
    space.shared.ledger_path.write_text('{"path":"blog.md","agent_id":"trace","round":4}\n', encoding="utf-8")
    fields = blog_artifacts(space, ("blog.md",), [])
    assert fields["blog_status"] == "missing" and not fields["blog_produced"]
    assert fields["trace_recap_path"] == "blog.md"
    assert fields["trace_recap_markdown"] == "Historical generated recap."
    space.shared.write("blog.md", "Unattributed draft.", agent_id="a000", round_index=5)
    space.shared.write("trace-recap.md", "Agent, not the observer.", agent_id="a000", round_index=5)
    fields = blog_artifacts(space, ("blog.md",), [])
    assert fields["blog_status"] == "unverified" and not fields["blog_produced"]
    assert fields["trace_recap_markdown"] is None
