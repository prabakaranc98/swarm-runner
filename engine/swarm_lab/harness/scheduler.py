"""Scheduling knows identities and assignments, never agent memory or tools."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class TurnAssignment:
    agent_id: str
    tick: int
    phase: str = "main"
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ScheduleEvent:
    assignment: TurnAssignment
    stage: str
    outcome: str | None = None
    queue_ms: float = 0
    duration_ms: float = 0
    detail: dict[str, Any] | None = None


class AgentWorker(Protocol):
    """Worker boundary. A remote implementation must preserve per-agent order."""

    agent_id: str

    async def run(self, assignment: TurnAssignment) -> str | None: ...

    def snapshot(self) -> dict[str, Any]: ...


class LocalAgentWorker:
    """Serial execution for one private agent runtime, independent of peers."""

    def __init__(self, agent_id: str, handler: Callable[[TurnAssignment], Awaitable[str | None]]) -> None:
        self.agent_id = agent_id
        self._handler = handler
        self._lock = asyncio.Lock()
        self.completed = 0
        self.failed = 0
        self.status = "idle"

    async def run(self, assignment: TurnAssignment) -> str | None:
        if assignment.agent_id != self.agent_id:
            raise ValueError("assignment belongs to a different agent")
        async with self._lock:
            self.status = "running"
            try:
                outcome = await self._handler(assignment)
            except asyncio.CancelledError:
                self.status = "cancelled"
                raise
            except Exception:
                self.failed += 1
                self.status = "failed"
                raise
            else:
                self.completed += 1
                self.status = "idle"
                return outcome

    def snapshot(self) -> dict[str, Any]:
        return {"assignments_finished": self.completed, "handler_errors": self.failed, "status": self.status}


async def settle_tasks(turns: Iterable[Awaitable[Any]]) -> None:
    """Cancel and join siblings before returning an error or cancellation."""
    tasks = [asyncio.ensure_future(turn) for turn in turns]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


class AgentScheduler:
    def __init__(
        self, workers: Iterable[AgentWorker], *, concurrency: int,
        on_event: Callable[[ScheduleEvent], None] = lambda _event: None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be positive")
        workers = list(workers)
        self.workers = {worker.agent_id: worker for worker in workers}
        if len(self.workers) != len(workers):
            raise ValueError("agent identities must be unique")
        self._slots = asyncio.Semaphore(concurrency)
        self._on_event = on_event
        self._aborted = False

    async def _dispatch(self, assignment: TurnAssignment, should_stop: Callable[[], bool]) -> bool:
        queued = time.perf_counter()
        started: float | None = None
        queue_ms = 0.0
        self._on_event(ScheduleEvent(assignment, "queued"))
        try:
            async with self._slots:
                queue_ms = round((time.perf_counter() - queued) * 1000, 2)
                if self._aborted or should_stop():
                    self._on_event(ScheduleEvent(assignment, "skipped", "stop_requested", queue_ms))
                    return False
                started = time.perf_counter()
                self._on_event(ScheduleEvent(assignment, "started", queue_ms=queue_ms))
                outcome = await self.workers[assignment.agent_id].run(assignment)
                self._on_event(ScheduleEvent(assignment, "finished", outcome or "unclassified", queue_ms,
                                             round((time.perf_counter() - started) * 1000, 2)))
                return True
        except asyncio.CancelledError:
            self._aborted = True
            self._on_event(ScheduleEvent(
                assignment, "cancelled", "cancelled",
                queue_ms if started is not None else round((time.perf_counter() - queued) * 1000, 2),
                round((time.perf_counter() - started) * 1000, 2) if started is not None else 0,
            ))
            raise
        except Exception:
            self._aborted = True
            self._on_event(ScheduleEvent(
                assignment, "failed", "handler_error", queue_ms,
                round((time.perf_counter() - started) * 1000, 2) if started is not None else 0,
            ))
            raise

    async def run_round(
        self,
        assignments: Iterable[TurnAssignment],
        *,
        should_stop: Callable[[], bool],
    ) -> None:
        assignments = list(assignments)
        ids = [item.agent_id for item in assignments]
        if len(ids) != len(set(ids)) or not set(ids) <= self.workers.keys():
            raise ValueError("a round needs distinct, registered agents")

        await settle_tasks(self._dispatch(item, should_stop) for item in assignments)

    async def run_independent(
        self,
        *,
        ticks: int,
        should_stop: Callable[[], bool],
        eligible: Callable[[str, int], bool] = lambda _agent, _tick: True,
        on_progress: Callable[[dict[str, int]], None] = lambda _positions: None,
    ) -> dict[str, int]:
        """One loop per agent. A slow peer creates no barrier between ticks.

        The semaphore covers a turn, not the whole lifetime of an agent.
        Cooperative stop is checked again after admission to a slot.
        """
        if ticks < 1:
            raise ValueError("ticks must be positive")
        positions = dict.fromkeys(self.workers, 0)

        async def run_agent(agent_id: str) -> None:
            for tick in range(1, ticks + 1):
                if self._aborted or should_stop():
                    return
                assignment = TurnAssignment(agent_id, tick)
                if eligible(agent_id, tick):
                    if not await self._dispatch(assignment, should_stop):
                        return
                else:
                    self._on_event(ScheduleEvent(assignment, "skipped", "speak_policy"))
                positions[agent_id] = tick
                on_progress(dict(positions))
                # Even an immediately completed/mock turn yields to peers.
                await asyncio.sleep(0)

        await settle_tasks(run_agent(agent_id) for agent_id in self.workers)
        return positions
