"""Activation and queue contracts shared by worker hosts and storage adapters."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

State = Literal["ready", "running", "waiting", "finished", "interrupted"]
TransitionState = State | Literal["reserved", "released", "woken"]


def local_study_clock(*, wall: Callable[[], float] = time.time,
                      elapsed: Callable[[], float] = time.monotonic) -> Callable[[], float]:
    """Keep epoch timestamps for persistence, measure intervals within one process lock.

    A new owner anchors again on startup. Never use this clock for competing hosts.
    """
    epoch, origin = wall(), elapsed()
    return lambda: epoch + (elapsed() - origin)


@dataclass(frozen=True)
class BoardMessage:
    sequence: int
    sender: str | None
    topic: str
    text: str


@dataclass(frozen=True)
class MessageDraft:
    recipient: str
    topic: str
    text: str


@dataclass(frozen=True)
class Wait:
    """Resume on a message or a newer signal, optionally with a deadline."""

    topic: str | None = None
    deadline: float | None = None
    messages: bool = True
    signal_after: int | None = None

    def __post_init__(self) -> None:
        if self.topic == "" or (self.deadline is not None and not math.isfinite(self.deadline)):
            raise ValueError("Invalid wait topic or deadline")
        if self.signal_after is not None:
            if self.messages or not self.topic or type(self.signal_after) is not int or not 0 <= self.signal_after < 2**63:
                raise ValueError("A signal wait needs a topic and a nonnegative revision")
        elif not self.messages and (self.topic is not None or self.deadline is None):
            raise ValueError("A timer-only wait needs a deadline and no topic")


@dataclass(frozen=True)
class SignalWake:
    topic: str
    after_revision: int
    revision: int | None


@dataclass(frozen=True)
class Activation:
    run_id: str
    agent_id: str
    fence: int
    cursor: int
    checkpoint: dict[str, Any]
    inbox: tuple[BoardMessage, ...]
    more_messages: bool
    queue_ms: float = 0
    signal_wake: SignalWake | None = None


@dataclass(frozen=True)
class TurnCommit:
    checkpoint: dict[str, Any]
    outcome: str
    consumed_through: int | None = None
    messages: tuple[MessageDraft, ...] = field(default_factory=tuple)
    wait: Wait | None = None
    finished: bool = False

    def __post_init__(self) -> None:
        if self.finished and self.wait is not None:
            raise ValueError("A finished agent cannot wait")
        if not self.outcome:
            raise ValueError("A turn needs an outcome")


class OwnershipLost(RuntimeError):
    """The caller no longer owns the activation and cannot commit."""


class ActivationQueue(Protocol):
    """Host-side queue. Mutations are atomic and checked against the activation fence."""

    def claim_ready(
        self, run_id: str, *, limit: int, lease_seconds: float, inbox_limit: int, defer_start: bool,
        exclude: Collection[str] = (),
    ) -> Sequence[Activation]: ...

    def begin(self, activation: Activation) -> None: ...

    def renew(self, activation: Activation, lease_seconds: float) -> None: ...

    def settle(self, activation: Activation, commit: TurnCommit) -> State: ...

    def interrupt(self, activation: Activation, *, detail: str) -> None: ...

    def post(self, run_id: str, event_id: str, message: MessageDraft) -> int: ...

    def signal(self, run_id: str, topic: str, revision: int) -> int: ...

    def has_unfinished(self, run_id: str) -> bool: ...

    def wakeup_delay(self, run_id: str) -> float | None: ...
