"""Bind independent study turns to durable activations and safe resume points."""

from __future__ import annotations

import asyncio
import fcntl
import sqlite3
import time
from bisect import bisect_right
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, BinaryIO, Literal

from pydantic import BaseModel, Field

from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.activations import Activation, TurnCommit, Wait
from swarm_lab.harness.agent_turn import TurnCursor, TurnPersistence
from swarm_lab.harness.durable_scheduler import DurableScheduler
from swarm_lab.harness.scheduler import ScheduleEvent, TurnAssignment

MAIN_PHASE = "main"
TURN_PHASE = "main_turn"
BETWEEN_PHASES = "between_phases"
FENCED_PHASE = "finalizing"
CHECKPOINT_VERSION = 1
StudyPhase = Literal["main_summary", "blog", "mentor", "finalization"]


class PhaseProgress(BaseModel):
    next_phase: StudyPhase
    rounds_completed: int = Field(ge=0)
    blog_rounds_completed: int = Field(default=0, ge=0)
    recap_text: str = ""
    recap_payload: dict[str, Any] = Field(default_factory=dict)
    mentor_rounds: list[dict[str, Any]] = Field(default_factory=list)
    memory_log: list[dict[str, Any]] = Field(default_factory=list)


class StudyRecoveryError(ValueError):
    pass


class StudyAlreadyOwned(StudyRecoveryError):
    pass


def lock_study(root: Path, *, create: bool = True) -> BinaryIO:
    """Hold one process owner for the run, including its filesystem effects."""
    if create:
        root.mkdir(parents=True, exist_ok=True)
    handle = (root / ".study.lock").open("a+b" if create else "rb")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        if isinstance(exc, BlockingIOError):
            raise StudyAlreadyOwned("This run already has an execution owner") from exc
        raise
    return handle


def load_study_checkpoint(root: Path, run_id: str) -> dict[str, Any]:
    path = root / "activations.sqlite"
    if not path.is_file():
        raise StudyRecoveryError("This run has no durable study checkpoint")
    try:
        store = ActivationStore(path, read_only=True)
        try:
            checkpoint = store.sealed_checkpoint(run_id, BETWEEN_PHASES)
            if checkpoint is not None:
                PhaseProgress.model_validate(checkpoint["phase_progress"])
            else:
                checkpoint = store.sealed_checkpoint(run_id, MAIN_PHASE, allow_unstarted=True)
            if checkpoint is None:
                checkpoint = store.active_checkpoint(run_id, TURN_PHASE)
        finally:
            store.close()
    except (KeyError, sqlite3.DatabaseError, ValueError) as exc:
        raise StudyRecoveryError("The durable checkpoint could not be read") from exc
    if checkpoint is None:
        raise StudyRecoveryError("No safe study checkpoint. An activation or later phase may have unfinished effects.")
    if checkpoint.get("version") != CHECKPOINT_VERSION:
        raise StudyRecoveryError("This checkpoint version is unsupported")
    return checkpoint


