"""The production turn works without a swarm, database, or model service."""

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from swarm_lab.harness.agent_turn import (
    MAX_INVALID_REPLIES,
    AdmittedReply,
    ContextSnapshot,
    MemoryPort,
    TurnPorts,
    TurnProfile,
    TurnRequest,
    PROVIDER_TEXT_CHARS,
    bounded_provider_text,
    parse_actions,
    run_turn,
)
from swarm_lab.harness.context import PROMPT_CHARS
from swarm_lab.schemas import ChatMessage, CompletionResult


def test_standalone_import_does_not_load_swarm_storage_or_provider_adapters():
    subprocess.run(
        [sys.executable, "-c", """
import sys
from swarm_lab.harness.agent_turn import run_turn

unneeded = {
    'sqlite3', 'swarm_lab.harness.workspace', 'swarm_lab.harness.teamwork',
    'swarm_lab.harness.store', 'swarm_lab.providers.registry',
    'swarm_lab.providers.openai_provider', 'swarm_lab.providers.luna_responses',
    'swarm_lab.harness.policy',
}
assert not unneeded.intersection(sys.modules)

from swarm_lab.harness import RunManager
from swarm_lab.harness.manager import RunManager as DirectManager
assert RunManager is DirectManager
"""],
        cwd=Path(__file__).resolve().parents[1], check=True,
    )


def answer(text, *, attempt_id="fixture", finish_reason=None, tokens=(7, 3), cost=0.25):
    return AdmittedReply(
        CompletionResult(
            text=text, provider="mock", model="recorded", input_tokens=tokens[0],
            output_tokens=tokens[1], latency_ms=3, finish_reason=finish_reason,
        ),
        attempt_id,
        cost,
    )


class SoloHost:
    """Private files and memory only; unexpected team interactions fail the test."""

    def __init__(self, path):
        self.root = path
        self.notes = ["keep delta private"]
        self.last = None
        self.events = []

    async def context(self):
        names = ", ".join(sorted(file.name for file in self.root.iterdir()))
        return ContextSnapshot([], f"Private inputs: {names}")

    def spool(self, text):
        (self.root / "overflow.txt").write_text(text)
        return "memory/overflow.txt"

    async def tool(self, call):
        action = call.action
        args = action["args"]
        if action["tool"] == "fs_read":
            result = {"content": (self.root / args["path"]).read_text(), "read_ref": call.action_id}
        elif action["tool"] == "fs_write":
            (self.root / args["path"]).write_text(args["content"])
            result = {"bytes": len(args["content"])}
        else:
            pytest.fail(f"unexpected tool: {action}")
        return {"tried": action, "ok": True, "result": result}

    async def interact(self, call):
        pytest.fail(f"unexpected interaction from standalone agent: {call.action}")

    async def observe(self, kind, payload):
        self.events.append((kind, payload))

    def ports(self, complete):
        return TurnPorts(
            context=self.context, complete=complete, tool=self.tool, interact=self.interact,
            observe=self.observe, stop=lambda: None,
            memory=MemoryPort(lambda: self.notes, lambda: self.last, lambda text: setattr(self, "last", text), self.spool),
        )


def inventory_prompt(context):
    return [
        ChatMessage(role="system", content="Inventory auditor. Calculate the stock delta."),
        ChatMessage(
            role="user",
            content="\n".join([
                context.workspace_listing, "Working notes: " + "; ".join(context.memory_notes),
                context.supplement, context.last_tool_result or "",
            ]),
        ),
    ]


