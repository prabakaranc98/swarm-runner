from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from swarm_lab.harness.context_documents import ContextDocument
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

_TRACE_ROUND = "COALESCE(json_extract(payload_json, '$.round'), 0)"
_TRACE_ACTOR = (
    "COALESCE(json_extract(payload_json, '$.agent_id'), json_extract(payload_json, '$.sender'), "
    "json_extract(payload_json, '$.caller'), json_extract(payload_json, '$.from_agent'))"
)


def _trace_selection(
    run_id: str, round_index: int | None, through_round: int | None, actor: str | None, include_reasoning: bool,
) -> tuple[str, list[Any]]:
    filters = ["run_id = ?"]
    params: list[Any] = [run_id]
    if round_index is not None:
        filters.append(f"{_TRACE_ROUND} = ?")
        params.append(round_index)
    if through_round is not None:
        filters.append(f"{_TRACE_ROUND} <= ?")
        params.append(through_round)
    if actor is not None:
        filters.append(f"{_TRACE_ACTOR} = ?")
        params.append(actor)
    if not include_reasoning:
        filters.append("kind <> 'reasoning'")
    return " AND ".join(filters), params


class RunStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # One projection per run, shared across actor filters and pages. Append-only
        # event and trace sequence numbers invalidate on progress from any worker.
        from collections import OrderedDict
        self._participation_cache = OrderedDict()
        self._projection_lock = threading.Lock()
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
                CREATE TABLE IF NOT EXISTS output_reviews (
                    id INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    snapshot TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    reserved_usd REAL NOT NULL,
                    cost_usd REAL,
                    payload_json TEXT
                );
                CREATE INDEX IF NOT EXISTS reviews_by_run ON output_reviews(run_id, snapshot, id);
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
                    recipient_count INTEGER,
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
                    unique_stances INTEGER,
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
                CREATE TABLE IF NOT EXISTS run_context (
                    run_id TEXT PRIMARY KEY REFERENCES runs(id),
                    documents_json TEXT NOT NULL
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
                CREATE INDEX IF NOT EXISTS traces_run_round ON traces (
                    run_id, COALESCE(json_extract(payload_json, '$.round'), 0), seq
                );
                CREATE INDEX IF NOT EXISTS events_study_progress ON events (run_id, seq)
                    WHERE kind IN ('round_started', 'round_ended', 'follow_up_started', 'mentor_critique', 'downstream_skipped');
                CREATE INDEX IF NOT EXISTS messages_run_round ON messages (run_id, round);
                CREATE INDEX IF NOT EXISTS messages_run_sender ON messages (run_id, sender, round);
                CREATE INDEX IF NOT EXISTS handoffs_run_round ON handoffs (run_id, round);
                """
            )
            self._conn.execute(f"""
                CREATE INDEX IF NOT EXISTS traces_run_actor_round
                ON traces (run_id, {_TRACE_ACTOR}, {_TRACE_ROUND}, seq)
            """)
            self._ensure_column("runs", "notes", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column("runs", "analysis_json", "TEXT")
            self._ensure_column("agent_snapshots", "unique_stances", "INTEGER")
            self._ensure_column("messages", "recipient_count", "INTEGER")
            self._conn.commit()

    def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        names = {row["name"] for row in rows}
        if column not in names:
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def create_run(self, record: RunRecord, *, documents: Sequence[ContextDocument] = ()) -> None:
        with self._lock, self._conn:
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
            if documents:
                self._conn.execute(
                    "INSERT INTO run_context (run_id, documents_json) VALUES (?, ?)",
                    (record.id, json.dumps([doc.model_dump() for doc in documents])),
                )

    def context_documents(self, run_id: str) -> list[ContextDocument]:
        with self._lock:
            row = self._conn.execute("SELECT documents_json FROM run_context WHERE run_id = ?", (run_id,)).fetchone()
        return [ContextDocument.model_validate(item) for item in json.loads(row["documents_json"])] if row else []

    def mark_running(self, run_id: str, started_at: str) -> bool:
        with self._lock, self._conn:
            return self._conn.execute(
                "UPDATE runs SET status='running', started_at=? WHERE id=? AND status='queued'",
                (started_at, run_id),
            ).rowcount == 1

    def request_stop(self, run_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE runs SET status='stopping' WHERE id=? AND status IN ('queued','running')", (run_id,)
            )

    def stop_requested(self, run_id: str) -> bool:
        with self._lock:
            return self._conn.execute(
                "SELECT 1 FROM runs WHERE id=? AND status='stopping'", (run_id,)
            ).fetchone() is not None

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

    def comparable_usage(self, config):
        """Observed totals including early stops, matched only on study, population and round limit."""
        with self._lock:
            rows = self._conn.execute("""
                SELECT id, json_extract(budget_json,'$.tokens_used'), status FROM runs
                WHERE finished_at IS NOT NULL AND json_extract(config_json,'$.provider')!='mock'
                  AND json_extract(config_json,'$.experiment')=?
                  AND json_extract(config_json,'$.n_agents')=?
                  AND json_extract(config_json,'$.rounds')=?
                  AND json_extract(budget_json,'$.tokens_used')>0
                ORDER BY created_at DESC LIMIT 10
            """, (config.experiment, config.n_agents, config.rounds)).fetchall()
        if not rows:
            return None
        tokens = [row[1] for row in rows]
        return {"count": len(tokens), "min": min(tokens), "max": max(tokens),
                "exhausted": sum(row[2] == "budget_exhausted" for row in rows)}

    def active_progress(self) -> list[dict]:
        """Small index across all active runs, including work outside the recent history page."""
        with self._lock:
            rows = self._conn.execute("""
                SELECT id, status, json_extract(config_json, '$.experiment') AS study,
                       json_extract(config_json, '$.rounds') AS planned,
                       json_extract(config_json, '$.provider') AS provider,
                       json_extract(config_json, '$.scheduling') AS scheduling,
                       (SELECT max(round) FROM agent_snapshots WHERE run_id=r.id) AS step,
                       (SELECT count(*) FROM messages WHERE run_id=r.id) AS messages,
                       (SELECT ts FROM events WHERE run_id=r.id ORDER BY seq DESC LIMIT 1) AS updated,
                       (SELECT kind FROM events WHERE run_id=r.id ORDER BY seq DESC LIMIT 1) AS event,
                       (SELECT count(*) FROM traces WHERE run_id=r.id AND kind='tool_call') AS tools,
                       (SELECT count(*) FROM traces WHERE run_id=r.id AND kind='file_write'
                         AND json_extract(payload_json,'$.scope')='shared'
                         AND json_extract(payload_json,'$.tool') IN ('fs_write','publish')) AS writes
                FROM runs r WHERE status IN ('running','queued','stopping') ORDER BY created_at DESC
            """).fetchall()
        return [dict(row) for row in rows]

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

    def study_progress_events(self, run_id: str) -> list[dict[str, Any]]:
        """Project lifecycle fields without loading prompts, audiences or workspaces."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT kind, json_extract(payload_json, '$.phase') AS phase,
                    json_extract(payload_json, '$.round') AS round,
                    json_extract(payload_json, '$.critique_round') AS critique_round,
                    json_extract(payload_json, '$.skipped') AS skipped,
                    json_extract(payload_json, '$.reason') AS reason
                FROM events WHERE run_id = ?
                    AND kind IN ('round_started', 'round_ended', 'follow_up_started', 'mentor_critique', 'downstream_skipped')
                ORDER BY seq
                """,
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def first_event_payload(self, run_id: str, kind: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM events WHERE run_id = ? AND kind = ? ORDER BY seq LIMIT 1",
                (run_id, kind),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else {}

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
                    id, run_id, round, sender, recipients_json, recipient_count, text, stance,
                    tokens, latency_ms, cost_usd
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    message.run_id,
                    message.round,
                    message.sender,
                    json.dumps(message.recipients),
                    len(message.recipients),
                    message.text,
                    message.stance,
                    message.tokens,
                    message.latency_ms,
                    message.cost_usd,
                ),
            )
            self._conn.commit()

    def list_messages(
        self,
        run_id: str,
        *,
        delivery_order: bool = False,
        newest_first: bool = False,
        round_index: int | None = None,
        sender: str | None = None,
        recipient: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[SwarmMessage]:
        filters = ["run_id = ?"]
        params: list[str | int] = [run_id]
        if round_index is not None:
            filters.append("round = ?")
            params.append(round_index)
        if sender is not None:
            filters.append("sender = ?")
            params.append(sender)
        if recipient is not None:
            filters.append("EXISTS (SELECT 1 FROM json_each(recipients_json) WHERE value = ?)")
            params.append(recipient)
        ordering = "rowid DESC" if newest_first else "rowid" if delivery_order else "round, sender, rowid"
        query = f"SELECT * FROM messages WHERE {' AND '.join(filters)} ORDER BY {ordering}"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend((limit, offset))
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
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

    def message_summaries(self, run_id: str) -> list[dict[str, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT round, COUNT(*) AS messages,
                    SUM(COALESCE(recipient_count, json_array_length(recipients_json))) AS deliveries
                FROM messages WHERE run_id = ? GROUP BY round ORDER BY round
                """,
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def message_routes(
        self, run_id: str, *, round_index: int | None, sender: str | None, limit: int,
    ) -> dict:
        filters = ["run_id = ?"]
        params: list[str | int] = [run_id]
        if round_index is not None:
            filters.append("round = ?")
            params.append(round_index)
        if sender is not None:
            filters.append("sender = ?")
            params.append(sender)
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"""
                WITH sends AS (
                    SELECT sender, recipients_json, COUNT(*) AS n
                    FROM messages WHERE {' AND '.join(filters)} GROUP BY sender, recipients_json
                ), routes AS (
                    SELECT sends.sender, recipients.value AS recipient, SUM(sends.n) AS deliveries
                    FROM sends, json_each(sends.recipients_json) AS recipients
                    GROUP BY sends.sender, recipients.value
                )
                SELECT sender, recipient, deliveries, COUNT(*) OVER () AS route_count
                FROM routes ORDER BY deliveries DESC, sender, recipient LIMIT ?
                """,
                params,
            ).fetchall()
        return {
            "route_count": rows[0]["route_count"] if rows else 0,
            "routes": [{"from": row["sender"], "to": row["recipient"], "count": row["deliveries"]} for row in rows],
        }

    def save_snapshot(self, run_id: str, round_index: int, agents: list[AgentState]) -> None:
        payload = json.dumps([agent.model_dump() for agent in agents])
        unique_stances = len({agent.stance for agent in agents})
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO agent_snapshots (run_id, round, agents_json, unique_stances)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, round_index, payload, unique_stances),
            )
            self._conn.commit()

    def snapshot_at(self, run_id: str, *, round_index: int | None = None) -> dict | None:
        query = "SELECT round, agents_json FROM agent_snapshots WHERE run_id = ?"
        params: list[str | int] = [run_id]
        if round_index is not None:
            query += " AND round <= ?"
            params.append(round_index)
        with self._lock:
            row = self._conn.execute(
                query + " ORDER BY round DESC LIMIT 1", params,
            ).fetchone()
        if row is None:
            return None
        return {"round": row["round"], "agents": json.loads(row["agents_json"])}

    def latest_snapshot(self, run_id: str, *, round_index: int | None = None) -> list[AgentState]:
        snapshot = self.snapshot_at(run_id, round_index=round_index)
        return [AgentState.model_validate(agent) for agent in snapshot["agents"]] if snapshot else []

    def snapshot_summaries(self, run_id: str) -> list[dict[str, int]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT round, COALESCE(unique_stances, (
                    SELECT COUNT(DISTINCT json_extract(value, '$.stance'))
                    FROM json_each(agents_json)
                )) AS unique_stances
                FROM agent_snapshots WHERE run_id = ? ORDER BY round ASC
                """,
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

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

    def handoff_notices(self, run_id: str, agent: str, *, opened=(), grants=None) -> list[str]:
        from swarm_lab.harness.communication_audit import handoff_notices
        with self._lock:
            return handoff_notices(self._conn, run_id, agent, opened=opened, grants=grants)

    def roundup_receipts(self, run_id: str) -> list[TraceEntry]:
        with self._lock:
            rows = self._conn.execute("""
                SELECT * FROM traces WHERE run_id=? AND (
                (kind='file_write' AND json_extract(payload_json,'$.scope')='shared') OR
                (kind='tool_call' AND json_extract(payload_json,'$.ok')=1 AND
                json_extract(payload_json,'$.tool') IN ('source_reference','peer_check','web_search','firecrawl_search')))
                ORDER BY seq""", (run_id,)).fetchall()
        return [TraceEntry(seq=r["seq"], run_id=run_id, ts=r["ts"], kind=r["kind"],
                           payload=json.loads(r["payload_json"])) for r in rows]

    def review_receipts(self, run_id: str) -> list[TraceEntry]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM traces WHERE run_id=? AND kind IN ('tool_call','review_import') "
                "AND (json_extract(payload_json,'$.tool') IN ('peer_check','web_search','firecrawl_search') "
                "OR json_extract(payload_json,'$.research_source') IS NOT NULL) ORDER BY seq", (run_id,)
            ).fetchall()
        return [TraceEntry(seq=r["seq"], run_id=run_id, ts=r["ts"], kind=r["kind"],
                           payload=json.loads(r["payload_json"])) for r in rows]

    def message_flags(self, run_id):
        from swarm_lab.harness.communication_audit import message_flags
        if not self.path.is_file():
            with self._lock:
                return message_flags(self._conn, run_id)
        reader = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return message_flags(reader, run_id)
        finally:
            reader.close()

    def _participation_summary(self, reader, run_id, count):
        from swarm_lab.harness.participation import _summary

        cursor = tuple(reader.execute("""
            SELECT (SELECT max(seq) FROM events WHERE run_id=?),
                   (SELECT max(seq) FROM traces WHERE run_id=?)""", (run_id, run_id)).fetchone())
        key = (run_id, count, cursor)
        with self._projection_lock:
            if key in self._participation_cache:
                self._participation_cache.move_to_end(key)
                return self._participation_cache[key]
        summary = _summary(reader, run_id, count)
        with self._projection_lock:
            self._participation_cache[key] = summary
            while len(self._participation_cache) > 12:
                self._participation_cache.popitem(last=False)
        return summary

    def message_exposure(self, run_id: str, count: int, ids: list[str]) -> dict:
        def project(reader):
            tagged = reader.execute("""SELECT 1 FROM events WHERE run_id=? AND kind='message'
                AND json_extract(payload_json,'$.tagged')=1 LIMIT 1""", (run_id,)).fetchone()
            if not tagged:
                return {}
            routes = self._participation_summary(reader, run_id, count)[2]
            return {key: routes[key] for key in ids if key in routes}

        if not self.path.is_file():
            with self._lock:
                return project(self._conn)
        reader = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            reader.execute("BEGIN")
            return project(reader)
        finally:
            reader.close()

    def participation(self, run_id: str, count: int, actor: str | None, before: int | None) -> dict:
        from swarm_lab.harness.participation import participation

        if not self.path.is_file():
            with self._lock:
                return participation(self._conn, run_id, count, actor, before)
        # Never hold the writer's Python lock while projecting prompt and trace history.
        reader = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            reader.row_factory = sqlite3.Row
            reader.execute("BEGIN")
            return participation(reader, run_id, count, actor, before, cached_summary=self._participation_summary)
        finally:
            reader.close()

    def first_ballot(self, run_id: str, agent_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute("""
                SELECT json_extract(payload_json,'$.result.choice') FROM traces
                WHERE run_id=? AND kind='tool_call' AND json_extract(payload_json,'$.tool')='cast_vote'
                  AND json_extract(payload_json,'$.agent_id')=? AND json_extract(payload_json,'$.ok')=1
                  AND json_type(payload_json,'$.result.revision')='integer'
                  AND json_extract(payload_json,'$.result.revision')=1
                  AND json_extract(payload_json,'$.result.choice') IN ('majority','consensus','abstain')
                ORDER BY seq LIMIT 1""", (run_id, agent_id)).fetchone()
        return row[0] if row else None

    def next_trace_seq(self, run_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS seq FROM traces WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return int(row["seq"]) + 1

    def board_history(self, run_id: str, tool: str) -> list[TraceEntry]:
        """For a trusted board projection, return routing metadata and one tool's public receipts."""
        with self._lock:
            rows = self._conn.execute("""
                SELECT seq, ts, kind, CASE WHEN kind='communication' THEN
                    json_object('message_id', json_extract(payload_json, '$.message_id'),
                                'sender', json_extract(payload_json, '$.sender'),
                                'recipients', json_extract(payload_json, '$.recipients'))
                ELSE json_object('agent_id', json_extract(payload_json, '$.agent_id'),
                                 'tool', json_extract(payload_json, '$.tool'),
                                 'ok', json_extract(payload_json, '$.ok'),
                                 'result', json_extract(payload_json, '$.result'))
                END AS receipt FROM traces WHERE run_id=? AND
                (kind='communication' OR (kind='tool_call' AND json_extract(payload_json, '$.tool')=?))
                ORDER BY seq
            """, (run_id, tool)).fetchall()
        return [TraceEntry(seq=row["seq"], run_id=run_id, ts=row["ts"], kind=row["kind"],
                           payload=json.loads(row["receipt"])) for row in rows]

    def list_traces(
        self,
        run_id: str,
        *,
        kind: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        round_index: int | None = None,
        through_round: int | None = None,
        actor: str | None = None,
        include_reasoning: bool = True,
    ) -> list[TraceEntry]:
        selection, params = _trace_selection(run_id, round_index, through_round, actor, include_reasoning)
        query = f"SELECT * FROM traces WHERE {selection}"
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

    def trace_counts(
        self, run_id: str, *, round_index: int | None = None, through_round: int | None = None,
        actor: str | None = None, include_reasoning: bool = True,
    ) -> dict[str, int]:
        selection, params = _trace_selection(run_id, round_index, through_round, actor, include_reasoning)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT kind, COUNT(*) AS n FROM traces WHERE {selection} GROUP BY kind",
                params,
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

    def reserve_output_review(self, run_id, snapshot, reserve):
        with self._lock, self._conn:
            return self._conn.execute("INSERT INTO output_reviews(run_id,snapshot,reserved_usd) VALUES(?,?,?)",
                                      (run_id, snapshot, reserve)).lastrowid

    def settle_output_review(self, key, cost, result=None):
        with self._lock, self._conn:
            self._conn.execute("UPDATE output_reviews SET cost_usd=?,payload_json=? WHERE id=? AND cost_usd IS NULL",
                               (cost, json.dumps(result) if result else None, key))

    def output_review(self, run_id, snapshot):
        with self._lock:
            row = self._conn.execute("""SELECT payload_json FROM output_reviews
                WHERE run_id=? AND snapshot=? AND payload_json IS NOT NULL ORDER BY id DESC LIMIT 1""",
                (run_id, snapshot)).fetchone()
        return json.loads(row[0]) if row else None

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
