from __future__ import annotations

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
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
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
                CREATE TABLE IF NOT EXISTS local_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    round INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    detail TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def record_memory(self, note: str, *, round_index: int) -> None:
        cleaned = " ".join(note.split())
        if not cleaned:
            return
        with self._lock:
            self._conn.execute(
                "INSERT INTO memory_log (ts, round, note) VALUES (?, ?, ?)",
                (utc_now(), round_index, cleaned),
            )
            self._conn.commit()

    def record_note(self, path: str, *, round_index: int, size: int) -> None:
        with self._lock:
            self._conn.execute(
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
            self._conn.commit()

    def record_event(self, kind: str, detail: str, *, round_index: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO local_log (ts, round, kind, detail) VALUES (?, ?, ?, ?)",
                (utc_now(), round_index, kind, detail[:500]),
            )
            self._conn.commit()

    def recent_memory(self, limit: int = 12) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT note FROM memory_log ORDER BY id DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        return [str(row["note"]) for row in reversed(rows)]

    def list_notes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT path, updated_at, round, bytes FROM notes ORDER BY path"
            ).fetchall()
        return [dict(row) for row in rows]
