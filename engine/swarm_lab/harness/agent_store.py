from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentStore:
    """Small local database for one agent.

    Markdown files stay the readable memory and notes. This store indexes those
    files and keeps a short local log the agent can query without scanning the
    shared run log.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._initialized = False
        self._closed = False

    def release(self) -> None:
        """Release the connection while keeping the store available for the next turn."""
        with self._lock:
            self._disconnect_locked()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._disconnect_locked()

    def _disconnect_locked(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _connection_locked(self) -> sqlite3.Connection:
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed agent store")
        if self._conn is not None:
            return self._conn
        self.path.parent.mkdir(parents=True, exist_ok=True)
        initialize = not self._initialized or not self.path.exists()
        connection = sqlite3.connect(self.path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        try:
            if initialize:
                self._init_schema(connection)
                self._initialized = True
        except BaseException:
            connection.close()
            raise
        self._conn = connection
        return connection

    @staticmethod
    def _init_schema(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                round INTEGER NOT NULL,
                note TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
                path TEXT PRIMARY KEY,
                updated_at TEXT NOT NULL,
                round INTEGER NOT NULL,
                bytes INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS context_focus (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1), body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS current_plan (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                revision INTEGER NOT NULL,
                round INTEGER NOT NULL,
                body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS checkpoints (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                phase TEXT NOT NULL,
                tick INTEGER NOT NULL,
                state_json TEXT NOT NULL,
                UNIQUE (phase, tick)
            );
            CREATE TABLE IF NOT EXISTS local_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                round INTEGER NOT NULL,
                kind TEXT NOT NULL,
                detail TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS single_use (
                tool TEXT PRIMARY KEY,
                round INTEGER NOT NULL,
                state TEXT NOT NULL,
                receipt TEXT NOT NULL
            );
            """
        )

    def reserve_tool(self, tool: str, tick: int) -> bool:
        """Commit before dispatch. A crash cannot silently replenish a paid call."""
        with self._lock:
            conn = self._connection_locked()
            with conn:
                return conn.execute(
                    "INSERT OR IGNORE INTO single_use VALUES (?, ?, 'unconfirmed', '{}')", (tool, tick)
                ).rowcount == 1

    def finish_tool(self, tool: str, state: str, receipt: dict) -> None:
        with self._lock:
            conn = self._connection_locked()
            with conn:
                changed = conn.execute(
                    "UPDATE single_use SET state=?, receipt=? WHERE tool=? AND state='unconfirmed'",
                    (state, json.dumps(receipt), tool),
                )
                if not changed.rowcount:
                    raise ValueError("No open reservation for this tool")

    def tool_status(self, tool: str) -> tuple[str, dict] | None:
        with self._lock:
            row = self._connection_locked().execute(
                "SELECT state, receipt FROM single_use WHERE tool=?", (tool,)
            ).fetchone()
        return (row["state"], json.loads(row["receipt"])) if row else None

    def focus(self):
        with self._lock:
            row = self._connection_locked().execute("SELECT body FROM context_focus WHERE singleton=1").fetchone()
        return json.loads(row[0]) if row else None

    def set_focus(self, value):
        with self._lock:
            conn = self._connection_locked()
            with conn:
                conn.execute("INSERT OR REPLACE INTO context_focus VALUES (1, ?)", (json.dumps(value),))

    def plan(self) -> dict[str, Any]:
        with self._lock:
            row = self._connection_locked().execute(
                "SELECT revision, round, body FROM current_plan WHERE singleton=1"
            ).fetchone()
        if row is None:
            return {"revision": 0, "round": 0, "body": {}}
        return {"revision": row["revision"], "round": row["round"], "body": json.loads(row["body"])}

    def replace_plan(self, revision: int, tick: int, body: dict[str, Any]) -> bool:
        """Compare and swap one private plan. An empty body retires it without reusing its revision."""
        with self._lock:
            conn = self._connection_locked()
            with conn:
                conn.execute("INSERT OR IGNORE INTO current_plan VALUES (1, 0, 0, '{}')")
                cursor = conn.execute(
                    "UPDATE current_plan SET revision=revision+1, round=?, body=? WHERE revision=?",
                    (tick, json.dumps(body), revision),
                )
                return cursor.rowcount == 1

    def checkpoint(self, phase: str, tick: int, state: dict[str, Any]) -> None:
        """Commit the agent's private state after an assignment settles."""
        with self._lock:
            connection = self._connection_locked()
            with connection:
                connection.execute(
                    """
                    INSERT INTO checkpoints (phase, tick, state_json) VALUES (?, ?, ?)
                    ON CONFLICT(phase, tick) DO UPDATE SET state_json = excluded.state_json
                    """,
                    (phase, tick, json.dumps(state)),
                )

    def latest_checkpoint(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection_locked().execute(
                "SELECT phase, tick, state_json FROM checkpoints ORDER BY seq DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {"phase": row["phase"], "tick": row["tick"], **json.loads(row["state_json"])}

    def record_memory(self, note: str, *, round_index: int) -> None:
        cleaned = " ".join(note.split())
        if not cleaned:
            return
        with self._lock:
            connection = self._connection_locked()
            connection.execute(
                "INSERT INTO memory_log (ts, round, note) VALUES (?, ?, ?)",
                (utc_now(), round_index, cleaned),
            )
            connection.commit()

    def record_note(self, path: str, *, round_index: int, size: int) -> None:
        with self._lock:
            connection = self._connection_locked()
            connection.execute(
                """
                INSERT INTO notes (path, updated_at, round, bytes)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    round = excluded.round,
                    bytes = excluded.bytes
                """,
                (path, utc_now(), round_index, size),
            )
            connection.commit()

    def record_event(self, kind: str, detail: str, *, round_index: int) -> None:
        with self._lock:
            connection = self._connection_locked()
            connection.execute(
                "INSERT INTO local_log (ts, round, kind, detail) VALUES (?, ?, ?, ?)",
                (utc_now(), round_index, kind, detail[:500]),
            )
            connection.commit()

    def recent_memory(self, limit: int = 12) -> list[str]:
        with self._lock:
            rows = self._connection_locked().execute(
                "SELECT note FROM memory_log ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [str(row["note"]) for row in reversed(rows)]

    def list_notes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection_locked().execute(
                "SELECT path, updated_at, round, bytes FROM notes ORDER BY path"
            ).fetchall()
        return [dict(row) for row in rows]