class IndependentStudyScheduler:
    def __init__(
        self, store: ActivationStore, run_id: str, *, concurrency: int, ticks: int,
        dispatch: Callable[[TurnAssignment], Awaitable[str | Wait]],
        participation: Mapping[str, Sequence[int]],
        should_stop: Callable[[], bool],
        record: Callable[[ScheduleEvent], None],
        on_progress: Callable[[dict[str, int], int], None],
        snapshot: Callable[[dict[str, int]], dict[str, Any]],
        save_turn_cursors: Callable[[], bool] = lambda: False,
        stop_event: asyncio.Event | None = None,
        final_barrier: bool = False,
        max_turn_lead: int | None = None,
    ) -> None:
        self.store = store
        self.run_id = run_id
        self.concurrency = concurrency
        self.ticks = ticks
        self.dispatch = dispatch
        self.participation = participation
        self.should_stop = should_stop
        self.record = record
        self.on_progress = on_progress
        self.snapshot = snapshot
        self.save_turn_cursors = save_turn_cursors
        self.stop_event = stop_event
        self.final_barrier = final_barrier
        if max_turn_lead is not None and (type(max_turn_lead) is not int or max_turn_lead < 1):
            raise ValueError("max_turn_lead must be a positive integer")
        self.max_turn_lead = max_turn_lead
        self._scheduler: DurableScheduler | None = None

    def signal(self, topic: str, revision: int) -> None:
        if self._scheduler is not None:
            self._scheduler.signal(self.run_id, topic, revision)

    async def run(
        self, positions: dict[str, int], *, resume_checkpoint: dict[str, Any] | None = None,
    ) -> dict[str, int]:
        positions = positions.copy()
        saved = resume_checkpoint if resume_checkpoint and "turn_cursor" in resume_checkpoint else None
        # Older checkpoints stored every local tick, including no-op activations.
        sparse = resume_checkpoint is None or resume_checkpoint.get("sparse_participation") is True

        def next_tick(identity: str, previous: int) -> int | None:
            if not sparse:
                return previous + 1 if previous < self.ticks else None
            planned = self.participation[identity]
            index = bisect_right(planned, previous)
            return planned[index] if index < len(planned) else None

        def snapshot(ticks: dict[str, int]) -> dict[str, Any]:
            return {"version": CHECKPOINT_VERSION, **self.snapshot(ticks), "sparse_participation": sparse}

        def seal() -> None:
            if not self.store.seal_checkpoint(self.run_id, MAIN_PHASE, snapshot(positions)):
                raise RuntimeError("The checkpoint was never sealed")

        if resume_checkpoint is None:
            self.store.enroll(
                self.run_id, {identity: {"tick": 0} for identity in positions},
                finished={identity for identity, planned in self.participation.items() if not planned},
            )
            seal()
        else:
            if saved is not None:
                if not self.save_turn_cursors():
                    raise StudyRecoveryError("This study cannot continue a saved action cursor")
                self.store.requeue_active_turn(self.run_id, TURN_PHASE)
            self.store.requeue_unstarted(self.run_id)

        active: dict[str, tuple[TurnAssignment, float, float]] = {}

        async def handle(activation: Activation) -> TurnCommit:
            nonlocal saved
            previous = activation.checkpoint["tick"]
            tick = next_tick(activation.agent_id, previous)
            if previous != positions[activation.agent_id] or tick is None:
                raise RuntimeError("Durable activation and study clocks differ")
            has_next_turn = next_tick(activation.agent_id, tick) is not None
            item = TurnAssignment(activation.agent_id, tick)
            recovered = TurnCursor.model_validate(saved["turn_cursor"]) if saved is not None else None
            elapsed = float(saved["duration_ms"]) if saved is not None else 0.0
            if saved is not None and (saved["owner"]["agent_id"], saved["tick"]) != (item.agent_id, item.tick):
                raise RuntimeError("Saved turn was not the first recovery claim")
            saved = None
            if self.should_stop():
                if recovered is None:
                    self.record(ScheduleEvent(item, "queued"))
                self.record(ScheduleEvent(item, "skipped", "stop_requested", activation.queue_ms))
                return TurnCommit({"tick": previous}, "stop_requested", finished=True)
            wake = asdict(activation.signal_wake) if activation.signal_wake is not None else activation.checkpoint.get("wake")
            if activation.signal_wake is not None and recovered is None:
                reason = "board_revision" if activation.signal_wake.revision is not None else "deadline"
                self.record(ScheduleEvent(item, "woke", reason, detail=wake))
            if not sparse and tick not in self.participation[activation.agent_id]:
                self.record(ScheduleEvent(item, "skipped", "speak_policy"))
                checkpoint = {"tick": tick, "wake": wake} if wake else {"tick": tick}
                return TurnCommit(checkpoint, "speak_policy", finished=not has_next_turn)

            started = time.perf_counter() - elapsed / 1000
            active[activation.agent_id] = (item, started, activation.queue_ms)
            if recovered is None:
                self.record(ScheduleEvent(item, "queued"))
                self.record(ScheduleEvent(item, "started", queue_ms=activation.queue_ms))
            else:
                self.record(ScheduleEvent(item, "resumed", "saved_cursor"))

            def save(cursor: TurnCursor) -> None:
                if self.save_turn_cursors():
                    self.store.seal_active_turn(activation, TURN_PHASE, lambda: {
                        **snapshot(positions),
                        "tick": item.tick, "duration_ms": (time.perf_counter() - started) * 1000,
                        "turn_cursor": cursor.model_dump(mode="json"),
                    })

            persistence = None
            if self.save_turn_cursors():
                persistence = TurnPersistence(
                    save, lambda: self.store.invalidate_active_turn(activation, TURN_PHASE), recovered,
                )
                if recovered is not None:
                    persistence.save(recovered)
            try:
                assignment = TurnAssignment(item.agent_id, item.tick, context={
                    "turn_persistence": persistence, "work_wake": wake, "has_next_turn": has_next_turn,
                })
                outcome = await self.dispatch(assignment)
            except BaseException as exc:
                stage = "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
                self._finish(active, activation.agent_id, stage, "cancelled" if stage == "cancelled" else "handler_error")
                raise
            if isinstance(outcome, Wait):
                if not has_next_turn or self.should_stop():
                    return TurnCommit({"tick": tick}, "wait_requested", finished=True)
                # A required signal may come from a future tick outside the admitted window.
                if self.max_turn_lead is not None and outcome.deadline is None:
                    raise ValueError("A bounded turn window requires a wait deadline")
                return TurnCommit({"tick": tick}, "wait_requested", wait=outcome)
            return TurnCommit({"tick": tick}, outcome, finished=not has_next_turn)

        def settled(activation: Activation, commit: TurnCommit) -> None:
            identity = activation.agent_id
            if identity in active:
                self._finish(active, identity, "finished", commit.outcome)
            positions[identity] = commit.checkpoint["tick"]
            frontier = min(
                (next_tick(identity, tick) or self.ticks + 1) - 1 for identity, tick in positions.items()
            )
            self.on_progress(positions, frontier)
            if self.store.quiescent(self.run_id):
                seal()

        remaining = sum(
            len(self.participation[identity]) - bisect_right(self.participation[identity], tick)
            if sparse else self.ticks - tick
            for identity, tick in positions.items()
        )

        def deferred_agents() -> list[str]:
            # A running turn still counts as pending until its effects commit. Rebuild
            # the window on resume and skip absent ticks in sparse participation plans.
            pending = {actor: tick for actor, position in positions.items()
                       if (tick := next_tick(actor, position)) is not None}
            first = min(pending.values(), default=self.ticks)
            ceiling = self.ticks - int(self.final_barrier and first < self.ticks)
            if self.max_turn_lead is not None:
                ceiling = min(ceiling, first + self.max_turn_lead - 1)
            return [actor for actor, tick in pending.items() if tick > ceiling]

        if remaining:
            scheduler = DurableScheduler(
                self.store, handle, concurrency=self.concurrency, on_settled=settled, fail_fast=True,
                defer_start=True,
                deferred_agents=deferred_agents if self.final_barrier or self.max_turn_lead is not None else None,
            )
            self._scheduler = scheduler
            try:
                if saved is not None and not self.should_stop():
                    await scheduler.drain(self.run_id, max_activations=1, should_stop=self.should_stop)
                    remaining -= 1
                if remaining:
                    await scheduler.serve(
                        self.run_id, max_activations=remaining, should_stop=self.should_stop, stop_event=self.stop_event,
                    )
            finally:
                self._scheduler = None
                for identity in list(active):
                    self._finish(active, identity, "failed", "activation_unsettled")
        if saved is not None and self.should_stop():
            self.record(ScheduleEvent(TurnAssignment(saved["owner"]["agent_id"], saved["tick"]), "skipped", "stop_requested"))
        phase, payload = FENCED_PHASE, {}
        if not self.should_stop():
            if any(next_tick(identity, tick) is not None for identity, tick in positions.items()):
                raise RuntimeError("Independent scheduler returned with unfinished activations")
            phase = BETWEEN_PHASES
            payload = {
                **snapshot(positions),
                "phase_progress": PhaseProgress(
                    next_phase="main_summary", rounds_completed=max(positions.values(), default=0),
                ).model_dump(mode="json"),
            }
        if not self.store.seal_checkpoint(self.run_id, phase, payload):
            raise RuntimeError("The study has unsettled activations")
        return positions

    def _finish(
        self, active: dict[str, tuple[TurnAssignment, float, float]], identity: str, stage: str, outcome: str,
    ) -> None:
        assignment, started, queue_ms = active.pop(identity)
        self.record(ScheduleEvent(assignment, stage, outcome, queue_ms, round((time.perf_counter() - started) * 1000, 2)))
