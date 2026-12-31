"""Durable action intents and bounded receipts projected from the run trace."""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.types import TraceEntry


async def record_action_effect(
    trace: TraceLog,
    *,
    agent_id: str,
    round_index: int,
    phase: str,
    operation: str,
    effect: str,
    resource: dict[str, str] | None,
    link: dict[str, Any],
    invoke: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """Record intent before an action and retain its observable receipt."""
    action_id = link.get("action_id")
    identity = {
        "effect_id": f"{phase}:{action_id}" if action_id else uuid4().hex,
        "agent_id": agent_id, "round": round_index, "phase": phase,
        "operation": operation, "effect": effect,
        "action_id": action_id, "turn_id": link.get("turn_id"),
        "resource": resource,
    }
    trace.add("effect", {**identity, "state": "intent"})
    try:
        outcome = await invoke()
    except BaseException as exc:
        trace.add("effect", {**identity, "state": "unknown", "failure_type": type(exc).__name__})
        raise

    result = outcome.get("result") or {}
    delivered = outcome.pop("_effect_receipt", {})
    file = delivered.get("wrote") or (result.get("wrote") if isinstance(result, dict) else None)
    published = {
        key: file[key] for key in ("path", "scope", "bytes", "write_id", "source_write_id", "sha256")
        if key in file
    } if isinstance(file, dict) else None
    receipt = {
        "ok": bool(outcome.get("ok")), "write": published,
        "read_ref": action_id if isinstance(result, dict) and result.get("read_ref") == action_id else None,
        "handoff_id": outcome.get("handoff_id"), "message_id": delivered.get("message_id"),
    }
    if work_item := delivered.get("work_item"):
        receipt["work_item"] = {
            key: work_item[key] for key in ("id", "title", "creator", "suggested_peer", "state", "revision", "owner", "artifact", "target_path") if key in work_item
        }
    if outcome.get("yield_turn"):
        receipt["work_wait"] = {key: result[key] for key in ("id", "after_revision", "deadline")}
    # Direct toolkit calls report uncertainty at the top level. The team adapter
    # carries it in its private effect receipt until this point.
    state = "unknown" if outcome.get("effect_unknown") or delivered.get("outcome_unknown") else "returned"
    trace.add("effect", {**identity, "state": state, "receipt": receipt})
    if state == "unknown":
        outcome["effect_unknown"] = True
    return outcome


def work_board_observation(traces: list[TraceEntry], *, limit: int = 12) -> dict[str, Any]:
    latest: dict[int, dict[str, Any]] = {}
    for entry in traces:
        payload = entry.payload
        if entry.kind != "effect" or payload.get("operation") != "work_update" or payload.get("state") != "returned":
            continue
        item = (payload.get("receipt") or {}).get("work_item")
        if item is not None and item["revision"] > latest.get(item["id"], {}).get("revision", 0):
            latest[item["id"]] = {**item, "seq": entry.seq}
    counts = Counter(item["state"] for item in latest.values())
    return {
        "counts": dict(counts),
        "total": len(latest),
        "peer_completions": sum(
            1 for item in latest.values()
            if item["state"] == "done" and item.get("owner") and item.get("creator")
            and item["owner"] != item["creator"]
        ),
        "items": sorted(latest.values(), key=lambda item: item["seq"], reverse=True)[:limit],
    }


def effect_rows(traces: list[TraceEntry]) -> list[dict[str, Any]]:
    """Collapse journal entries by effect ID. Keep only the public receipt fields."""
    operations: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in sorted(traces, key=lambda item: item.seq):
        payload = entry.payload
        if entry.kind == "effect":
            effect_id = payload.get("effect_id")
            if not effect_id:
                continue
            bucket = ("action", effect_id)
            body = {key: payload[key] for key in (
                "agent_id", "round", "phase", "operation", "effect", "action_id", "turn_id", "resource", "receipt", "failure_type",
            ) if key in payload}
            state = "open" if payload["state"] == "intent" else payload["state"]
        elif entry.kind == "model_attempt":
            stage = payload.get("state")
            count = stage in {"count_dispatch", "count_settled"}
            effect_id = payload.get("count_id" if count else "attempt_id")
            if not effect_id or stage == "denied":
                continue
            bucket = ("provider_count" if count else "provider", effect_id)
            if stage in {"transport_started", "transport_failed", "transport_returned"}:
                if bucket in operations:
                    attempts = operations[bucket].setdefault("transport_invocations", {})
                    attempts[payload["invocation"]] = stage.removeprefix("transport_")
                continue
            body = {key: payload[key] for key in (
                "agent_id", "round", "phase", "turn_id", "provider", "model", "route", "call", "request_id",
                "reserved_tokens", "bound_tokens", "reserved_usd", "reservation_kind", "reported_model",
                "input_tokens", "output_tokens", "reported_usd", "allocated_unknown_tokens",
                "allocated_unknown_usd", "counted_input_tokens", "bound_violated",
            ) if key in payload}
            body["operation"] = "input_count" if count else "generation"
            if stage in {"dispatch", "count_dispatch"}:
                state = "open"
            elif stage == "count_settled":
                state = "unknown" if payload.get("error") else "returned"
            elif stage == "settled":
                state = "reported" if payload.get("usage") == "reported" else "unknown"
            else:
                continue
        else:
            continue
        if bucket not in operations:
            operations[bucket] = {"id": effect_id, "kind": bucket[0], "first_seq": entry.seq}
        operation = operations[bucket]
        if entry.kind == "effect" and payload["state"] == "intent":
            operation["dispatches"] = operation.get("dispatches", 0) + 1
        operation.update(body, state=state, last_seq=entry.seq)

    return sorted(operations.values(), key=lambda item: item["first_seq"], reverse=True)


def effect_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "recorded": bool(rows),
        "total": len(rows),
        "states": dict(Counter(row["state"] for row in rows)),
        "kinds": dict(Counter(row["kind"] for row in rows)),
        "failed_transport_invocations": sum(
            value == "failed" for row in rows for value in row.get("transport_invocations", {}).values()
        ),
        "open_verified_tokens": sum(
            row.get("reserved_tokens", 0) for row in rows
            if row["state"] == "open" and row.get("reservation_kind") == "verified"
        ),
    }
