"""Durable agent activations, addressed inboxes and waits for one service."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from swarm_lab.harness.activations import (
    Activation as Activation,
    BoardMessage as BoardMessage,
    MessageDraft as MessageDraft,
    OwnershipLost as OwnershipLost,
    SignalWake as SignalWake,
    State as State,
    TransitionState as TransitionState,
    TurnCommit as TurnCommit,
    Wait as Wait,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS durable_agents (
    run_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('ready', 'running', 'waiting', 'finished', 'interrupted')),
    checkpoint TEXT NOT NULL,
    cursor INTEGER NOT NULL DEFAULT 0,
    fence INTEGER NOT NULL DEFAULT 0,
    ready_at REAL NOT NULL,
    lease_until REAL,
    wake_at REAL,
    wake_messages INTEGER NOT NULL DEFAULT 1,
    wake_topic TEXT,
    PRIMARY KEY(run_id, agent_id)
);
CREATE INDEX IF NOT EXISTS durable_ready
    ON durable_agents(run_id, ready_at, agent_id) WHERE state = 'ready';
CREATE INDEX IF NOT EXISTS durable_timers
    ON durable_agents(run_id, wake_at) WHERE state = 'waiting' AND wake_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS durable_leases
    ON durable_agents(run_id, lease_until) WHERE state = 'running';
CREATE INDEX IF NOT EXISTS durable_pending
    ON durable_agents(run_id) WHERE state IN ('ready', 'running', 'waiting');
CREATE INDEX IF NOT EXISTS durable_unsettled
    ON durable_agents(run_id) WHERE state IN ('running', 'interrupted');
CREATE TABLE IF NOT EXISTS durable_unstarted (
    run_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    fence INTEGER NOT NULL,
    PRIMARY KEY(run_id, agent_id),
    FOREIGN KEY(run_id, agent_id) REFERENCES durable_agents(run_id, agent_id)
);
CREATE TABLE IF NOT EXISTS durable_messages (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    sender TEXT,
    recipient TEXT NOT NULL,
    topic TEXT NOT NULL,
    text TEXT NOT NULL,
    UNIQUE(run_id, event_id),
    FOREIGN KEY(run_id, recipient) REFERENCES durable_agents(run_id, agent_id)
);
CREATE INDEX IF NOT EXISTS durable_inbox
    ON durable_messages(run_id, recipient, sequence);
CREATE INDEX IF NOT EXISTS durable_topic_inbox
    ON durable_messages(run_id, recipient, topic, sequence);
CREATE TABLE IF NOT EXISTS durable_signals (
    run_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY(run_id, topic)
);
CREATE TABLE IF NOT EXISTS durable_signal_waits (
    run_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    after_revision INTEGER NOT NULL,
    woken_revision INTEGER,
    PRIMARY KEY(run_id, agent_id),
    FOREIGN KEY(run_id, agent_id) REFERENCES durable_agents(run_id, agent_id)
);
CREATE INDEX IF NOT EXISTS durable_waits_by_topic ON durable_signal_waits(run_id, topic, after_revision);
CREATE TABLE IF NOT EXISTS durable_transitions (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    fence INTEGER NOT NULL,
    at REAL NOT NULL,
    state TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS durable_run_history ON durable_transitions(run_id, sequence);
CREATE TABLE IF NOT EXISTS durable_run_checkpoints (
    run_id TEXT PRIMARY KEY,
    transition INTEGER NOT NULL,
    phase TEXT NOT NULL,
    payload TEXT NOT NULL
);
"""


