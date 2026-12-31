"""Host mechanics at a provider boundary. These tests make no model calls."""
from dataclasses import replace
import json

import pytest

from swarm_lab.harness.activations import Activation, BoardMessage, TurnCommit
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    AdmittedReply, ContextSnapshot, MemoryPort, TurnCursor, TurnPersistence, TurnPorts,
    TurnProfile, TurnRequest, run_turn,
)
from swarm_lab.harness.durable_turn import run_durable_turn
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage, CompletionResult


def build(inputs):
    return [ChatMessage(role="user", content="\n".join([*inputs.heard, inputs.last_tool_result or ""]))]


def request(**options):
    return TurnRequest("archivist", 1, "Check the collection", 512, TurnProfile(build, **options))


def ports(actions, seen, invoked):
    batches = iter(actions)

    async def complete(call):
        seen.append(call.messages[-1].content)
        return AdmittedReply(CompletionResult(
            text=json.dumps({"actions": next(batches)}), model="fixture", provider="mock",
            input_tokens=70, output_tokens=30, latency_ms=0,
        ), call.turn_id, 0)

    async def tool(call):
        invoked.append(call.action_id)
        return {"ok": True, "tried": call.action}

    async def context():
        return ContextSnapshot([], "")

    async def observe(*_):
        pass

    return TurnPorts(context, MemoryPort(list, lambda: None, lambda _: None, lambda _: None),
                     complete, tool, None, observe, lambda: None)


class Pause(Exception):
    pass


def pause_at(saved, index):
    def save(cursor):
        if cursor.next_action == index:
            saved.append(TurnCursor.model_validate_json(cursor.model_dump_json()))
            raise Pause
    return TurnPersistence(save, lambda: None)


WRITE = dict(action="tool", tool="fs_write", args=dict(scope="shared", path="exhibit", content="draft"))
READ = dict(action="tool", tool="fs_list", args=dict(scope="shared"))
PASS = dict(action="pass")


@pytest.mark.parametrize("restore", [False, True])
async def test_read_only_turn_blocks_dispatch_even_with_persistent_write_grant(tmp_path, restore):
    agent = AgentHarness("archivist", SwarmSpace(tmp_path, ["archivist"]),
                         permissions=frozenset({"fs_list", "fs_write"}))
    seen, invoked, saved = [], [], []
    host = ports([[WRITE, READ], [PASS]], seen, invoked)
    try:
        if restore:
            with pytest.raises(Pause):
                await agent.run_turn(request(), replace(host, persistence=pause_at(saved, 0)))
            host = replace(host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0]))
        result = await agent.run_turn(request(available_tools=frozenset({"fs_list"})), host)
        assert invoked == ["1.archivist.1.2"]
        assert result.receipts[0].outcome["error_code"] == "turn_restriction"
        assert "turn_restriction" in seen[-1]
    finally:
        agent.close()


@pytest.mark.parametrize("index", [0, 1])
async def test_recovery_finishes_admitted_batch_without_resetting_token_pacing(index):
    saved, seen, invoked = [], [], []
    host = ports([[READ, READ], [PASS]], seen, invoked)
    turn = request(token_allowance=150)
    with pytest.raises(Pause):
        await run_turn(turn, replace(host, persistence=pause_at(saved, index)))
    result = await run_turn(turn, replace(host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0])))
    assert invoked == ["1.archivist.1.1", "1.archivist.1.2"]
    assert result.status == "paced" and len(seen) == 1


async def test_resume_after_assignment_complete_skips_remaining_actions():
    saved, invoked = [], []
    host = ports([[READ, WRITE], [PASS]], [], invoked)

    async def final(call):
        return {**await host.tool(call), "assignment_complete": True}

    with pytest.raises(Pause):
        await run_turn(request(), replace(host, tool=final, persistence=pause_at(saved, 1)))
    result = await run_turn(request(), replace(host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0])))
    assert invoked == ["1.archivist.1.1"] and result.status == "acted"


def activation(n):
    return Activation("study", "archivist", 1, 0, {}, tuple(
        BoardMessage(i, None, "collection", f"Opening update {i}") for i in range(1, n+1)), False)


