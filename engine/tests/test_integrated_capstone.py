"""No-network capstone fixture for the integrated trace, provenance, and budget."""

import json
import re

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.capstone.references import EDITION, REFERENCES
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.analysis import local_analysis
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
        actions = [tool("fs_write", path="blog.md", scope="private", content=BLOG), tool("publish", path="blog.md")]
    return json.dumps({"actions": actions})


def _talk(messages):
    if re.search(r"You are (a\d+)", messages[0].content) is None:
        return "The draft is missing."
    return json.dumps({"actions": [{"action": "say", "text": "Still talking."}]})


async def _run(tmp_path, policy, *, provider_type=_Strict, **overrides):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = provider_type(policy)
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
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
async def test_submission_feedback_follows_current_shared_draft(tmp_path, scheduling):
    prompts = []
    steps = iter([
        tool("fs_write", scope="private", path="deck.md", content=SLIDES),
        tool("fs_write", scope="shared", path="slides.md", content="An unfinished draft."),
        tool("publish", path="deck.md"),
        {"action": "pass"},
    ])

    def policy(messages):
        prompt = messages[-1].content
        if "You are a000" in messages[0].content and prompt.startswith("Round 1 "):
            prompts.append(prompt)
            return json.dumps({"actions": [next(steps, {"action": "pass"})]})
        return json.dumps({"actions": [{"action": "pass"}]})

    manager, _, status, _ = await _run(
        tmp_path, policy, scheduling=scheduling, concurrency=1, mentor_enabled=False,
    )
    assert status == "completed"
    assert all("Missing from shared context: slides.md" in prompt for prompt in prompts[:2])
    assert "This is your last assigned main turn." in prompts[0]
    assert "Shared deliverable: slides.md needs changes." in prompts[2]
    assert "not normal Marp markdown" in prompts[2]
    assert "Shared deliverable: deck.md passes the submission check." in prompts[3]
    assert "Missing from shared context:" not in prompts[3]
    archived = manager.store.get_teamwork("integrated")
    replayed = manager.replay("integrated", view="dashboard")["teamwork"]
    assert archived["deliverable"] == replayed["deliverable"]
    assert replayed["deliverable"]["state"] == "present"
    assert replayed["deliverable"]["path"] == "deck.md"
    manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
async def test_pinned_source_read_checks_the_selected_deck_version(tmp_path, scheduling):
    first, late = (next(row for row in REFERENCES if row.id == key) for key in ("coordination", "audit"))
    scope = "private" if scheduling == "independent" else "shared"
    draft = tool("fs_write", scope=scope, path="slides.md", content=(
        SLIDES + f"\n[Coordination study]({first.url})\n[Audit]({late.url})\n"
    ))
    steps = [
        [tool("source_reference")],
        [tool("source_reference", id=first.id)],
        [draft, tool("publish", path="slides.md")] if scope == "private" else [draft],
        [tool("source_reference", id=late.id)],
    ]

    def policy(messages):
        prompt = messages[-1].content
        actions = [{"action": "pass"}]
        if "You are a000" in messages[0].content and prompt.startswith("Round 1 ") and steps:
            assert "Tool source_reference:" in messages[0].content
            if steps[0][0].get("args", {}).get("id") == first.id:
                assert EDITION in prompt
                assert '"coordination":' in prompt
                assert '"read_ref":' not in prompt
            actions = steps.pop(0)
            if actions[0]["tool"] == "fs_write":
                assert first.url in prompt
                ref = re.search(r'"read_ref": "([^"]+)"', prompt)[1]
                actions[0]["uses"] = [ref, "fabricated"]
        return json.dumps({"actions": actions})

    manager, _, status, _ = await _run(
        tmp_path, policy, scheduling=scheduling, mentor_enabled=False, blog_rounds=1,
    )
    assert status == "completed" and not steps
    replay = manager.replay("integrated")
    refs = [
        row["payload"] for row in replay["trace"]
        if row["kind"] == "tool_call" and row["payload"].get("tool") == "source_reference"
    ]
    assert len(refs) == 3
    assert "read_ref" not in refs[0]["result"]
    assert refs[1]["result"]["read_ref"] == refs[1]["action_id"]
    assert refs[2]["result"]["reference"]["id"] == late.id
    write = next(
        row["payload"] for row in replay["trace"]
        if row["kind"] == "file_write" and row["payload"].get("path") == "slides.md"
        and row["payload"].get("scope") == scope
    )
    assert write["uses"] == [refs[1]["action_id"]]
    view = replay["teamwork"]
    check = next(row for row in view["artifact_checks"] if row["label"] == "Pinned source links")
    assert check["met"] and check["detail"].startswith("1 of 2")
    assert "cited 1" in check["detail"]
    assert manager.replay("integrated", view="summary")["teamwork"]["current"]["artifact_checks"] == view["artifact_checks"]
    analysis = local_analysis(manager.store, manager.store.get_run("integrated"))
    pinned = next(fact for fact in analysis.evidence if fact.label == "Pinned sources")
    assert pinned.counts == {"index returned": 1, "reference returned": 2}

    shared = manager.workspace_root / "integrated" / "shared"
    (shared / "slides.md").write_text(SLIDES + f"\n[Coordination study]({first.url})\n", encoding="utf-8")
    changed = manager.replay("integrated", view="summary")["teamwork"]
    assert changed["identity_changed"]
    assert check in changed["artifact_checks"]
    current = next(row for row in changed["current"]["artifact_checks"] if row["label"] == check["label"])
    assert current["met"] is False