@pytest.mark.asyncio
async def test_standalone_inventory_profile_reads_feedback_and_writes_with_validated_version(tmp_path):
    (tmp_path / "inventory.txt").write_text("12 before, 9 after\n" + "detail " * 200)
    host = SoloHost(tmp_path)
    request = TurnRequest("auditor", 4, "write the inventory delta", 2048, TurnProfile(
        inventory_prompt, supplement="Negative deltas mean stock was removed.", supplement_source="inventory policy",
    ))

    async def complete(call):
        assert call.messages[0].content.startswith("Inventory auditor.")
        prompt = call.messages[-1].content
        assert "keep delta private" in prompt
        assert "Negative deltas" in prompt
        assert sum(len(message.content) for message in call.messages) <= PROMPT_CHARS
        assert call.max_tokens == 2048
        if call.turn_id.endswith(".1"):
            return answer(
                'Do not persist this prefix.\n{"thought":"discard this", "actions":[{"action":"tool",'
                '"tool":"fs_read","args":{"path":"inventory.txt"}}]}',
                attempt_id="read",
            )
        if call.turn_id.endswith(".2"):
            assert '"read_ref": "4.auditor.1.1"' in prompt
            assert "memory/overflow.txt" in prompt
            return answer(
                '{"action":"tool","tool":"fs_write","args":{"path":"delta.txt","content":"-3"},'
                '"uses":["not-shown","4.auditor.1.1"]}',
                attempt_id="write",
            )
        return answer("pass", attempt_id="pass")

    result = await run_turn(request, host.ports(complete))
    assert result.status == "acted"
    assert result.accepted_attempt_ids == ("read", "write", "pass")
    assert [r.call.action_id for r in result.receipts] == ["4.auditor.1.1", "4.auditor.2.1", "4.auditor.3.1"]
    assert result.receipts[1].call.uses == ["4.auditor.1.1"]
    assert (tmp_path / "delta.txt").read_text() == "-3"
    assert "detail " * 200 in (tmp_path / "overflow.txt").read_text()
    replies = [payload for kind, payload in host.events if kind == "reply"]
    assert all("discard this" not in payload["text"] for payload in replies)
    assert all("Do not persist this prefix" not in payload["text"] for payload in replies)
    assert "discard this" in replies[0]["provider_text"]
    assert "Do not persist this prefix" in replies[0]["provider_text"]
    assert all("not-shown" not in payload["text"] for payload in replies)
    assert result.receipts[1].call.uses == ["4.auditor.1.1"]
    assert [kind for kind, _ in host.events] == ["prompt", "reply", "action"] * 3


@pytest.mark.asyncio
async def test_fitted_prompt_controls_refs_and_length_recovery_preserves_attempt_attribution(tmp_path):
    host = SoloHost(tmp_path)
    host.last = '{"ok": true, "result": {"read_ref": "not-in-final-prompt"}}'
    seen = []

    async def context():
        return ContextSnapshot([], "", displayed_refs=("kept", "cut"))

    def profile(_context):
        return [
            ChatMessage(role="system", content="Look up the parcel."),
            ChatMessage(
                role="user",
                content="[ref:kept]\n" + "x" * PROMPT_CHARS + '\n[ref:cut]\n"read_ref": "not-in-final-prompt"',
            ),
        ]

    async def complete(call):
        seen.append(call)
        return answer(
            '{"action":"pass","uses":["cut","kept","not-in-final-prompt"]}',
            attempt_id="kept-pass",
        )

    result = await run_turn(
        TurnRequest("parcel", 8, "parcel lookup", 2048, TurnProfile(profile)),
        replace(host.ports(complete), context=context),
    )
    assert result.status == "pass"
    assert result.accepted_attempt_ids == ("kept-pass",)
    assert [call.kind for call in seen] == ["turn"]
    assert [call.max_tokens for call in seen] == [2048]
    assert seen[0].turn_id == "8.parcel.1"
    (_, prompt), (_, reply), (_, action) = host.events
    assert prompt["messages"] == [message.model_dump() for message in seen[0].messages]
    assert prompt["input_refs"] == ["kept"]
    assert "[ref:cut]" not in seen[0].messages[-1].content
    assert reply["attempt_id"] == "kept-pass"
    assert reply["text"] == json.dumps({"actions": [{"action": "pass", "uses": ["kept"]}]})
    assert action["uses"] == ["kept"]


