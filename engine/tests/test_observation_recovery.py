"""Compare observations across a durable pause. No generated model replies."""
import asyncio
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.discovery import Discovery
from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    ActionCall, AdmittedReply, ContextSnapshot, Contribution, TurnCursor, TurnPersistence,
    TurnPorts, TurnProfile, TurnRequest,
)
from swarm_lab.harness.effects import effect_rows, record_action_effect
from swarm_lab.harness.kit import default_kit
from swarm_lab.harness.mcp_tools import bind_read_only_tool
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage, CompletionResult


class PowerLoss(Exception):
    pass


def pending(actor, *tools):
    """Start at a host dispatch boundary, without inventing model output."""
    turn = f"1.{actor}.1"
    calls = tuple(ActionCall(dict(action="tool", tool=name, args=args), turn, f"{turn}.{i}",
                             "anthropic", [], 0, 0, 0)
                  for i, (name, args) in enumerate(tools, 1))
    return TurnCursor(step=1, calls=calls, next_action=0, receipts=(), accepted=(), prior_heard={},
                      initial_tool_result=None, feedback=(), missing_reads=(), prior_missing=(),
                      talk_follow_up=False, work_used=0)


def profile():
    return TurnProfile(lambda data: [ChatMessage(role="user", content=data.last_tool_result or "Review")],
                       review_context=True)


async def empty():
    return ContextSnapshot([], "")


async def observe(*_):
    pass


async def unexpected(_):
    pytest.fail("Unexpected interaction")


@pytest.mark.parametrize("scope,changed", [("shared", True), ("shared", False), ("private", True)])
@pytest.mark.parametrize("reopen", [False, True])
async def test_receipt_feedback_and_citation_follow_the_correct_workspace(tmp_path, scope, changed, reopen):
    root = tmp_path / "work"
    space = SwarmSpace(root, ["reader", "peer"])
    path = "stock.csv"
    space.write_shared("peer", path, "shared-before", round_index=1)
    space.agent("reader").write(path, "private-before", agent_id="reader", round_index=1)
    cursor = pending("reader", ("fs_read", {"path": path, "scope": scope}), ("fs_list", {"scope": "private"}))
    turn = TurnRequest("reader", 1, "Check stock", 300, profile())
    seen, invoked, snapshots, prompts = [], [], [], []

    async def stop(call):
        seen.append(call.messages[-1].content)
        return None

    async def context():
        return ContextSnapshot([], "", contribution=Contribution("order", "fs_read", "Check stock",
                                                                  recall_measurements=True))

    async def execute(call):
        invoked.append(call.action_id)
        return await agent.run_tool(round_index=1, tool=call.action["tool"], args=call.action["args"], live_search=False)

    async def event(kind, data):
        if kind == "prompt":
            prompts.append(data)

    def save(value):
        if value.next_action == 1:
            if changed:
                space.write_shared("peer", path, "shared-after", round_index=2)
            if reopen:
                snapshots.append(value.model_dump_json())
                raise PowerLoss

    while True:
        agent = AgentHarness("reader", space)
        try:
            result = await agent.run_turn(turn, TurnPorts(context, agent.memory_port(list, round_index=1), stop,
                execute, unexpected, event, lambda: None, TurnPersistence(save, lambda: None, cursor)))
            break
        except PowerLoss:
            space = SwarmSpace(root, ["reader", "peer"], initialize=False)
            cursor = TurnCursor.model_validate_json(snapshots[0])
        finally:
            agent.close()
    assert invoked == ["1.reader.1.1", "1.reader.1.2"] and len(seen) == 1
    assert result.receipts[0].outcome["result"]["content"] == scope + "-before"
    stale = scope == "shared" and changed
    assert (scope + "-before" in seen[0]) == (not stale)
    assert ("1.reader.1.1" in prompts[0]["input_refs"]) == (not stale)
    assert prompts[0]["context"]["stale_results_suppressed"] == int(stale)
    assert "shared-after" not in seen[0]  # Only an explicit read can expose the new contents.