@pytest.mark.asyncio
async def test_integrated_positive_and_negative_capstone(tmp_path):
    manager, provider, status, config = await _run(tmp_path / "positive", _positive)
    record = manager.store.get_run("integrated")
    assert record is not None
    assert config.budget_tokens == 2_000_000
    assert record.budget is not None
    assert record.budget.strict_tokens is True
    assert record.budget.budget_tokens == 2_000_000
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


class _LargerMentorBound(_Strict):
    def strict_bound(self, model, max_tokens):
        bound = super().strict_bound(model, max_tokens)
        return 2_400 if bound is not None and max_tokens > 1024 else bound


@pytest.mark.asyncio
@pytest.mark.parametrize("admitted", [True, False])
async def test_empty_or_unadmitted_mentor_never_fabricates_live_critique(tmp_path, admitted):
    seen = set()

    def policy(messages):
        if messages[0].content.startswith("You are a mentor"):
            assert admitted, "mentor was dispatched despite a denied reservation"
            return " \n"
        key = (messages[0].content, messages[-1].content.splitlines()[0])
        if key in seen:
            return '{"action":"pass"}'
        seen.add(key)
        return _positive(messages)

    manager, _, status, _ = await _run(
        tmp_path, policy, provider_type=_LargerMentorBound, blog_rounds=1,
        concurrency=1, budget_tokens=400_000 if admitted else 2_620,
    )
    replay = manager.replay("integrated")
    assert status == ("completed" if admitted else "budget_exhausted")
    assert replay["teamwork"]["deck_produced"]
    assert replay["teamwork"]["mentor_rounds"] == []
    assert not any(row["kind"] == "mentor_critique" for row in replay["events"] + replay["trace"])
    assert not any(row["kind"] == "round_started" and row["payload"].get("phase") == "mentor_revision"
                   for row in replay["events"])
    skip = next(row["payload"] for row in replay["events"] if row["kind"] == "downstream_skipped")
    assert skip["reason"] == ("mentor_empty_reply" if admitted else "mentor_not_admitted")
    assert skip["turn_id"] == "mentor.1"
    assert skip["tokens"] == (28 if admitted else 0)
    assert any(row["kind"] == "downstream_skipped" and row["payload"] == skip for row in replay["trace"])
    attempts = [row["payload"] for row in replay["trace"]
                if row["kind"] == "model_attempt" and row["payload"]["turn_id"] == "mentor.1"]
    assert [a["state"] for a in attempts] == (["dispatch", "settled"] if admitted else ["denied"])
    assert skip["attempt_id"] == (attempts[-1]["attempt_id"] if admitted else None)
