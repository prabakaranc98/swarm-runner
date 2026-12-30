"""One action-only agent turn, independent of swarm, transport and run storage."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from swarm_lab.harness.context import (
    LISTING_CHARS,
    TOOL_RESULT_CHARS,
    bound_heard,
    bound_text,
    bound_tool_result,
    bound_turn_results,
    fit_messages,
    latest_teammate_updates,
    summarize_memory,
)
from swarm_lab.schemas import ChatMessage, CompletionResult, ProviderName

CallKind = Literal["turn", "length_recovery"]
StopReason = Literal["stopped", "denied"]
TurnStatus = Literal["acted", "pass", "failed", "stopped", "denied", "step_limit", "yielded"]
EventKind = Literal["prompt", "reply", "action"]
MEMORY_TOOLS = frozenset({"memory_read", "memory_write"})
ACTION_FIELDS = frozenset({"action", "tool", "args", "text", "to", "path", "with", "attendees", "uses"})
ACTION_KINDS = ("say", "tool", "handoff", "meet", "pass")
INTERACTION_TOOLS = frozenset({"meet", "handoff"})
KIT_TOOL_NAMES = frozenset({
    "web_search", "fs_list", "fs_read", "fs_write", "bash", "memory_read", "memory_write",
    "marp_render", "view_render", "python", "publish", "claim", "inspect_artifact",
})
PROVIDER_TEXT_CHARS = 2000
_SECRET_TEXT = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+\S+|OPENAI_API_KEY\s*=\s*\S+|MISTRAL_API_KEY\s*=\s*\S+)",
    re.IGNORECASE,
)
# One invalid reply may be corrected. A second consecutive invalid reply ends
# the turn so the scheduler can admit another agent while budget remains.
MAX_INVALID_REPLIES = 2


@dataclass(frozen=True)
class ContextSnapshot:
    """Inputs available to this agent, not the underlying shared state."""

    heard: list[str]
    workspace_listing: str
    change_notice: str = ""
    displayed_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class PromptInput:
    heard: list[str]
    workspace_listing: str
    memory_notes: list[str]
    last_tool_result: str | None
    supplement: str


@dataclass(frozen=True)
class TurnProfile:
    build_prompt: Callable[[PromptInput], list[ChatMessage]]
    supplement: str = ""
    supplement_chars: int = 1800
    supplement_source: str = "run traces"
    talk_follow_up: str | None = None


@dataclass(frozen=True)
class TurnRequest:
    agent_id: str
    round_index: int
    goal: str
    max_tokens: int
    profile: TurnProfile
    max_work_steps: int = 12
    max_invalid_replies: int = MAX_INVALID_REPLIES


@dataclass(frozen=True)
class MemoryPort:
    working_notes: Callable[[], list[str]]
    last_result: Callable[[], str | None]
    remember_error: Callable[[str], None]
    # Return the private durable pointer, or None if persistence failed.
    save_overflow: Callable[[str], str | None]


@dataclass(frozen=True)
class CompletionCall:
    turn_id: str
    messages: list[ChatMessage]
    max_tokens: int
    kind: CallKind


@dataclass(frozen=True)
class AdmittedReply:
    completion: CompletionResult
    attempt_id: str | None
    cost_usd: float


@dataclass(frozen=True)
class ActionCall:
    action: dict[str, Any]
    turn_id: str
    action_id: str
    provider: ProviderName
    uses: list[str]
    tokens: int
    cost_usd: float
    latency_ms: float

    def trace_link(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "action_id": self.action_id,
            "provider": self.provider,
            "uses": self.uses,
        }


ActionPort = Callable[[ActionCall], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class TurnPorts:
    context: Callable[[], Awaitable[ContextSnapshot]]
    memory: MemoryPort
    # None means dispatch was not admitted. Transport failures and cancellation
    # remain exceptions for the caller to handle, rather than successful turns.
    complete: Callable[[CompletionCall], Awaitable[AdmittedReply | None]]
    tool: ActionPort
    interact: ActionPort
    observe: Callable[[EventKind, dict[str, Any]], Awaitable[None]]
    stop: Callable[[], StopReason | None]
    persistence: TurnPersistence | None = None
    # A selected port can replay its operation by action ID. It must invalidate
    # the cursor before starting any projection that cannot safely run twice.
    replay_before_projection: Callable[[ActionCall], bool] = lambda _call: False


@dataclass(frozen=True)
class ActionReceipt:
    call: ActionCall
    outcome: dict[str, Any]


@dataclass(frozen=True)
class TurnResult:
    status: TurnStatus
    receipts: tuple[ActionReceipt, ...]
    # IDs of emitted replies when the completion port provides them. Replaced
    # length-limited attempts remain in the caller's admission ledger.
    accepted_attempt_ids: tuple[str, ...]


class TurnCursor(BaseModel):
    """Position within a normalized provider reply, including acknowledged action feedback."""

    step: int = Field(ge=1)
    calls: tuple[ActionCall, ...]
    next_action: int = Field(ge=0)
    receipts: tuple[ActionReceipt, ...]
    accepted: tuple[str, ...]
    prior_heard: dict[str, str]
    initial_tool_result: str | None
    feedback: tuple[str, ...]
    missing_reads: tuple[str, ...]
    prior_missing: tuple[str, ...]
    last_public: str
    talk_follow_up: bool
    work_used: int = Field(ge=0)

    def verify(self, request: TurnRequest) -> None:
        turn_id = f"{request.round_index}.{request.agent_id}.{self.step}"
        if self.step > request.max_work_steps + 4 or self.next_action > len(self.calls) or not self.calls:
            raise ValueError("Turn cursor is outside the assignment")
        if any(call.turn_id != turn_id or call.action_id != f"{turn_id}.{ordinal}"
               for ordinal, call in enumerate(self.calls, 1)):
            raise ValueError("Saved actions belong to a different assignment")
        acknowledged = tuple(receipt.call for receipt in self.receipts if receipt.call.turn_id == turn_id)
        if acknowledged != self.calls[:self.next_action] or any(receipt.outcome.get("effect_unknown") for receipt in self.receipts):
            raise ValueError("Turn cursor does not match its acknowledged effects")


@dataclass(frozen=True)
class TurnPersistence:
    save: Callable[[TurnCursor], None]
    invalidate: Callable[[], None]
    resume: TurnCursor | None = None


async def run_turn(request: TurnRequest, ports: TurnPorts) -> TurnResult:
    profile = request.profile
    goal = f"Goal: {request.goal}"
    persistence = ports.persistence
    resumed = persistence.resume if persistence is not None else None
    if resumed is not None:
        resumed.verify(request)
    initial_tool_result = resumed.initial_tool_result if resumed is not None else ports.memory.last_result()
    prior_heard = dict(resumed.prior_heard) if resumed is not None else {}
    feedback = list(resumed.feedback) if resumed is not None else []
    receipts = list(resumed.receipts) if resumed is not None else []
    accepted = list(resumed.accepted) if resumed is not None else []
    missing_reads = set(resumed.missing_reads) if resumed is not None else set()
    last_public = resumed.last_public if resumed is not None else ""
    talk_follow_up = resumed.talk_follow_up if resumed is not None else False
    work_used = resumed.work_used if resumed is not None else 0
    invalid_replies = 0
    checkpointable = persistence is not None

    def finish(status: TurnStatus) -> TurnResult:
        return TurnResult(status, tuple(receipts), tuple(accepted))

    if resumed is not None and receipts and receipts[-1].outcome.get("yield_turn"):
        return finish("yielded")

    def finish_actions() -> TurnResult:
        work = [receipt for receipt in receipts if receipt.call.action["action"] != "pass"]
        if not work:
            return finish("pass")
        return finish("acted" if any(receipt.outcome.get("ok") for receipt in work) else "failed")

    def save(step: int, calls: tuple[ActionCall, ...], next_action: int, prior_missing: set[str]) -> None:
        if persistence is not None and checkpointable:
            persistence.save(TurnCursor(
                step=step, calls=calls, next_action=next_action, receipts=tuple(receipts),
                accepted=tuple(accepted), prior_heard=prior_heard, initial_tool_result=initial_tool_result,
                feedback=tuple(feedback), missing_reads=tuple(sorted(missing_reads)),
                prior_missing=tuple(sorted(prior_missing)), last_public=last_public,
                talk_follow_up=talk_follow_up, work_used=work_used,
            ))

    first_step = resumed.step if resumed is not None else 1
    for step in range(first_step, request.max_work_steps + 5):
        if reason := ports.stop():
            return finish(reason)
        if resumed is not None:
            calls = resumed.calls
            next_action = resumed.next_action
            prior_missing = set(resumed.prior_missing)
            resumed = None
        else:
            if persistence is not None:
                persistence.invalidate()
            snapshot = await ports.context()
            heard, prior_heard = latest_teammate_updates(snapshot.heard, previous=prior_heard)
            notice = snapshot.change_notice
            listing = bound_text(
                f"{snapshot.workspace_listing}\n{notice}" if notice else snapshot.workspace_listing,
                LISTING_CHARS,
                durable="shared file ledger" if notice else "workspace listing",
                keep=[goal, notice],
            )
            memory_notes = [
                bound_text(note, 220, durable="memory/journal.md") if len(note) > 220 else note
                for note in summarize_memory(ports.memory.working_notes())
            ]
            raw_result = "\n".join(feedback) if feedback else initial_tool_result
            bounded_result = raw_result
            if raw_result:
                durable = "trace tool_call"
                if len(raw_result) > TOOL_RESULT_CHARS:
                    durable = ports.memory.save_overflow(raw_result) or durable
                bounded_result = (
                    bound_turn_results(feedback, durable=durable)
                    if feedback else bound_tool_result(raw_result, durable=durable)
                )
            supplement = profile.supplement
            if supplement:
                supplement = bound_text(supplement, profile.supplement_chars, durable=profile.supplement_source)
            messages = fit_messages(
                profile.build_prompt(PromptInput(bound_heard(heard), listing, memory_notes, bounded_result, supplement)),
                keep=[goal, notice, "Shared objective:", "Follow-up objective:"],
            )
            input_refs = visible_refs(snapshot.displayed_refs, messages[-1].content, raw_result) if messages else []
            turn_id = f"{request.round_index}.{request.agent_id}.{step}"
            await ports.observe("prompt", {
                "round": request.round_index, "turn_id": turn_id, "input_refs": input_refs,
                "messages": [item.model_dump() for item in messages],
            })

            started = time.perf_counter()
            call_cap = request.max_tokens
            reply = await ports.complete(CompletionCall(turn_id, messages, call_cap, "turn"))
            if reply is None:
                return finish(ports.stop() or "denied")
            result = reply.completion
            tokens = result.input_tokens + result.output_tokens
            cost = reply.cost_usd
            parsed = parse_actions(result.text)
            truncated = (result.finish_reason or "").lower() in {"length", "max_tokens"}
            if truncated and not (result.text or "").strip():
                parsed = _reject("truncated", "The reply was cut off before a usable action.")
            if truncated and (parsed.get("broken") or not result.text.strip()) and call_cap < request.max_tokens:
                retry = await ports.complete(CompletionCall(turn_id, messages, request.max_tokens, "length_recovery"))
                if retry is None:
                    return finish(ports.stop() or "denied")
                reply = retry
                result = retry.completion
                tokens += result.input_tokens + result.output_tokens
                cost = round(cost + retry.cost_usd, 8)
                parsed = parse_actions(result.text)
            actions = parsed["actions"]
            for action in actions:
                requested = action.get("uses")
                action["uses"] = [ref for ref in input_refs if isinstance(requested, list) and ref in requested]
            if reply.attempt_id is not None:
                accepted.append(reply.attempt_id)
            provider_text, provider_text_truncated = bounded_provider_text(result.text)
            reply_event = {
                "round": request.round_index,
                "text": json.dumps({"actions": actions}),
                "provider_text": provider_text,
                "provider_text_truncated": provider_text_truncated,
                "normalized": True,
                "parse": "invalid" if parsed.get("broken") else "actions",
                "provider_text_empty": not (result.text or "").strip(),
                "turn_id": turn_id,
                "attempt_id": reply.attempt_id,
                "tokens": tokens,
                "latency_ms": result.latency_ms or round((time.perf_counter() - started) * 1000, 2),
                "cost_usd": cost,
                "model": result.model,
                "provider": result.provider,
            }
            if result.finish_reason:
                reply_event["finish_reason"] = result.finish_reason
            if parsed.get("broken"):
                reply_event["error"] = parsed["error"]
                if parsed.get("reason"):
                    reply_event["reason"] = parsed["reason"]
            await ports.observe("reply", reply_event)
            if parsed.get("broken"):
                error = json.dumps({
                    "ok": False,
                    "error": parsed["error"],
                    "goal": request.goal,
                }, ensure_ascii=True)
                ports.memory.remember_error(error)
                feedback = [error]
                invalid_replies += 1
                if invalid_replies >= max(1, request.max_invalid_replies):
                    return finish("failed")
                continue
            invalid_replies = 0

            if (
                len(actions) == 1
                and actions[0]["action"] == "say"
                and last_public
                and str(actions[0].get("text") or "").strip() == last_public
            ):
                actions = [{"action": "pass"}]
            calls = tuple(
                ActionCall(action, turn_id, f"{turn_id}.{index}", result.provider, action.get("uses", []),
                           tokens, cost, result.latency_ms)
                for index, action in enumerate(actions, 1)
            )
            feedback = []
            next_action = 0
            prior_missing = set(missing_reads)
            save(step, calls, next_action, prior_missing)

        actions = [call.action for call in calls]
        tool_actions = [action for action in actions if action["action"] == "tool"]
        for index in range(next_action, len(calls)):
            call = calls[index]
            if persistence is not None and not ports.replay_before_projection(call):
                persistence.invalidate()
            action = call.action
            kind = action["action"]
            if kind == "pass":
                outcome = {"tried": {"action": "pass"}, "ok": True, "public_message": ""}
            elif kind == "tool":
                outcome = await ports.tool(call)
            else:
                outcome = await ports.interact(call)
            receipts.append(ActionReceipt(call, outcome))
            if outcome.get("effect_unknown"):
                checkpointable = False
            await ports.observe("action", {
                "round": request.round_index, **call.trace_link(), "tried": outcome.get("tried"),
                "ok": outcome.get("ok"), "error": outcome.get("error"),
            })
            feedback.append(json.dumps(outcome, ensure_ascii=True))
            if kind in {"say", "meet", "handoff"} and action.get("text"):
                last_public = str(action["text"])
            if kind == "tool":
                tool = action.get("tool")
                if str(tool or "") not in MEMORY_TOOLS:
                    work_used += 1
                if tool == "fs_read" and not outcome.get("ok"):
                    missing_reads.add(_read_path(action))
            save(step, calls, index + 1, prior_missing)
            if outcome.get("yield_turn"):
                return finish("yielded")
        if not tool_actions:
            if (
                profile.talk_follow_up and not talk_follow_up and work_used == 0
                and any(action["action"] == "say" for action in actions)
            ):
                talk_follow_up = True
                feedback = [json.dumps({"ok": True, "note": profile.talk_follow_up}, ensure_ascii=True)]
                continue
            return finish_actions()
        if work_used >= request.max_work_steps:
            return finish("step_limit")
        if prior_missing and all(a.get("tool") == "fs_read" and _read_path(a) in prior_missing for a in tool_actions):
            return finish_actions()
    return finish("step_limit")


def _read_path(action: dict[str, Any]) -> str:
    args = action.get("args")
    return str(args.get("path") or "") if isinstance(args, dict) else ""


def visible_refs(candidates: tuple[str, ...], prompt: str, tool_result: str | None) -> list[str]:
    """Intersect observed references with the actual fitted prompt."""
    refs = [ref for ref in candidates if ref and f"[ref:{ref}]" in prompt]
    for line in (tool_result or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("ok") and isinstance(row.get("result"), dict):
            ref = row["result"].get("read_ref")
            if isinstance(ref, str) and f'"read_ref": "{ref}"' in prompt:
                refs.append(ref)
    return list(dict.fromkeys(refs))


def parse_actions(text: str) -> dict[str, Any]:
    """Normalize actions only; never return surrounding prose or reasoning fields."""
    cleaned = (text or "").strip()
    objects, _spans, broken = extract_action_objects(cleaned)
    items = [
        _normalize_action_item(item)
        for payload in objects
        for item in (payload["actions"] if isinstance(payload.get("actions"), list) else [payload])
        if isinstance(item, dict)
    ]
    actions = [
        {key: value for key, value in item.items() if key in ACTION_FIELDS}
        for item in items
        if item.get("action") in ACTION_KINDS
    ]
    if broken:
        return _reject("invalid_json", "The action JSON was cut off or invalid.")
    if not actions and cleaned.lower() not in {"", "ok", "pass", "silent"}:
        if objects and any(isinstance(payload.get("actions"), list) and not payload["actions"] for payload in objects):
            return _reject("empty_actions", "The reply contained an empty actions list.")
        if any(item.get("action") not in ACTION_KINDS for item in items):
            bare = next(
                (str(item.get("action") or "") for item in items if item.get("action") not in ACTION_KINDS),
                "",
            )
            if bare in KIT_TOOL_NAMES:
                return _reject(
                    "bare_tool",
                    f'{bare} is a tool, not an action. Use {{"action":"tool","tool":"{bare}","args":{{...}}}}.',
                )
            return _reject("unsupported_action", "The reply used an unsupported action.")
        if objects:
            return _reject("unrecognized_action", "The reply did not contain a recognized action.")
        return _reject("not_actions", "The reply was not JSON actions or pass.")
    return {"actions": actions or [{"action": "pass"}]}


def _normalize_action_item(item: dict[str, Any]) -> dict[str, Any]:
    """Accept meet and handoff as actions, including a tool-shaped reply of those names."""
    tool = str(item.get("tool") or "")
    if item.get("action") == "tool" and tool in INTERACTION_TOOLS:
        args = item.get("args") if isinstance(item.get("args"), dict) else {}
        converted: dict[str, Any] = {"action": tool}
        for key in ("text", "to", "path", "with", "attendees", "uses"):
            if key in item:
                converted[key] = item[key]
            elif key in args:
                converted[key] = args[key]
        return converted
    return item


def _reject(reason: str, error: str) -> dict[str, Any]:
    return {"actions": [], "broken": True, "reason": reason, "error": error}


def bounded_provider_text(text: str | None) -> tuple[str, bool]:
    """Keep a bounded, secret-scrubbed copy of the provider completion."""
    cleaned = _SECRET_TEXT.sub("[redacted]", text or "")
    if len(cleaned) <= PROVIDER_TEXT_CHARS:
        return cleaned, False
    return cleaned[:PROVIDER_TEXT_CHARS], True


def extract_action_objects(text: str) -> tuple[list[dict[str, Any]], list[tuple[int, int]], bool]:
    decoder = json.JSONDecoder()
    objects: list[dict[str, Any]] = []
    spans: list[tuple[int, int]] = []
    broken = False
    index = 0
    while index < len(text):
        start = text.find("{", index)
        if start < 0:
            break
        try:
            loaded, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            rest = text[start:]
            if '"action"' in rest or '"actions"' in rest:
                broken = True
            break
        if isinstance(loaded, dict) and (loaded.get("action") or isinstance(loaded.get("actions"), list)):
            objects.append(loaded)
            spans.append((start, end))
        index = end
    if not objects and not broken and ('"action"' in text or '"actions"' in text) and "{" in text:
        broken = True
    return objects, spans, broken