@pytest.mark.asyncio
async def test_empty_truncated_reply_recovers_without_treating_blank_as_pass(tmp_path):
    host = SoloHost(tmp_path)
    seen = []

    async def complete(call):
        seen.append((call.kind, call.max_tokens, call.turn_id))
        if call.turn_id.endswith(".1"):
            return answer("", attempt_id="blank", finish_reason="length")
        return answer('{"action":"pass"}', attempt_id="recovery")

    result = await run_turn(
        TurnRequest("solo", 1, "work", 2048, TurnProfile(inventory_prompt)),
        host.ports(complete),
    )
    assert result.status == "pass"
    assert seen == [("turn", 2048, "1.solo.1"), ("turn", 2048, "1.solo.2")]
    assert result.accepted_attempt_ids == ("blank", "recovery")


@pytest.mark.asyncio
@pytest.mark.parametrize("stopped", [False, True])
async def test_denial_or_stop_runs_no_action(tmp_path, stopped):
    host = SoloHost(tmp_path)
    calls = []

    async def deny(call):
        calls.append(call)
        return None

    result = await run_turn(
        TurnRequest("solo", 1, "do nothing", 100, TurnProfile(inventory_prompt)),
        replace(host.ports(deny), stop=lambda: "stopped" if stopped else None),
    )
    assert result.status == ("stopped" if stopped else "denied")
    assert not result.receipts and not result.accepted_attempt_ids
    assert len(calls) == (0 if stopped else 1)
    assert [kind for kind, _ in host.events] == ([] if stopped else ["prompt"])


@pytest.mark.asyncio
async def test_invalid_action_is_private_feedback_and_can_recover(tmp_path):
    host = SoloHost(tmp_path)

    async def complete(call):
        if call.turn_id.endswith(".1"):
            return answer('private material\n{"action":"unsupported"}', attempt_id="bad")
        assert "The reply used an unsupported action." in call.messages[-1].content
        assert "Goal: work" in call.messages[-1].content
        assert "private material" not in call.messages[-1].content
        return answer("ok", attempt_id="ok")

    result = await run_turn(TurnRequest("solo", 1, "work", 100, TurnProfile(inventory_prompt)), host.ports(complete))
    assert result.status == "pass"
    assert result.accepted_attempt_ids == ("bad", "ok")
    assert host.last and "The reply used an unsupported action." in host.last
    rejected = next(payload for kind, payload in host.events if kind == "reply")
    assert rejected["provider_text"] == 'private material\n{"action":"unsupported"}'
    assert rejected["reason"] == "unsupported_action"
    assert rejected["error"] == "The reply used an unsupported action."
    assert [kind for kind, _ in host.events] == ["prompt", "reply", "prompt", "reply", "action"]


@pytest.mark.asyncio
async def test_repeated_invalid_replies_stop_after_the_invalid_reply_bound(tmp_path):
    host = SoloHost(tmp_path)
    calls = []
    provider_text = "not a usable action"
    assert parse_actions(provider_text)["broken"] is True

    async def complete(call):
        calls.append(call.turn_id)
        return answer(provider_text, attempt_id=f"invalid-{len(calls)}", finish_reason="stop", tokens=(921, 16))

    result = await run_turn(
        TurnRequest("solo", 1, "work", 16, TurnProfile(inventory_prompt)),
        host.ports(complete),
    )
    assert result.status == "failed"
    assert len(calls) == MAX_INVALID_REPLIES
    assert result.accepted_attempt_ids == tuple(f"invalid-{index}" for index in range(1, MAX_INVALID_REPLIES + 1))
    assert not result.receipts
    assert host.last and "The reply was not JSON actions or pass." in host.last
    replies = [payload for kind, payload in host.events if kind == "reply"]
    assert replies
    assert all(payload["text"] == '{"actions": []}' for payload in replies)
    assert all(payload["normalized"] is True and payload["parse"] == "invalid" for payload in replies)
    assert all(payload["provider_text"] == provider_text for payload in replies)
    assert all(payload["reason"] == "not_actions" for payload in replies)
    assert all(payload["error"] == "The reply was not JSON actions or pass." for payload in replies)
    assert all(payload["provider_text_empty"] is False for payload in replies)
    assert all(payload["finish_reason"] == "stop" for payload in replies)


