"""Measured execution outcomes; never a score for cooperation or emergence."""

from __future__ import annotations

from collections import Counter
from statistics import median
from typing import Any

from swarm_lab.harness.types import TraceEntry


def runtime_telemetry(traces: list[TraceEntry]) -> dict[str, Any]:
    rows = [entry.payload for entry in traces if entry.kind == "agent_turn"]
    if not rows:
        return {"recorded": False, "note": "Turn lifecycle telemetry was not recorded for this run."}
    stages: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    agents: dict[str, Counter[str]] = {}
    durations: list[float] = []
    waits: list[float] = []
    active: set[str] = set()
    peak = 0
    for row in rows:
        stage = str(row["stage"])
        assignment = str(row["assignment_id"])
        identity = str(row["agent_id"])
        stages[stage] += 1
        agents.setdefault(identity, Counter())[stage] += 1
        if stage == "started":
            active.add(assignment)
            waits.append(float(row.get("queue_ms") or 0))
            peak = max(peak, len(active))
        elif stage in {"finished", "failed", "cancelled", "skipped"}:
            if assignment in active:
                durations.append(float(row.get("duration_ms") or 0))
            active.discard(assignment)
            outcomes[str(row.get("outcome") or "unclassified")] += 1
    return {
        "recorded": True, "stages": dict(stages), "outcomes": dict(outcomes),
        "agents": {identity: dict(counts) for identity, counts in agents.items()},
        "agents_started": sum(1 for counts in agents.values() if counts["started"] or counts["resumed"]),
        "peak_active_turns": peak, "active_turns": len(active),
        "median_queue_ms": round(median(waits), 2) if waits else None,
        "median_turn_ms": round(median(durations), 2) if durations else None,
        "note": "Execution and exposure are measured; these counts do not establish cooperation or understanding.",
    }