@pytest.mark.parametrize("replayable", [False, True])
async def test_mcp_timeout_invalidates_cursor_and_preserves_unknown_receipt(tmp_path, replayable):
    attempts, observed = [], []

    class SilentTransport:
        async def call_tool(self, name, arguments):
            attempts.append((name, arguments))
            await asyncio.Event().wait()

    kit = default_kit()
    spec = bind_read_only_tool(SilentTransport(), server="catalog", tool="lookup", description="Read stock", timeout=.01)
    kit.register(spec)
    args = {"sku": "Q17"}
    cursor = pending("reader", (spec.name, args), (spec.name, dict(args)), ("fs_list", {"scope": "private"}))
    agent = AgentHarness("reader", SwarmSpace(tmp_path / "work", ["reader"]), kit=kit,
                         permissions=frozenset({spec.name, "fs_list"}))
    path = tmp_path / "run.sqlite"
    with closing(ActivationStore(path)) as queue, closing(RunStore(tmp_path / "audit.sqlite")) as store:
        queue.enroll("session", {"reader": {}})
        claim, = queue.claim_ready("session", limit=1, lease_seconds=60)
        def save(value):
            assert queue.seal_active_turn(claim, "reply", lambda: {"cursor": value.model_dump(mode="json")})
        save(cursor)
        trace = TraceLog(store, "session")

        async def execute(call):
            if call.action["tool"] != spec.name:
                assert queue.active_checkpoint("session", "reply") is None
            return await record_action_effect(
                trace, agent_id="reader", round_index=1, phase="main", operation=call.action["tool"],
                effect=kit.get(call.action["tool"]).effect, resource=None, link=call.trace_link(),
                invoke=lambda: agent.run_tool(round_index=1, tool=call.action["tool"],
                                              args=call.action["args"], live_search=False))

        async def stop(call):
            observed.append(call.messages[-1].content)
            return None

        try:
            result = await agent.run_turn(TurnRequest("reader", 1, "Check stock", 300, profile()),
                TurnPorts(empty, agent.memory_port(list, round_index=1), stop, execute, unexpected, observe,
                          lambda: None, TurnPersistence(save, lambda: queue.invalidate_active_turn(claim, "reply"), cursor),
                          replay_before_projection=lambda call: replayable and call.action["tool"] == spec.name))
        finally:
            agent.close()
        assert queue.active_checkpoint("session", "reply") is None
        rows = effect_rows(store.list_traces("session"))
        assert [(r["operation"], r["state"]) for r in reversed(rows)] == [(spec.name, "unknown"), ("fs_list", "returned")]
        assert attempts == [("lookup", args)]
        assert result.receipts[1].outcome["error_code"] == "unresolved_effect"
        assert result.receipts[2].outcome["ok"]
        assert "unresolved_effect" in observed[0]
    with closing(ActivationStore(path)) as reopened:
        assert reopened.active_checkpoint("session", "reply") is None