def test_parser_reports_the_specific_rejection_reason() -> None:
    assert parse_actions('{"actions": []}')["reason"] == "empty_actions"
    assert parse_actions('{"action":"tool","tool":"fs_write"')["reason"] == "invalid_json"
    assert parse_actions("plain speech")["reason"] == "not_actions"
    assert parse_actions('{"action":"fly"}')["reason"] == "unsupported_action"


def test_bounded_provider_text_redacts_secrets_and_limits_length() -> None:
    text, truncated = bounded_provider_text("key sk-abcdefghijk and Bearer tok_secret")
    assert truncated is False
    assert "sk-abcdefghijk" not in text and "tok_secret" not in text
    assert "[redacted]" in text
    long = "x" * (PROVIDER_TEXT_CHARS + 25)
    clipped, clipped_flag = bounded_provider_text(long)
    assert clipped_flag is True
    assert clipped == "x" * PROVIDER_TEXT_CHARS


@pytest.mark.parametrize("kind,args", [
    ("say", {"text": "handoff is just a word", "to": "east"}),
    ("meet", {"with": ["north", "south"], "text": "観測完了"}),
    ("handoff", {"to": "west", "path": "observations.tsv", "text": "Notas"}),
    ("pass", {}),
])
def test_interactions_have_one_contract_for_all_envelopes(kind, args):
    direct = {"action": kind, **args}
    for item in [direct, {"action": kind, "args": args}, {"action": "tool", "tool": kind, "args": args}]:
        assert parse_actions(json.dumps(item))["actions"] == [direct]


@pytest.mark.parametrize("item", [
    {"action": "meet", "to": "east", "text": "private"},
    {"action": "meet", "args": {"attendees": []}},
    {"action": "meet", "with": ["a"], "args": {"attendees": ["b"]}},
    {"action": "tool", "tool": "handoff", "to": "a", "args": {"to": "b"}},
    {"action": "handoff", "to": "a", "path": "public", "args": {"path": "secret"}},
    {"action": "say", "to": "a", "args": {"recipient": "b", "text": "private"}},
])
def test_invalid_audience_or_attachment_cancels_the_batch(item):
    result = parse_actions(json.dumps({"actions": [{"action": "pass"}, item]}))
    assert result["reason"] == "invalid_message" and not result["actions"]


async def test_same_text_to_two_recipients_is_two_deliveries(tmp_path):
    host = SoloHost(tmp_path)
    recipients = iter(["east", "west"])

    async def complete(call):
        target = next(recipients)
        return answer(json.dumps({"action": "say", "text": "観測完了", "to": target}), attempt_id=target)

    async def deliver(call):
        return {"ok": True, "tried": call.action, "delivered_to": [call.action["to"]]}

    request = TurnRequest("a", 1, "notify stations", 256, TurnProfile(inventory_prompt, talk_follow_up="Continue."))
    result = await run_turn(request, replace(host.ports(complete), interact=deliver))
    assert [r.outcome["delivered_to"] for r in result.receipts] == [["east"], ["west"]]


def test_pass_explanations_are_private_and_cannot_change_the_audience():
    for item in [{"action": "pass", "note": "private"},
                 {"action": "tool", "tool": "pass", "args": {"reason": "private"}}]:
        assert parse_actions(json.dumps(item))["actions"] == [{"action": "pass"}]
    assert parse_actions('{"action":"pass","to":"someone","text":"x"}')["broken"]


