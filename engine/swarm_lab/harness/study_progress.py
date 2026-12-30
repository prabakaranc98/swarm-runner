"""Project planned and observed study phases for replay."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from swarm_lab.experiments.plugin import TeamworkPlugin
from swarm_lab.harness.teamwork import phase_rounds
from swarm_lab.harness.types import RunConfig, RunStatus


@dataclass
class Phase:
    id: str
    kind: str
    label: str
    first_round: int
    planned: int
    last_round: int | None = None
    ended: set[int] = field(default_factory=set)
    started: bool = False
    critique_received: bool = False
    skip_reason: str | None = None

    def render(self, *, terminal: bool, interrupted: bool, independent: bool) -> dict[str, Any]:
        if self.kind == "main" and independent:
            completed = max(self.ended, default=0)
        else:
            completed = len(self.ended)
        if self.skip_reason:
            state = "skipped"
        elif completed == self.planned and (self.kind != "mentor_revision" or self.critique_received):
            state = "complete"
        elif self.started:
            state = "ended_early" if terminal else "interrupted" if interrupted else "active"
        else:
            state = "pending"
        return {
            "id": self.id, "kind": self.kind, "label": self.label, "first_round": self.first_round,
            "planned": self.planned, "completed": completed, "last_round": self.last_round,
            "state": state, "critique_received": self.critique_received, "skip_reason": self.skip_reason,
        }


def study_progress(
    config: RunConfig, plugin: TeamworkPlugin, events: list[dict[str, Any]], *, status: RunStatus, interrupted: bool,
) -> list[dict[str, Any]]:
    follow, critiques, revisions = phase_rounds(config, plugin)
    follow_up = getattr(plugin, "follow_up", None)
    if follow_up is None:
        follow = 0
    main = Phase("main", "main", "Main work", 1, config.rounds)
    phases = [main]
    if follow_up is not None and follow:
        label = "Blog" if follow_up.id == "blog" else follow_up.id.replace("_", " ").capitalize()
        phases.append(Phase(follow_up.id, "follow_up", label, config.rounds + 1, follow))
    cycles = [
        Phase(f"mentor.{index + 1}", "mentor_revision", f"Critique {index + 1}",
              config.rounds + follow + index * revisions + 1, revisions)
        for index in range(critiques)
    ]
    phases.extend(cycles)
    by_round = {
        step: phase for phase in phases for step in range(phase.first_round, phase.first_round + phase.planned)
    }
    for event in events:
        kind = event["kind"]
        cycle = event["critique_round"]
        if kind in {"round_started", "round_ended"}:
            step = event["round"]
            phase = by_round.get(step)
            if phase and event["phase"] in {None, phase.id, phase.kind}:
                phase.started = True
                phase.last_round = max(phase.last_round or 0, step)
                if kind == "round_ended":
                    phase.ended.add(step)
        elif kind == "follow_up_started" and len(phases) > 1 and phases[1].kind == "follow_up":
            phases[1].started = True
        elif kind == "mentor_critique" and isinstance(cycle, int) and 1 <= cycle <= len(cycles):
            cycles[cycle - 1].started = cycles[cycle - 1].critique_received = True
        elif kind == "downstream_skipped":
            skipped = json.loads(event["skipped"] or "[]")
            for phase in phases:
                if phase.kind == "follow_up" and (phase.id in skipped or "blog" in skipped):
                    phase.skip_reason = event["reason"] or "downstream_skipped"
            if "mentor" in skipped or "mentor_revision" in skipped:
                for phase in cycles[(cycle or 1) - 1:]:
                    phase.skip_reason = event["reason"] or "downstream_skipped"

    terminal = status not in {"queued", "running", "stopping"}
    return [
        phase.render(terminal=terminal, interrupted=interrupted, independent=config.scheduling == "independent")
        for phase in phases
    ]