async def test_claimed_mail_pages_oldest_first_and_survives_mid_turn_resume():
    saved, seen = [], []
    host = ports([[READ], [PASS]], seen, [])
    def decide(result):
        return TurnCommit({}, result.status, consumed_through=result.presented_mail[-1])
    with pytest.raises(Pause):
        await run_durable_turn(activation(9), request(), replace(host, persistence=pause_at(saved, 1)),
                               peers=(), decide=decide)
    assert "Opening update 1" in seen[0] and "Opening update 9" not in seen[0]
    commit = await run_durable_turn(activation(9), request(), replace(
        host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0])), peers=(), decide=decide)
    assert "Opening update 9" in seen[1] and "Opening update 1" not in seen[1]
    assert commit.consumed_through == 9


@pytest.mark.parametrize("mode", ["clipped", "denied", "unseen_tail"])
async def test_cannot_acknowledge_unseen_mail(mode):
    host = ports([[PASS]], [], [])
    turn = request()
    if mode == "clipped":
        turn = replace(turn, profile=TurnProfile(lambda _: [ChatMessage(role="user", content="[ref:mail:1]")]))
    if mode == "denied":
        async def denied(_):
            return None
        host = replace(host, complete=denied)
    n = 9 if mode == "unseen_tail" else 1
    with pytest.raises(ValueError, match="presented"):
        await run_durable_turn(activation(n), turn, host, peers=(),
                               decide=lambda r: TurnCommit({}, r.status, consumed_through=n))


@pytest.mark.parametrize("earlier", [0, 1, 9])
async def test_oversize_mail_never_disappears_or_spends_a_model_call(earlier):
    from swarm_lab.harness.context import ContextPolicy
    seen = []
    message = BoardMessage(10, "peer", "collection", "z" * 300)
    turn = request(context_policy=ContextPolicy(message_chars=256))
    claim = activation(earlier)
    with pytest.raises(ValueError, match="message_chars"):
        await run_durable_turn(replace(claim, inbox=(*claim.inbox, message)), turn, ports([], seen, []),
                               peers=(), decide=lambda _: pytest.fail("Unexpected commit"))
    assert seen == []


async def test_restored_allowance_includes_invalid_replies_and_counts_each_batch_once():
    saved, seen, invoked = [], [], []
    host = ports([[dict(action="unsupported")], [READ, READ], [PASS]], seen, invoked)
    turn = request(token_allowance=275)
    with pytest.raises(Pause):
        await run_turn(turn, replace(host, persistence=pause_at(saved, 2)))
    assert saved[0].used_tokens == 200 and saved[0].measured_calls == 2
    result = await run_turn(turn, replace(host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0])))
    assert result.status == "paced" and len(seen) == 2


@pytest.mark.parametrize("index", [0, 1, 2])
async def test_reply_limit_preserves_admitted_actions_and_recovery(index):
    from swarm_lab.harness.context import ContextPolicy
    saved, seen, invoked = [], [], []
    host = ports([[READ, READ]], seen, invoked)
    turn = request(context_policy=ContextPolicy(calls_per_turn=1))
    with pytest.raises(Pause):
        await run_turn(turn, replace(host, persistence=pause_at(saved, index)))
    result = await run_turn(turn, replace(host, persistence=TurnPersistence(lambda _: None, lambda: None, saved[0])))
    assert invoked == ["1.archivist.1.1", "1.archivist.1.2"]
    assert result.status == "paced" and len(seen) == 1
    assert "including this one" in seen[0]


def test_nested_write_can_be_retried_as_one_action_without_repairing_bad_input():
    from swarm_lab.harness.agent_turn import parse_actions
    payload = {"action": "tool", "tool": "fs_write", "args": {
        "scope": "shared", "path": "route.json", "content": {"stops": ["north", "east"]}}}
    invalid = '{"actions":[' + json.dumps(payload) + '}, {"action":"pass"}]}'
    rejected = parse_actions(invalid)
    assert rejected["broken"] and rejected["actions"] == []
    assert "without the actions array" in rejected["error"]
    parsed = parse_actions(json.dumps(payload))
    assert len(parsed["actions"]) == 1
    assert json.loads(parsed["actions"][0]["args"]["content"]) == payload["args"]["content"]
