"""Connect a durable activation to the existing standalone action loop."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import replace

from swarm_lab.harness.activations import Activation, MessageDraft, TurnCommit
from swarm_lab.harness.agent_turn import ActionCall, ContextSnapshot, TurnPorts, TurnRequest, TurnResult, run_turn

TurnDecision = Callable[[TurnResult], TurnCommit]


async def run_durable_turn(
    activation: Activation,
    request: TurnRequest,
    ports: TurnPorts,
    *,
    peers: Collection[str],
    decide: TurnDecision,
) -> TurnCommit:
    """Project the claimed inbox and stage addressed speech for the turn commit.

    The caller owns the completion and local tool ports. The decision callback
    selects the checkpoint, consumed cursor and next activation condition.
    """
    if activation.agent_id != request.agent_id:
        raise ValueError("Turn does not belong to its activation")
    outbox: list[MessageDraft] = []
    lines = [
        f"[ref:mail:{item.sequence}] {item.sender or 'host'} ({item.topic}): {item.text}"
        for item in activation.inbox
    ]
    refs = tuple(f"mail:{item.sequence}" for item in activation.inbox)

    async def context() -> ContextSnapshot:
        snapshot = await ports.context()
        return replace(snapshot, heard=[*snapshot.heard, *lines], displayed_refs=(*snapshot.displayed_refs, *refs))

    async def interact(call: ActionCall) -> dict:
        action = call.action
        target = action.get("to")
        text = action.get("text") or ""
        if action["action"] != "say":
            return await ports.interact(call)
        if not isinstance(target, str) or target == activation.agent_id or target not in peers:
            return {"tried": action, "ok": False, "error": "Name a registered teammate to send a durable message"}
        if not isinstance(text, str) or not text.strip():
            return {"tried": action, "ok": False, "error": "A durable message needs text"}
        outbox.append(MessageDraft(target, "agent", text))
        return {"tried": action, "ok": True, "disposition": "staged", "recipient": target}

    if ports.persistence is not None and ports.persistence.resume is not None:
        ports.persistence.resume.verify(request)
        for receipt in ports.persistence.resume.receipts:
            if receipt.outcome.get("disposition") == "staged":
                if receipt.call.action["action"] != "say" or not (await interact(receipt.call))["ok"]:
                    raise ValueError("The saved staged message no longer has a permitted recipient")

    result = await run_turn(request, replace(ports, context=context, interact=interact))
    commit = decide(result)
    return replace(commit, messages=(*commit.messages, *outbox))
