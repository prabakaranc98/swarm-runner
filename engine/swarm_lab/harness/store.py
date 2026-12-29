from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any

from swarm_lab.harness.types import (
    AgentState,
    BudgetSnapshot,
    CostEstimate,
    RunAnalysis,
    RunConfig,
    RunMetrics,
    RunRecord,
    RunStatus,
    SwarmEvent,
    SwarmMessage,
    TraceEntry,
)


class RunStore:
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
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    stop_reason TEXT,
                    metrics_json TEXT,
                    budget_json TEXT,
                    estimate_json TEXT,
                    error TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    analysis_json TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    agent_id TEXT,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    round INTEGER NOT NULL,
                    sender TEXT NOT NULL,
                    recipients_json TEXT NOT NULL,
                    text TEXT NOT NULL,
                    stance TEXT,
                    tokens INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    cost_usd REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_snapshots (
                    run_id TEXT NOT NULL,
                    round INTEGER NOT NULL,
                    agents_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, round)
                );
                CREATE TABLE IF NOT EXISTS traces (
                    run_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (run_id, seq)
                );
                CREATE TABLE IF NOT EXISTS teamwork_artifacts (
                    run_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS handoffs (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    round INTEGER NOT NULL,
                    from_agent TEXT NOT NULL,
                    to_agent TEXT,
                    path TEXT,
                    text TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS traces_run_kind ON traces (run_id, kind);
                CREATE INDEX IF NOT EXISTS messages_run_round ON messages (run_id, round);
                CREATE INDEX IF NOT EXISTS handoffs_run_round ON handoffs (run_id, round);
                """
            )
            self._ensure_column("runs", "notes", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column("runs", "analysis_json", "TEXT")
            self._conn.commit()

    def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        names = {row["name"] for row in rows}
        if column not in names:
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def create_run(self, record: RunRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO runs (
                    id, status, config_json, created_at, started_at, finished_at,
                    stop_reason, metrics_json, budget_json, estimate_json, error, notes,
                    analysis_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.status,
                    record.config.model_dump_json(),
                    record.created_at,
                    record.started_at,
                    record.finished_at,
                    record.stop_reason,
                    record.metrics.model_dump_json() if record.metrics else None,
                    record.budget.model_dump_json() if record.budget else None,
                    record.estimate.model_dump_json() if record.estimate else None,
                    record.error,
                    record.notes,
                    record.analysis.model_dump_json() if record.analysis else None,
                ),
            )
            self._conn.commit()

    def update_run(
        self,
        run_id: str,
        *,
        status: RunStatus | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
        stop_reason: str | None = None,
        metrics: RunMetrics | None = None,
        budget: BudgetSnapshot | None = None,
        error: str | None = None,
        notes: str | None = None,
        analysis: RunAnalysis | None = None,
        terminal_event: SwarmEvent | None = None,
    ) -> None:
        fields: list[str] = []
        values: list[Any] = []
        mapping = {
            "status": status,
            "started_at": started_at,
            "finished_at": finished_at,
            "stop_reason": stop_reason,
            "metrics_json": metrics.model_dump_json() if metrics else None,
            "budget_json": budget.model_dump_json() if budget else None,
            "error": error,
            "notes": notes,
            "analysis_json": analysis.model_dump_json() if analysis else None,
        }
        for column, value in mapping.items():
            if value is not None:
                fields.append(f"{column} = ?")
                values.append(value)
        if not fields:
            return
        values.append(run_id)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE runs SET {', '.join(fields)} WHERE id = ?",
                values,
            )
            if terminal_event is not None:
                self._insert_event(terminal_event)

    def get_run(self, run_id: str) -> RunRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_run(row)

    def list_runs(self, *, limit: int = 50) -> list[RunRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_run(row) for row in rows]

    def append_event(self, event: SwarmEvent) -> None:
        with self._lock, self._conn:
            self._insert_event(event)

    def _insert_event(self, event: SwarmEvent) -> None:
        self._conn.execute(
            """
            INSERT INTO events (run_id, seq, ts, kind, agent_id, payload_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                event.run_id,
                event.seq,
                event.ts,
                event.kind,
                event.agent_id,
                json.dumps(event.payload),
            ),
        )

    def next_seq(self, run_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS seq FROM events WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return int(row["seq"]) + 1

    def list_events(self, run_id: str, *, after: int = 0) -> list[SwarmEvent]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM events
                WHERE run_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (run_id, after),
            ).fetchall()
        return [
            SwarmEvent(
                seq=row["seq"],
                run_id=row["run_id"],
                ts=row["ts"],
                kind=row["kind"],
                agent_id=row["agent_id"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]

    def append_handoff(
        self,
        *,
        run_id: str,
        round_index: int,
        from_agent: str,
        to_agent: str | None,
        path: str | None,
        text: str,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO handoffs (id, run_id, round, from_agent, to_agent, path, text)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (uuid.uuid4().hex, run_id, round_index, from_agent, to_agent, path, text),
            )
            self._conn.commit()

    def list_handoffs(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM handoffs WHERE run_id = ? ORDER BY round ASC",
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def append_message(self, message: SwarmMessage) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO messages (
                    id, run_id, round, sender, recipients_json, text, stance,
                    tokens, latency_ms, cost_usd
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.run_id,
                    message.round,
                    message.sender,
                    json.dumps(message.recipients),
                    message.text,
                    message.stance,
                    message.tokens,
                    message.latency_ms,
                    message.cost_usd,
                ),
            )
            self._conn.commit()

    def list_messages(self, run_id: str) -> list[SwarmMessage]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE run_id = ? ORDER BY round ASC, sender ASC",
                (run_id,),
            ).fetchall()
        return [
            SwarmMessage(
                id=row["id"],
                run_id=row["run_id"],
                round=row["round"],
                sender=row["sender"],
                recipients=json.loads(row["recipients_json"]),
                text=row["text"],
                stance=row["stance"],
                tokens=row["tokens"],
                latency_ms=row["latency_ms"],
                cost_usd=row["cost_usd"],
            )
            for row in rows
        ]

    def save_snapshot(self, run_id: str, round_index: int, agents: list[AgentState]) -> None:
        payload = json.dumps([agent.model_dump() for agent in agents])
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO agent_snapshots (run_id, round, agents_json)
                VALUES (?, ?, ?)
                """,
                (run_id, round_index, payload),
            )
            self._conn.commit()

    def latest_snapshot(self, run_id: str) -> list[AgentState]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT agents_json FROM agent_snapshots
                WHERE run_id = ?
                ORDER BY round DESC
                LIMIT 1
                """,
                (run_id,),
            ).fetchone()
        if row is None:
            return []
        return [AgentState.model_validate(item) for item in json.loads(row["agents_json"])]

    def append_trace(self, entry: TraceEntry) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO traces (run_id, seq, ts, kind, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    entry.run_id,
                    entry.seq,
                    entry.ts,
                    entry.kind,
                    json.dumps(entry.payload),
                ),
            )
            self._conn.commit()

    def next_trace_seq(self, run_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS seq FROM traces WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return int(row["seq"]) + 1

    def list_traces(
        self,
        run_id: str,
        *,
        kind: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[TraceEntry]:
        query = "SELECT * FROM traces WHERE run_id = ?"
        params: list[Any] = [run_id]
        if kind:
            query += " AND kind = ?"
            params.append(kind)
        query += " ORDER BY seq ASC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend([max(1, limit), max(0, offset)])
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [
            TraceEntry(
                seq=row["seq"],
                run_id=row["run_id"],
                ts=row["ts"],
                kind=row["kind"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]

    def trace_counts(self, run_id: str) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT kind, COUNT(*) AS n FROM traces WHERE run_id = ? GROUP BY kind",
                (run_id,),
            ).fetchall()
        return {str(row["kind"]): int(row["n"]) for row in rows}

    def save_analysis(self, run_id: str, analysis: RunAnalysis) -> None:
        self.update_run(run_id, analysis=analysis)

    def save_teamwork(self, run_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO teamwork_artifacts (run_id, payload_json)
                VALUES (?, ?)
                """,
                (run_id, json.dumps(payload)),
            )
            self._conn.commit()

    def get_teamwork(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM teamwork_artifacts WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload_json"])
        return payload if isinstance(payload, dict) else None

    def save_capstone(self, run_id: str, payload: dict[str, Any]) -> None:
        self.save_teamwork(run_id, payload)

    def get_capstone(self, run_id: str) -> dict[str, Any] | None:
        return self.get_teamwork(run_id)

    def snapshots(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT round, agents_json FROM agent_snapshots
                WHERE run_id = ?
                ORDER BY round ASC
                """,
                (run_id,),
            ).fetchall()
        return [
            {"round": row["round"], "agents": json.loads(row["agents_json"])}
            for row in rows
        ]

    def _row_to_run(self, row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            id=row["id"],
            status=row["status"],
            config=RunConfig.model_validate_json(row["config_json"]),
            created_at=row["created_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            stop_reason=row["stop_reason"],
            metrics=RunMetrics.model_validate_json(row["metrics_json"]) if row["metrics_json"] else None,
            budget=BudgetSnapshot.model_validate_json(row["budget_json"]) if row["budget_json"] else None,
            estimate=CostEstimate.model_validate_json(row["estimate_json"]) if row["estimate_json"] else None,
            error=row["error"],
            notes=row["notes"] if "notes" in row.keys() and row["notes"] is not None else "",
            analysis=(
                RunAnalysis.model_validate_json(row["analysis_json"])
                if "analysis_json" in row.keys() and row["analysis_json"]
                else None
            ),
        )