class ActivationStore:
    """An ownership fence protects commits. An expired owner requires reconciliation.

    SQLite serializes claims, inbox publication, timer expiry and commits. The
    worker performs model and tool calls after the claim transaction releases.
    """

    def __init__(
        self, path: str | Path, *, clock: Callable[[], float] = time.time, read_only: bool = False,
    ) -> None:
        path = Path(path)
        self._clock = clock
        if not read_only:
            path.parent.mkdir(parents=True, exist_ok=True)
        location = path.resolve().as_uri() + "?mode=ro" if read_only else str(path)
        self._db = sqlite3.connect(location, isolation_level=None, uri=read_only)
        self._db.row_factory = sqlite3.Row
        if not read_only:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def _transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield self._db
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def enroll(
        self,
        run_id: str,
        agents: Mapping[str, dict[str, Any]],
        *,
        ready: bool = True,
        finished: Collection[str] = (),
    ) -> None:
        """Register the initial state once. Retry preserves existing checkpoints."""
        if not run_id or not all(agents):
            raise ValueError("Run and agent identities must be nonempty")
        completed = frozenset(finished)
        if not completed.issubset(agents):
            raise ValueError("Finished identities must be enrolled in this run")
        initial_state = "ready" if ready else "waiting"
        with self._transaction() as db:
            now = self._clock()
            db.executemany(
                """
                INSERT INTO durable_agents(run_id, agent_id, state, checkpoint, ready_at)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT(run_id, agent_id) DO NOTHING
                """,
                ((run_id, agent_id, "finished" if agent_id in completed else initial_state, _payload(checkpoint), now)
                 for agent_id, checkpoint in agents.items()),
            )

    def claim_ready(
        self, run_id: str, *, limit: int, lease_seconds: float, inbox_limit: int = 16,
        defer_start: bool = False, exclude: Collection[str] = (),
    ) -> list[Activation]:
        if limit < 1 or inbox_limit < 1 or not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Claim limits and lease duration must be positive")
        with self._transaction() as db:
            now = self._clock()
            self._interrupt_expired(db, run_id, now)
            timers = db.execute(
                """
                UPDATE durable_agents SET state = 'ready', ready_at = wake_at
                WHERE run_id = ? AND state = 'waiting' AND wake_at <= ?
                RETURNING agent_id, fence
                """, (run_id, now),
            ).fetchall()
            for row in timers:
                self._transition(db, run_id, row["agent_id"], row["fence"], now, "woken", "timer")
            # Filter before LIMIT so deferred agents never hold slots or obscure ready peers.
            predicate = "AND a.agent_id NOT IN (SELECT value FROM json_each(?))" if exclude else ""
            params = (run_id, json.dumps(list(exclude)), limit) if exclude else (run_id, limit)
            rows = db.execute(
                f"""
                SELECT a.agent_id, a.fence, a.checkpoint, a.cursor, a.ready_at,
                    w.topic, w.after_revision, w.woken_revision
                FROM durable_agents a LEFT JOIN durable_signal_waits w USING(run_id, agent_id)
                WHERE a.run_id = ? AND a.state = 'ready' {predicate} ORDER BY a.ready_at, a.agent_id LIMIT ?
                """, params,
            ).fetchall()
            activations = []
            for row in rows:
                agent_id, fence, cursor = row["agent_id"], row["fence"] + 1, row["cursor"]
                db.execute(
                    """
                    UPDATE durable_agents SET state = 'running', fence = ?, lease_until = ?,
                        wake_at = NULL, wake_topic = NULL
                    WHERE run_id = ? AND agent_id = ?
                    """, (fence, now + lease_seconds, run_id, agent_id),
                )
                if defer_start:
                    db.execute("INSERT INTO durable_unstarted VALUES (?, ?, ?)", (run_id, agent_id, fence))
                self._transition(db, run_id, agent_id, fence, now, "reserved" if defer_start else "running", "claimed")
                messages = db.execute(
                    """
                    SELECT sequence, sender, topic, text FROM durable_messages
                    WHERE run_id = ? AND recipient = ? AND sequence > ?
                    ORDER BY sequence LIMIT ?
                    """, (run_id, agent_id, cursor, inbox_limit + 1),
                ).fetchall()
                wake = SignalWake(row["topic"], row["after_revision"], row["woken_revision"]) if row["topic"] else None
                activations.append(Activation(
                    run_id, agent_id, fence, cursor, json.loads(row["checkpoint"]),
                    tuple(BoardMessage(**message) for message in messages[:inbox_limit]),
                    len(messages) > inbox_limit,
                    round(max(0.0, now - row["ready_at"]) * 1000, 2),
                    wake,
                ))
            return activations

    def begin(self, activation: Activation) -> None:
        """Fence a deferred claim before the worker can run any study logic."""
        with self._transaction() as db:
            now = self._clock()
            self._require_owner(db, activation, now)
            identity = (activation.run_id, activation.agent_id, activation.fence)
            result = db.execute("DELETE FROM durable_unstarted WHERE run_id = ? AND agent_id = ? AND fence = ?", identity)
            if result.rowcount != 1:
                raise OwnershipLost(f"No deferred claim for {activation.agent_id}")
            self._transition(db, *identity, now, "running", "began")

    def requeue_unstarted(self, run_id: str) -> None:
        """Release reservations only after the caller has acquired the study's process lock."""
        with self._transaction() as db:
            self._release_unstarted(db, run_id, self._clock(), expired_only=False)

    def _release_unstarted(self, db, run_id: str, now: float, *, expired_only: bool) -> None:
        expired = "AND lease_until <= ?" if expired_only else ""
        rows = db.execute(
            f"""
            UPDATE durable_agents SET state = 'ready', lease_until = NULL
            WHERE run_id = ? AND state = 'running' {expired} AND (agent_id, fence) IN (
                SELECT agent_id, fence FROM durable_unstarted WHERE run_id = ?
            ) RETURNING agent_id, fence
            """, (run_id, now, run_id) if expired_only else (run_id, run_id),
        ).fetchall()
        for row in rows:
            identity = (run_id, row["agent_id"], row["fence"])
            db.execute("DELETE FROM durable_unstarted WHERE run_id = ? AND agent_id = ? AND fence = ?", identity)
            self._transition(db, *identity, now, "released", "undispatched")

    @staticmethod
    def _head(db: sqlite3.Connection, run_id: str) -> int:
        return db.execute(
            """
            SELECT COALESCE(MAX(sequence), 0) FROM durable_transitions
            WHERE run_id = ? AND state NOT IN ('reserved', 'released', 'woken')
            """, (run_id,),
        ).fetchone()[0]

    @staticmethod
    def _unsettled(db: sqlite3.Connection, run_id: str, *, allow_unstarted: bool = False) -> bool:
        if allow_unstarted and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'durable_unstarted'",
        ).fetchone():
            return db.execute(
                """
                SELECT 1 FROM durable_agents a WHERE a.run_id = ? AND (
                    a.state = 'interrupted' OR (a.state = 'running' AND NOT EXISTS (
                        SELECT 1 FROM durable_unstarted r WHERE r.run_id = a.run_id
                        AND r.agent_id = a.agent_id AND r.fence = a.fence
                    ))
                ) LIMIT 1
                """, (run_id,),
            ).fetchone() is not None
        return db.execute(
            """
            SELECT 1 FROM durable_agents WHERE run_id = ? AND state IN ('running', 'interrupted') LIMIT 1
            """, (run_id,),
        ).fetchone() is not None

    def quiescent(self, run_id: str) -> bool:
        return not self._unsettled(self._db, run_id)

    def seal_checkpoint(self, run_id: str, phase: str, payload: dict[str, Any]) -> bool:
        """Attach run-level state to exactly the current settled activation head."""
        with self._transaction() as db:
            if self._unsettled(db, run_id):
                return False
            db.execute(
                """
                INSERT INTO durable_run_checkpoints(run_id, transition, phase, payload) VALUES (?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    transition = excluded.transition, phase = excluded.phase, payload = excluded.payload
                """, (run_id, self._head(db, run_id), phase, _payload(payload)),
            )
            return True

    def sealed_checkpoint(
        self, run_id: str, phase: str, *, allow_unstarted: bool = False,
    ) -> dict[str, Any] | None:
        with self._transaction(write=False) as db:
            row = db.execute(
                "SELECT transition, phase, payload FROM durable_run_checkpoints WHERE run_id = ?", (run_id,),
            ).fetchone()
            if row is None or row["phase"] != phase or self._unsettled(db, run_id, allow_unstarted=allow_unstarted):
                return None
            if row["transition"] != self._head(db, run_id):
                return None
            return json.loads(row["payload"])

    @staticmethod
    def _begun(db: sqlite3.Connection, run_id: str) -> list[sqlite3.Row]:
        return db.execute(
            """
            SELECT a.agent_id, a.fence, a.state FROM durable_agents a
            WHERE a.run_id = ? AND a.state IN ('running', 'interrupted') AND NOT EXISTS (
                SELECT 1 FROM durable_unstarted r WHERE r.run_id = a.run_id
                AND r.agent_id = a.agent_id AND r.fence = a.fence
            ) LIMIT 2
            """, (run_id,),
        ).fetchall()

    def seal_active_turn(
        self, activation: Activation, phase: str, snapshot: Callable[[], dict[str, Any]],
    ) -> bool:
        """Seal a cursor only when this is the sole begun activation."""
        identity = (activation.agent_id, activation.fence, "running")
        with self._transaction() as db:
            self._require_owner(db, activation, self._clock())
            if [tuple(row) for row in self._begun(db, activation.run_id)] != [identity]:
                return False
            payload = snapshot()
            payload["owner"] = {"agent_id": activation.agent_id, "fence": activation.fence}
            db.execute(
                """
                INSERT INTO durable_run_checkpoints(run_id, transition, phase, payload) VALUES (?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    transition = excluded.transition, phase = excluded.phase, payload = excluded.payload
                """, (activation.run_id, self._head(db, activation.run_id), phase, _payload(payload)),
            )
            return True

    def invalidate_active_turn(self, activation: Activation, phase: str) -> None:
        """Remove the crash-safe point before an external effect can begin."""
        with self._transaction() as db:
            self._require_owner(db, activation, self._clock())
            db.execute("DELETE FROM durable_run_checkpoints WHERE run_id = ? AND phase = ?", (activation.run_id, phase))

    def _active_checkpoint(self, db: sqlite3.Connection, run_id: str, phase: str) -> dict[str, Any] | None:
        row = db.execute(
            "SELECT transition, payload FROM durable_run_checkpoints WHERE run_id = ? AND phase = ?", (run_id, phase),
        ).fetchone()
        if row is None or row["transition"] != self._head(db, run_id):
            return None
        payload = json.loads(row["payload"])
        owner = payload["owner"]
        begun = [tuple(item) for item in self._begun(db, run_id)]
        if begun and begun != [(owner["agent_id"], owner["fence"], "running")]:
            return None
        current = db.execute(
            "SELECT state, fence FROM durable_agents WHERE run_id = ? AND agent_id = ?", (run_id, owner["agent_id"]),
        ).fetchone()
        if current is None or current["state"] not in {"ready", "running"} or current["fence"] < owner["fence"]:
            return None
        return payload

    def active_checkpoint(self, run_id: str, phase: str) -> dict[str, Any] | None:
        with self._transaction(write=False) as db:
            return self._active_checkpoint(db, run_id, phase)

    def requeue_active_turn(self, run_id: str, phase: str) -> None:
        """Preserve a verified cursor and make its owner the first recovery claim."""
        with self._transaction() as db:
            checkpoint = self._active_checkpoint(db, run_id, phase)
            if checkpoint is None:
                raise OwnershipLost("The saved turn no longer matches its activation")
            now = self._clock()
            agent_id = checkpoint["owner"]["agent_id"]
            row = db.execute(
                """
                UPDATE durable_agents SET state = 'ready', lease_until = NULL,
                    ready_at = COALESCE((SELECT MIN(ready_at) FROM durable_agents WHERE run_id = ? AND state = 'ready'), ?) - 1
                WHERE run_id = ? AND agent_id = ? RETURNING fence
                """, (run_id, now, run_id, agent_id),
            ).fetchone()
            db.execute("DELETE FROM durable_unstarted WHERE run_id = ? AND agent_id = ?", (run_id, agent_id))
            self._transition(db, run_id, agent_id, row["fence"], now, "released", "resume_cursor")

    def renew(self, activation: Activation, lease_seconds: float) -> None:
        if not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Lease duration must be positive")
        with self._transaction() as db:
            now = self._clock()
            result = db.execute(
                """
                UPDATE durable_agents SET lease_until = MAX(lease_until, ?)
                WHERE run_id = ? AND agent_id = ? AND fence = ? AND state = 'running' AND lease_until > ?
                """,
                (now + lease_seconds, activation.run_id, activation.agent_id, activation.fence, now),
            )
            if result.rowcount != 1:
                raise OwnershipLost(f"Activation expired for {activation.agent_id}")

    def post(self, run_id: str, event_id: str, message: MessageDraft) -> int:
        """Publish host input once for an idempotency key in this run."""
        if not event_id:
            raise ValueError("A host message needs a stable event id")
        with self._transaction() as db:
            return self._post(db, run_id, f"host:{event_id}", None, message, self._clock())

    def signal(self, run_id: str, topic: str, revision: int) -> int:
        """Publish a monotonic topic revision and wake its eligible subscribers."""
        if not run_id or not topic or type(revision) is not int or not 0 < revision < 2**63:
            raise ValueError("A signal needs a run, topic and positive revision")
        with self._transaction() as db:
            latest = db.execute("""
                INSERT INTO durable_signals VALUES (?, ?, ?)
                ON CONFLICT(run_id, topic) DO UPDATE SET revision = excluded.revision
                WHERE excluded.revision > durable_signals.revision RETURNING revision
                """, (run_id, topic, revision)).fetchone()
            if latest is None:
                return 0
            now = self._clock()
            ready = db.execute("""
                UPDATE durable_agents SET state = 'ready', ready_at = ?
                WHERE run_id = ? AND state = 'waiting' AND (wake_at IS NULL OR wake_at > ?)
                    AND agent_id IN (SELECT agent_id FROM durable_signal_waits
                        WHERE run_id = ? AND topic = ? AND after_revision < ?)
                RETURNING agent_id, fence
                """, (now, run_id, now, run_id, topic, revision)).fetchall()
            for row in ready:
                db.execute("UPDATE durable_signal_waits SET woken_revision = ? WHERE run_id = ? AND agent_id = ?",
                           (revision, run_id, row["agent_id"]))
                self._transition(db, run_id, row["agent_id"], row["fence"], now, "woken", "signal")
            return len(ready)

    def settle(self, activation: Activation, commit: TurnCommit) -> State:
        cursor = activation.cursor if commit.consumed_through is None else commit.consumed_through
        if cursor != activation.cursor and not any(item.sequence == cursor for item in activation.inbox):
            raise ValueError("Cannot acknowledge a message outside the claimed inbox")
        with self._transaction() as db:
            now = self._clock()
            self._require_owner(db, activation, now)
            if db.execute(
                "SELECT 1 FROM durable_unstarted WHERE run_id = ? AND agent_id = ? AND fence = ?",
                (activation.run_id, activation.agent_id, activation.fence),
            ).fetchone():
                raise OwnershipLost(f"Activation did not begin for {activation.agent_id}")
            for index, message in enumerate(commit.messages):
                event_id = _payload([activation.agent_id, activation.fence, index])
                self._post(db, activation.run_id, f"agent:{event_id}", activation.agent_id, message, now)

            wait = commit.wait
            state: State = "finished" if commit.finished else "ready"
            identity = (activation.run_id, activation.agent_id)
            db.execute("DELETE FROM durable_signal_waits WHERE run_id = ? AND agent_id = ?", identity)
            if wait is not None:
                due = wait.deadline is not None and wait.deadline <= now
                unread = wait.messages and self._has_unread(db, activation, cursor, wait.topic)
                woken_revision = None
                if wait.signal_after is not None:
                    latest = db.execute("""
                        SELECT revision FROM durable_signals WHERE run_id = ? AND topic = ? AND revision > ?
                        """, (activation.run_id, wait.topic, wait.signal_after)).fetchone()
                    woken_revision = latest["revision"] if latest and not due else None
                    db.execute("INSERT INTO durable_signal_waits VALUES (?, ?, ?, ?, ?)",
                               (*identity, wait.topic, wait.signal_after, woken_revision))
                if not due and not unread and woken_revision is None:
                    state = "waiting"
            db.execute(
                """
                UPDATE durable_agents SET checkpoint = ?, cursor = ?, state = ?, ready_at = ?,
                    lease_until = NULL, wake_at = ?, wake_messages = ?, wake_topic = ?
                WHERE run_id = ? AND agent_id = ?
                """,
                (_payload(commit.checkpoint), cursor, state, now,
                 wait.deadline if state == "waiting" else None,
                 int(wait.messages) if wait is not None else 1,
                 wait.topic if state == "waiting" else None,
                 activation.run_id, activation.agent_id),
            )
            self._transition(db, activation.run_id, activation.agent_id, activation.fence, now, state, commit.outcome)
            return state

    def interrupt(self, activation: Activation, *, detail: str) -> None:
        """Hold an abandoned activation for an explicit reconciliation decision."""
        with self._transaction() as db:
            now = self._clock()
            self._require_owner(db, activation, now)
            db.execute(
                "DELETE FROM durable_unstarted WHERE run_id = ? AND agent_id = ? AND fence = ?",
                (activation.run_id, activation.agent_id, activation.fence),
            )
            db.execute(
                """
                UPDATE durable_agents SET state = 'interrupted', lease_until = NULL
                WHERE run_id = ? AND agent_id = ?
                """, (activation.run_id, activation.agent_id),
            )
            self._transition(db, activation.run_id, activation.agent_id, activation.fence, now, "interrupted", detail)

    def reconcile(
        self, run_id: str, agent_id: str, fence: int, *,
        checkpoint: dict[str, Any], finished: bool, evidence: str,
    ) -> None:
        """Host-only decision after checking the previous owner's external effects."""
        if not evidence.strip():
            raise ValueError("Reconciliation requires evidence")
        state = "finished" if finished else "ready"
        with self._transaction() as db:
            now = self._clock()
            result = db.execute(
                """
                UPDATE durable_agents SET state = ?, checkpoint = ?, ready_at = ?
                WHERE run_id = ? AND agent_id = ? AND state = 'interrupted' AND fence = ?
                """, (state, _payload(checkpoint), now, run_id, agent_id, fence),
            )
            if result.rowcount != 1:
                raise OwnershipLost(f"No matching interrupted activation for {agent_id}")
            self._transition(db, run_id, agent_id, fence, now, state, f"reconciled: {evidence[:500]}")

    def status(self, run_id: str) -> dict[str, int]:
        rows = self._db.execute(
            "SELECT state, COUNT(*) FROM durable_agents WHERE run_id = ? GROUP BY state", (run_id,),
        )
        return dict(rows)

    def has_unfinished(self, run_id: str) -> bool:
        row = self._db.execute(
            """
            SELECT 1 FROM durable_agents
            WHERE run_id = ? AND state IN ('ready', 'running', 'waiting') LIMIT 1
            """, (run_id,),
        ).fetchone()
        return row is not None

    def agent_status(self, run_id: str, agent_id: str) -> dict[str, Any]:
        """Host-side inspection of one identity and its private checkpoint."""
        row = self._db.execute(
            """
            SELECT state, checkpoint, cursor, fence, wake_at, lease_until FROM durable_agents
            WHERE run_id = ? AND agent_id = ?
            """, (run_id, agent_id),
        ).fetchone()
        if row is None:
            raise KeyError(agent_id)
        return {**dict(row), "checkpoint": json.loads(row["checkpoint"])}

    def next_wakeup(self, run_id: str) -> float | None:
        """The next timer or lease expiry. Host inputs can wake work sooner."""
        row = self._db.execute(
            """
            SELECT MIN(due) FROM (
                SELECT MIN(wake_at) AS due FROM durable_agents
                WHERE run_id = ? AND state = 'waiting' AND wake_at IS NOT NULL
                UNION ALL
                SELECT MIN(lease_until) AS due FROM durable_agents
                WHERE run_id = ? AND state = 'running'
            )
            """, (run_id, run_id),
        ).fetchone()
        return row[0]

    def wakeup_delay(self, run_id: str) -> float | None:
        deadline = self.next_wakeup(run_id)
        return None if deadline is None else max(0.0, deadline - self._clock())

    def history(self, run_id: str, *, after: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("History limit must be positive")
        return [dict(row) for row in self._db.execute(
            """
            SELECT sequence, agent_id, fence, at, state, detail FROM durable_transitions
            WHERE run_id = ? AND sequence > ? ORDER BY sequence LIMIT ?
            """, (run_id, after, limit),
        )]

    @staticmethod
    def _transition(db, run_id: str, agent_id: str, fence: int, now: float, state: TransitionState, detail: str) -> None:
        db.execute(
            """
            INSERT INTO durable_transitions(run_id, agent_id, fence, at, state, detail)
            VALUES (?, ?, ?, ?, ?, ?)
            """, (run_id, agent_id, fence, now, state, detail),
        )

    def _interrupt_expired(self, db, run_id: str, now: float) -> None:
        self._release_unstarted(db, run_id, now, expired_only=True)
        rows = db.execute(
            """
            UPDATE durable_agents SET state = 'interrupted', lease_until = NULL
            WHERE run_id = ? AND state = 'running' AND lease_until <= ?
            RETURNING agent_id, fence
            """, (run_id, now),
        ).fetchall()
        for row in rows:
            self._transition(db, run_id, row["agent_id"], row["fence"], now, "interrupted", "lease_expired")

    @staticmethod
    def _require_owner(db, activation: Activation, now: float) -> None:
        row = db.execute(
            """
            SELECT 1 FROM durable_agents
            WHERE run_id = ? AND agent_id = ? AND fence = ? AND state = 'running' AND lease_until > ?
            """, (activation.run_id, activation.agent_id, activation.fence, now),
        ).fetchone()
        if row is None:
            raise OwnershipLost(f"Activation expired for {activation.agent_id}")

    @staticmethod
    def _has_unread(db, activation: Activation, cursor: int, topic: str | None) -> bool:
        query = "SELECT 1 FROM durable_messages WHERE run_id = ? AND recipient = ? AND sequence > ?"
        args = [activation.run_id, activation.agent_id, cursor]
        if topic is not None:
            query += " AND topic = ?"
            args.append(topic)
        return db.execute(query + " LIMIT 1", args).fetchone() is not None

    def _post(self, db, run_id: str, event_id: str, sender: str | None, message: MessageDraft, now: float) -> int:
        if not message.recipient or not message.topic or not message.text:
            raise ValueError("A board message needs a recipient, topic, and text")
        previous = db.execute(
            "SELECT sequence, sender, recipient, topic, text FROM durable_messages WHERE run_id = ? AND event_id = ?",
            (run_id, event_id),
        ).fetchone()
        data = (sender, message.recipient, message.topic, message.text)
        if previous is not None:
            if tuple(previous)[1:] != data:
                raise ValueError("This board event id already has different content")
            return previous["sequence"]
        row = db.execute(
            "SELECT state FROM durable_agents WHERE run_id = ? AND agent_id = ?",
            (run_id, message.recipient),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown recipient in run: {message.recipient}")
        sequence = db.execute(
            "INSERT INTO durable_messages(run_id, event_id, sender, recipient, topic, text) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, event_id, *data),
        ).lastrowid
        woken = db.execute(
            """
            UPDATE durable_agents SET state = 'ready', ready_at = ?
            WHERE run_id = ? AND agent_id = ? AND state = 'waiting' AND wake_messages = 1
                AND (wake_topic IS NULL OR wake_topic = ?)
            RETURNING fence
            """, (now, run_id, message.recipient, message.topic),
        ).fetchone()
        if woken is not None:
            self._transition(db, run_id, message.recipient, woken["fence"], now, "ready", "message")
        return sequence


def _payload(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