@pytest.mark.skipif(not os.getenv("SWARM_CHANGED_DB"), reason="Original Sonnet field trial required")
@pytest.mark.parametrize("change_after", [4, 5])
async def test_archived_strategy_change_matches_after_restart(tmp_path, change_after):
    """Only the timing of the real teammate revision and the restart are controlled."""
    path = Path(os.environ["SWARM_CHANGED_DB"]).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        (run, config), = db.execute("SELECT id,config_json FROM runs")
        assert json.loads(config)["experiment"] == "dispatch_search"
        def events(table, kind):
            return [json.loads(raw) for raw, in db.execute(
                f"SELECT payload_json FROM {table} WHERE run_id=? AND kind=? ORDER BY seq", (run, kind))]
        replies = {r["turn_id"]: r for r in events("events", "reply")}
        attempts = {r["attempt_id"]: r for r in events("traces", "model_attempt") if r["state"] == "settled"}
        expected = {r["action_id"]: r for r in events("traces", "tool_call")
                    if r.get("turn_id") in {f"2.a000.{n}" for n in range(1, 7)}}
    before, after = [expected[f"2.a000.{step}.2"]["result"] for step in (4, 6)]
    assert before["path"] == after["path"] and before["write_id"] != after["write_id"]
    assert all(sha256(r["content"].encode()).hexdigest() == r["sha256"] for r in (before, after))

    async def trial(root, restart):
        space = SwarmSpace(root, ["a000", "a002"])
        kit = default_kit()
        for spec in Discovery().extra_tools():
            kit.register(spec)
        for row in [expected["2.a000.2.2"]["result"], before]:
            space.write_shared(row["author"], row["path"], row["content"], round_index=1)
        request = TurnRequest("a000", 2, "Compare strategies", 1600, profile())
        calls, invoked, prompts = [], [], []
        cut = f"2.a000.{change_after}"
        checkpoint = root / "turn.sqlite"
        queue = ActivationStore(checkpoint)
        queue.enroll("study", {"a000": {}})
        claim, = queue.claim_ready("study", limit=1, lease_seconds=60)

        async def complete(call):
            if call.turn_id == "2.a000.7":
                return None
            row = replies[call.turn_id]
            assert row["provider"] == "anthropic" and not row["provider_text_truncated"]
            usage = attempts[row["attempt_id"]]
            assert usage["turn_id"] == call.turn_id
            calls.append(call.turn_id)
            return AdmittedReply(CompletionResult(
                text=row["provider_text"], model=row["model"], provider=row["provider"],
                input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
                latency_ms=row["latency_ms"], finish_reason=row.get("finish_reason")),
                row["attempt_id"], row["cost_usd"])

        async def execute(call):
            row = expected[call.action_id]
            invoked.append(call.action_id)
            assert row["tool"] == call.action["tool"] and row["args"] == call.action["args"]
            out = await agent.run_tool(round_index=2, tool=row["tool"], args=row["args"], live_search=False)
            assert out["ok"]
            if row["tool"] == "fs_read":
                assert out["result"]["sha256"] == row["result"]["sha256"]
            else:
                assert out["result"] == row["result"]
            return out

        def save(value):
            assert queue.seal_active_turn(claim, "turn", lambda: {"cursor": value.model_dump(mode="json")})
            if value.calls[0].turn_id == cut and value.next_action == len(value.calls):
                space.write_shared(after["author"], after["path"], after["content"], round_index=2)
                if restart:
                    raise PowerLoss

        async def event(kind, data):
            if kind == "prompt":
                prompts.append(data)

        restored = None
        try:
            while True:
                agent = AgentHarness("a000", space, kit=kit, permissions=frozenset({"fs_read", "audit_strategy"}))
                try:
                    result = await agent.run_turn(request, TurnPorts(
                        empty, agent.memory_port(list, round_index=2), complete, execute, unexpected, event,
                        lambda: None, TurnPersistence(save, lambda: queue.invalidate_active_turn(claim, "turn"), restored)))
                    break
                except PowerLoss:
                    assert restored is None
                    queue.close()
                    queue = ActivationStore(checkpoint)
                    restored = TurnCursor.model_validate(queue.active_checkpoint("study", "turn")["cursor"])
                    queue.requeue_active_turn("study", "turn")
                    claim, = queue.claim_ready("study", limit=1, lease_seconds=60)
                    space = SwarmSpace(root, ["a000", "a002"], initialize=False)
                finally:
                    agent.close()
        finally:
            queue.close()
        assert bool(restored) == restart and result.status == "denied"
        assert calls == [f"2.a000.{n}" for n in range(1, 7)] and invoked == list(expected)
        assert len(prompts) == 7
        old = before["read_ref"]
        if change_after == 5:
            assert old in prompts[4]["input_refs"]
        for prompt in prompts[change_after:]:
            text = prompt["messages"][-1]["content"]
            assert old not in text and before["sha256"] not in text and old not in prompt["input_refs"]
        assert after["read_ref"] in prompts[-1]["input_refs"]
        assert after["sha256"] in prompts[-1]["messages"][-1]["content"]
        # File identities are unique to each run. Compare all remaining prompt bytes.
        normalized = json.dumps(prompts, sort_keys=True)
        for receipt in result.receipts:
            if receipt.call.action["tool"] == "fs_read":
                read = receipt.outcome["result"]
                normalized = normalized.replace(read["write_id"], read["sha256"][:32])
        return normalized

    assert await trial(tmp_path / "control", False) == await trial(tmp_path / "resume", True)