def test_catalog_and_isolation_agree_with_parser():
    from swarm_lab.harness.interactions import INTERACTIONS, interaction_guide
    from swarm_lab.harness.kit import ToolKit, ToolSpec
    for name in INTERACTIONS:
        assert f'"action":"{name}"' in interaction_guide(isolated=False)
        assert (f'"action":"{name}"' in interaction_guide(isolated=True)) == (name == "pass")
        with pytest.raises(ValueError, match="reserved"):
            ToolKit().register(ToolSpec(name, lambda **_: {}))


@pytest.mark.parametrize("guide,large,tool_size", [(False, False, 0), (True, True, 0), (True, False, 1001),
                                                  (False, False, 1001)])
async def test_context_pressure_distinguishes_budget_loss_from_appended_guidance(tmp_path, guide, large, tool_size):
    from swarm_lab.harness.context import ContextPolicy, prompt_chars
    host = SoloHost(tmp_path)
    host.last = "z" * tool_size
    def build(context):
        rows = inventory_prompt(context)
        if large:
            rows[-1].content += "x" * PROMPT_CHARS
        return rows
    request = TurnRequest("a", 1, "audit", 128, TurnProfile(
        build, final_writer="a", context_policy=ContextPolicy(runtime_guide=guide)))
    async def denied(call):
        assert prompt_chars(call.messages) <= PROMPT_CHARS
        return None
    await run_turn(request, host.ports(denied))
    event = next(data for kind, data in host.events if kind == "prompt")
    ctx = event["context"]
    assert ctx["prompt_clipped"] is large
    assert ctx["feedback_shortened"] is bool(tool_size)
    assert ctx["fitted_chars"] == prompt_chars(event["messages"])
    if not large:
        assert ctx["assembled_chars"] == ctx["fitted_chars"]
        assert "Final decision." in event["messages"][-1]["content"]
        assert ctx["pressure_shown"] is bool(tool_size and guide)


@pytest.mark.parametrize("payload, expected", [
    (r'{"actions":[{"action":"tool","args":{"x":"escaped \" [ { secret"}}}]}', "]"),
    (r'{"actions":[{"action":"say","text":"secret [}]"]}]}', "}"),
])
def test_wrong_delimiter_reports_current_container_without_repair(payload, expected):
    from swarm_lab.harness.agent_turn import parse_actions
    parsed = parse_actions(payload)
    assert parsed["reason"] == "invalid_json" and not parsed["actions"]
    assert f"open container closes with {expected}" in parsed["error"]
    assert "secret" not in parsed["error"]


def test_truncated_value_never_suggests_a_closing_delimiter():
    from swarm_lab.harness.agent_turn import parse_actions
    parsed = parse_actions('{"actions":[{"action":"say","text":"secret')
    assert parsed["reason"] == "invalid_json" and not parsed["actions"]
    assert "open container" not in parsed["error"] and "secret" not in parsed["error"]


@pytest.mark.parametrize("steps,review,guidance", [(1, False, True), (1, True, True), (1, False, False)])
async def test_initial_action_never_says_exploration_has_ended(tmp_path, steps, review, guidance):
    host = SoloHost(tmp_path)
    seen = []

    async def stop(call):
        seen.append(call.messages[-1].content)
        return None

    profile = TurnProfile(inventory_prompt, review_context=review, include_turn_guidance=guidance)
    await run_turn(TurnRequest("solo", 1, "estimate stock", 100, profile, max_work_steps=steps), host.ports(stop))
    prompt, = seen
    assert "Submit your work" not in prompt and "You have used 0" not in prompt
    assert ("Turn budget remaining" in prompt) == (guidance and not review)


def test_short_feedback_does_not_duplicate_error_or_claim_truncation():
    from swarm_lab.harness.context import bound_turn_results
    error = json.dumps({"ok": False, "error": "Try one shorter action."})
    result = json.dumps({"ok": True, "result": {"delta": 3}})
    assert bound_turn_results([error, result], durable="trace tool_call") == error + "\n" + result


