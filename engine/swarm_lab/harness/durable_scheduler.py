"""Run ready agent activations without keeping a task per sleeping agent."""

from __future__ import annotations

import asyncio
import math
from collections import Counter
from collections.abc import Awaitable, Callable, Collection

from swarm_lab.harness.activations import Activation, ActivationQueue, MessageDraft, OwnershipLost, TurnCommit

ActivationHandler = Callable[[Activation], Awaitable[TurnCommit]]


class DurableScheduler:
    """Pool capacity is local to one scheduler invocation."""

    def __init__(
        self, store: ActivationQueue, handler: ActivationHandler, *,
        concurrency: int, lease_seconds: float = 30, inbox_limit: int = 16,
        external_work_interval: float | None = None,
        on_settled: Callable[[Activation, TurnCommit], None] = lambda _activation, _commit: None,
        fail_fast: bool = False,
        defer_start: bool = False,
        deferred_agents: Callable[[], Collection[str]] | None = None,
    ) -> None:
        if concurrency < 1 or inbox_limit < 1 or not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Capacity, inbox and lease limits must be positive")
        if external_work_interval is not None and (not math.isfinite(external_work_interval) or external_work_interval <= 0):
            raise ValueError("External work interval must be finite and positive")
        self.store = store
        self.handler = handler
        self.concurrency = concurrency
        self.lease_seconds = lease_seconds
        self.inbox_limit = inbox_limit
        self.external_work_interval = external_work_interval
        self.on_settled = on_settled
        self.fail_fast = fail_fast
        self.defer_start = defer_start
        self.deferred_agents = deferred_agents
        self._serving: dict[str, asyncio.Event] = {}

    def post(self, run_id: str, event_id: str, message: MessageDraft) -> int:
        """Commit host input before waking the in-process service loop."""
        sequence = self.store.post(run_id, event_id, message)
        self.notify(run_id)
        return sequence

    def signal(self, run_id: str, topic: str, revision: int) -> int:
        woken = self.store.signal(run_id, topic, revision)
        if woken:
            self.notify(run_id)
        return woken

    def notify(self, run_id: str) -> None:
        """On the serving loop, hint that another producer has committed ready work."""
        if wake := self._serving.get(run_id):
            wake.set()

    async def drain(
        self, run_id: str, *, max_activations: int, should_stop: Callable[[], bool] = lambda: False,
    ) -> dict[str, int]:
        """Fill released slots while ready work exists. Return when idle or capped."""
        return await self._start(run_id, max_activations=max_activations, wait_for_work=False, should_stop=should_stop)

    async def serve(
        self, run_id: str, *, max_activations: int, should_stop: Callable[[], bool] = lambda: False,
        stop_event: asyncio.Event | None = None,
    ) -> dict[str, int]:
        """Wait for host messages and deadlines while the run has unfinished work."""
        return await self._start(
            run_id, max_activations=max_activations, wait_for_work=True, should_stop=should_stop, stop_event=stop_event,
        )

    async def _start(
        self, run_id: str, *, max_activations: int, wait_for_work: bool, should_stop: Callable[[], bool],
        stop_event: asyncio.Event | None = None,
    ) -> dict[str, int]:
        if run_id in self._serving:
            raise RuntimeError("A scheduler is already serving this run")
        wake = self._serving[run_id] = asyncio.Event()
        try:
            return await self._run(
                run_id, max_activations=max_activations, wake=wake if wait_for_work else None, should_stop=should_stop,
                stop_event=stop_event,
            )
        finally:
            del self._serving[run_id]

    async def _run(
        self, run_id: str, *, max_activations: int, wake: asyncio.Event | None = None,
        should_stop: Callable[[], bool], stop_event: asyncio.Event | None,
    ) -> dict[str, int]:
        if max_activations < 1:
            raise ValueError("Activation limit must be positive")
        remaining = max_activations
        counts: Counter[str] = Counter()
        tasks: set[asyncio.Task[str]] = set()
        stop_listener = asyncio.create_task(stop_event.wait()) if stop_event is not None else None
        try:
            while True:
                if wake is not None:
                    wake.clear()
                stopping = should_stop() or (stop_event is not None and stop_event.is_set())
                limit = 0 if stopping else min(remaining, self.concurrency - len(tasks))
                if limit:
                    for activation in self.store.claim_ready(
                        run_id, limit=limit, lease_seconds=self.lease_seconds, inbox_limit=self.inbox_limit,
                        defer_start=self.defer_start,
                        **({"exclude": self.deferred_agents()} if self.deferred_agents else {}),
                    ):
                        tasks.add(asyncio.create_task(self._execute(activation)))
                        remaining -= 1
                listen = not stopping and wake is not None and remaining > 0 and len(tasks) < self.concurrency
                if not tasks and (not listen or not self.store.has_unfinished(run_id)):
                    return dict(counts)
                if listen:
                    delay = self.store.wakeup_delay(run_id)
                    if self.external_work_interval is not None:
                        delay = self.external_work_interval if delay is None else min(delay, self.external_work_interval)
                    signal = asyncio.create_task(wake.wait())
                    listeners = {signal, stop_listener} if stop_listener is not None else {signal}
                    try:
                        done, _ = await asyncio.wait(
                            tasks | listeners, timeout=delay,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                    finally:
                        signal.cancel()
                        await asyncio.gather(signal, return_exceptions=True)
                else:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done & tasks:
                    counts[task.result()] += 1
                    tasks.remove(task)
        finally:
            cleanup = tasks | {stop_listener} if stop_listener is not None else tasks
            for task in cleanup:
                task.cancel()
            await asyncio.gather(*cleanup, return_exceptions=True)

    async def _execute(self, activation: Activation) -> str:
        if self.defer_start:
            try:
                self.store.begin(activation)
            except OwnershipLost:
                if self.fail_fast:
                    raise
                return "ownership_lost"

        async def invoke() -> TurnCommit:
            return await self.handler(activation)

        work = asyncio.create_task(invoke())
        try:
            while not work.done():
                done, _ = await asyncio.wait([work], timeout=self.lease_seconds / 3)
                if not done:
                    self.store.renew(activation, self.lease_seconds)
            commit = work.result()
            state = self.store.settle(activation, commit)
        except OwnershipLost:
            if self.fail_fast:
                raise
            return "ownership_lost"
        except asyncio.CancelledError:
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            self._interrupt(activation, "worker_cancelled")
            raise
        except Exception as exc:
            self._interrupt(activation, f"handler_error:{type(exc).__name__}")
            if self.fail_fast:
                raise
            return "interrupted"
        else:
            self.on_settled(activation, commit)
            return state
        finally:
            if not work.done():
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)

    def _interrupt(self, activation: Activation, detail: str) -> None:
        try:
            self.store.interrupt(activation, detail=detail)
        except OwnershipLost:
            # The store records an expired owner when it next claims ready work.
            pass