def test_oversize_feedback_fits_even_with_an_oversize_error():
    from swarm_lab.harness.context import TOOL_RESULT_CHARS, bound_tool_result
    raw = json.dumps({"ok": False, "error": "Unavailable " + "x"*10000, "code": "missing"})
    shown = bound_tool_result(raw, durable="trace tool_call")
    assert len(shown) <= TOOL_RESULT_CHARS
    assert "Unavailable" in shown and "missing" in shown and "[truncated]" in shown and "trace tool_call" in shown


@pytest.mark.parametrize("suffix", ["}", " ]", "\n}]", '} {"action":"pass"}'])
def test_extra_closer_invalidates_the_whole_batch(suffix):
    from swarm_lab.harness.teamwork import parse_turn
    body = json.dumps({"action": "tool", "tool": "fs_write",
                       "args": {"path": "item.json", "content": {"item": "private"}}})
    for text in (body + suffix, '{"actions":[' + body + ']}' + suffix):
        result = parse_actions(text)
        assert not result["actions"] and result["reason"] == "invalid_json"
        assert "column" in result["error"] and "private" not in result["error"]
        assert not parse_turn(text)["actions"]


def test_quoted_braces_and_complete_arrays_are_not_extra_closers():
    item = {"action": "say", "text": "literal }] in a message"}
    for text in (json.dumps(item), json.dumps([item]), json.dumps({"actions": [item]})):
        assert parse_actions(text)["actions"] == [item]


@pytest.mark.parametrize("review,writer,enabled,send", [
    (False, "editor", True, False), (True, "editor", True, False), (True, None, True, False),
    (False, "editor", False, False), (True, "editor", True, True), (False, "editor", False, True),
])
async def test_evidence_survives_intervening_action_without_extending_grants(tmp_path, review, writer, enabled, send):
    from swarm_lab.harness.context import ContextPolicy

    host = SoloHost(tmp_path)
    policy = ContextPolicy(retain_results={"duration": "minutes"} if enabled else {})
    profile = TurnProfile(inventory_prompt, available_tools=frozenset({"duration", "directory"}),
                          context_policy=policy, review_context=review, final_writer=writer)
    request = TurnRequest("analyst", 1, "Check a transfer", 512, profile, max_work_steps=2 if writer else 3)
    executed = []

    async def tool(call):
        name = call.action["tool"]
        executed.append(name)
        result = {"minutes": 37, "read_ref": call.action_id} if name == "duration" else {"paths": []}
        return dict(tried=call.action, ok=True, result={"scope": "private", **result})

    async def complete(call):
        step = int(call.turn_id.split(".")[-1])
        prompt = call.messages[-1].content
        if step == 2:
            assert '"minutes": 37' in prompt and "Earlier private results" not in prompt
        if step == 3:
            assert ('"value":37' in prompt) == enabled
            assert ("No further research" in prompt or "No tools remain" in prompt) == bool(writer)
            if not writer:
                return answer("pass")
            if send:
                return answer(json.dumps({"action": "say", "to": writer, "text": "Check the transfer",
                                          "uses": ["1.analyst.1.1", "missing"]}))
        # An additional tool request in the communication slot must never execute.
        name = "directory" if step == 2 else "duration"
        return answer(json.dumps({"action": "tool", "tool": name, "args": {}}))

    async def interact(call):
        assert send and call.action["to"] == writer
        assert call.uses == (["1.analyst.1.1"] if enabled else [])
        return dict(ok=True, tried=call.action, delivered_to=[writer])

    result = await run_turn(request, replace(host.ports(complete), tool=tool, interact=interact))
    prompts = [p for kind, p in host.events if kind == "prompt"]
    assert len(prompts) == 3
    assert executed == ["duration", "directory"]
    last = prompts[-1]
    assert bool(last.get("delivery_only")) == bool(writer)
    assert ("1.analyst.1.1" in last["input_refs"]) == enabled
    assert bool(last.get("retained_results")) == enabled
    assert last["context"]["fitted_chars"] <= last["context"]["limit_chars"]
    if send:
        assert result.receipts[-1].outcome["delivered_to"] == [writer]
    elif writer:
        assert result.status == "step_limit"
