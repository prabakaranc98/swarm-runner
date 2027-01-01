"""Run-scoped work proposals and their shared artifact receipts."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Collection
from contextlib import closing
from pathlib import Path
from typing import Any

from swarm_lab.harness.activations import Wait
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.workspace import Workspace

WORK_LIST = "work_list"
WORK_UPDATE = "work_update"
WORK_WAIT = "work_wait"
PAGE_SIZE = 5


def work_topic(item_id: int) -> str:
    return f"work:{item_id}"


def wait_from_outcome(outcome: dict[str, Any]) -> Wait | None:
    if not outcome.get("yield_turn"):
        return None
    result = outcome["result"]
    return Wait(topic=work_topic(result["id"]), signal_after=result["after_revision"],
                deadline=result["deadline"], messages=False)


def _completed_version(db, path, write_id, author):
    return db.execute("""
        SELECT 1 FROM work_items WHERE state='done' AND owner=?
        AND json_extract(artifact,'$.path')=? AND json_extract(artifact,'$.write_id')=? LIMIT 1
    """, (author, path, write_id)).fetchone() is not None


def has_completion(space, path: str, write_id: str, author: str) -> bool:
    """Refresh a detached workspace without creating, migrating or mutating a work board."""
    if space.work_board is not None:
        return space.work_board.completed_version(path, write_id, author)
    board = space.root / "work-board.sqlite"
    if not board.is_file() or board.is_symlink():
        return False
    try:
        with closing(sqlite3.connect(board.as_uri() + "?mode=ro", uri=True)) as db:
            return _completed_version(db, path, write_id, author)
    except sqlite3.Error:
        return False


class WorkBoard:
    def __init__(self, path: Path, agents: Collection[str], *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self.agents = frozenset(agents)
        self.on_revision: Callable[[str, int], None] | None = None
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS work_items (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    details TEXT NOT NULL,
                    creator TEXT NOT NULL,
                    suggested_peer TEXT,
                    state TEXT NOT NULL DEFAULT 'open',
                    owner TEXT,
                    revision INTEGER NOT NULL DEFAULT 1,
                    artifact TEXT
                );
                CREATE INDEX IF NOT EXISTS work_items_state_id ON work_items(state, id);
                CREATE INDEX IF NOT EXISTS work_items_open ON work_items(id) WHERE state IN ('open', 'claimed');
                CREATE INDEX IF NOT EXISTS work_items_owner ON work_items(owner, id) WHERE state = 'claimed';
                CREATE INDEX IF NOT EXISTS work_items_suggested ON work_items(suggested_peer, id) WHERE state = 'open';
                CREATE TABLE IF NOT EXISTS work_updates (
                    operation_id TEXT PRIMARY KEY,
                    request TEXT NOT NULL,
                    result TEXT NOT NULL
                );
            """)
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                if "target_path" not in {r["name"] for r in self._db.execute("PRAGMA table_info(work_items)")}:
                    self._db.execute("ALTER TABLE work_items ADD COLUMN target_path TEXT")
                self._db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_work_target ON work_items(target_path) "
                                 "WHERE state IN ('open', 'claimed') AND target_path IS NOT NULL")
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @staticmethod
    def tools(*, enable_wait: bool = False) -> tuple[ToolSpec, ...]:
        def list_work(*, space, args: dict, **_: Any) -> dict:
            return space.work_board.list_items(args)

        def update_work(*, space, agent_id: str, workspace: Workspace, args: dict, **_: Any) -> dict:
            return space.work_board.update(agent_id, workspace, args)

        tools = (
            ToolSpec(WORK_LIST, list_work, "shared",
                     'List shared work. Optional id, state (open/claimed/done), or after cursor.', effect="local_read"),
            ToolSpec(WORK_UPDATE, update_work, "shared",
                     'Use operation=post with title, optional details, suggested_peer, target_path (reuses active task). '
                     'For claim/release/complete send operation, id, revision. Complete needs published path.', effect="board"),
        )
        if not enable_wait:
            return tools

        def wait_for_work(*, space, args: dict, **_: Any) -> dict:
            return space.work_board.prepare_wait(args)

        return (*tools, ToolSpec(
            WORK_WAIT, wait_for_work, "shared",
            "End this turn and await a newer work item revision. Pass the item id, its observed revision, "
            "and optional timeout_seconds (1–30, default 5). Available before the last main step.", effect="board",
        ))

    def prepare_wait(self, args: dict[str, Any]) -> dict[str, Any]:
        item_id = _number(args.get("id"), "id")
        revision = _number(args.get("revision"), "revision")
        seconds = _number(args.get("timeout_seconds", 5), "timeout_seconds")
        if seconds > 30:
            raise ValueError("timeout_seconds must be from 1 to 30")
        with self._lock:
            item = self._item(item_id)
        if revision > item["revision"]:
            raise ValueError("That revision is ahead of the work item. Read the current item first.")
        if revision == item["revision"] and item["state"] == "done":
            raise ValueError("This work item is already done")
        return {"id": item_id, "after_revision": revision, "current_revision": item["revision"],
                "deadline": self._clock() + seconds}

    def list_items(self, args: dict[str, Any]) -> dict[str, Any]:
        item_id = args.get("id")
        state = args.get("state")
        after = _number(args.get("after", 0), "after", minimum=0)
        if state is not None and state not in ("open", "claimed", "done"):
            raise ValueError("state must be open, claimed, or done")
        if item_id is not None:
            if after or state is not None:
                raise ValueError("An id lookup does not take after or state")
            with self._lock:
                row = self._item(_number(item_id, "id"))
            return {"items": [_item_dict(row)], "next_after": None}
        sql = "SELECT * FROM work_items WHERE id > ?"
        params: list[Any] = [after]
        if state is not None:
            sql += " AND state = ?"
            params.append(state)
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY id LIMIT ?", (*params, PAGE_SIZE + 1)).fetchall()
        return {"items": [_item_dict(row) for row in rows[:PAGE_SIZE]],
                "next_after": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None}

    def completed_version(self, path: str, write_id: str, author: str) -> bool:
        """Only a previously claimed item completed by the publisher can match."""
        with self._lock:
            return _completed_version(self._db, path, write_id, author)

    def summary(self, shared, *, can_update):
        """Closing an item is historical. Flag a changed deliverable without rewriting history."""
        with self._lock:
            counts = dict(self._db.execute("SELECT state, count(*) FROM work_items GROUP BY state"))
            done = self._db.execute("SELECT id, owner, artifact FROM work_items WHERE state='done' "
                                    "ORDER BY id DESC LIMIT 3").fetchall()
        lines = ["Tasks · " + " · ".join(f"{counts.get(s, 0)} {s}" for s in ("open", "claimed", "done"))]
        if can_update:
            lines.append("Messages alone do not assign tasks. Use work_update for commitments, work_list for details.")
        from swarm_lab.harness.personal_plan import current_write
        for row in done:
            artifact = json.loads(row["artifact"])
            path = artifact["path"]
            state = "current" if current_write(shared, path) == artifact["write_id"] else "changed since completion"
            lines.append(f'#{row["id"]} by {row["owner"]} · {state} · {json.dumps(path)[:96]}')
        return "\n".join(lines)

    def preview(self, agent_id: str) -> str:
        queries = (
            ("state = 'claimed' AND owner = ?", (agent_id,)),
            ("state = 'open' AND suggested_peer = ?", (agent_id,)),
            ("state IN ('open', 'claimed')", ()),
        )
        items: dict[int, sqlite3.Row] = {}
        with self._lock:
            for condition, args in queries:
                rows = self._db.execute(
                    "SELECT id, title, state, owner, suggested_peer, revision, target_path FROM work_items "
                    f"WHERE {condition} ORDER BY id DESC LIMIT 4", args,
                )
                for row in rows:
                    items.setdefault(row["id"], row)
                if len(items) >= 4:
                    break
        if not items:
            return ""
        lines = ["Shared work (use work_list for details):"]
        for row in list(items.values())[:4]:
            label = row["state"]
            if row["owner"]:
                label += f" by {row['owner']}"
            elif row["suggested_peer"]:
                label += f" for {row['suggested_peer']} to consider"
            if row["target_path"]:
                label += " → " + json.dumps(row["target_path"])[:96]
            lines.append(f"- #{row['id']} v{row['revision']} · {label} · {row['title']}")
        return "\n".join(lines)

    def update(self, agent_id: str, shared: Workspace, args: dict[str, Any]) -> dict[str, Any]:
        if agent_id not in self.agents:
            raise ValueError("Actor is not registered in this run")
        operation_id = _text(args.get("_operation_id"), "operation reference", 200)
        request = json.dumps([agent_id, args], sort_keys=True)
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            prior = self._db.execute(
                "SELECT request, result FROM work_updates WHERE operation_id = ?", (operation_id,),
            ).fetchone()
            if prior is not None:
                if prior["request"] != request:
                    raise ValueError("Operation reference was already used for different work")
                return json.loads(prior["result"])
            operation = args.get("operation")
            if operation == "post":
                item_id, operation = self._post(agent_id, shared, args)
            elif operation in ("claim", "release", "complete"):
                item_id = self._transition(agent_id, shared, operation, args)
            else:
                raise ValueError("operation must be post, claim, release, or complete")
            result = {"operation": operation, "work_item": _item_dict(self._item(item_id))}
            self._db.execute(
                "INSERT INTO work_updates VALUES (?, ?, ?)", (operation_id, request, json.dumps(result)),
            )
            return result

    def _item(self, item_id: int) -> sqlite3.Row:
        row = self._db.execute("SELECT * FROM work_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise ValueError(f"Work item {item_id} was not found")
        return row

    def _post(self, agent_id: str, shared: Workspace, args: dict[str, Any]) -> tuple[int, str]:
        title = " ".join(_text(args.get("title"), "title", 120).split())
        details = _text(args.get("details", ""), "details", 500, required=False)
        suggested = args.get("suggested_peer")
        if suggested is not None and (not isinstance(suggested, str) or suggested not in self.agents or suggested == agent_id):
            raise ValueError("suggested_peer must name a registered teammate")
        target = None
        if "target_path" in args:
            target = _target(shared, args["target_path"])
            prior = self._db.execute(
                "SELECT id FROM work_items WHERE target_path=? AND state IN ('open', 'claimed')", (target,),
            ).fetchone()
            if prior:
                return prior["id"], "existing"
        cursor = self._db.execute(
            "INSERT INTO work_items(title, details, creator, suggested_peer, target_path) VALUES (?, ?, ?, ?, ?)",
            (title, details, agent_id, suggested, target),
        )
        return cursor.lastrowid, "post"

    def _transition(self, agent_id: str, shared: Workspace, operation: str, args: dict[str, Any]) -> int:
        item_id = _number(args.get("id"), "id")
        revision = _number(args.get("revision"), "revision")
        row = self._item(item_id)
        if row["revision"] != revision:
            owner = f" by {row['owner']}" if row["owner"] else ""
            raise ValueError(f"Work item {item_id} is at revision {row['revision']}, {row['state']}{owner}. "
                             "Read it before updating.")
        artifact = None
        if operation == "claim":
            if row["state"] != "open":
                raise ValueError(f"Work item {item_id} is {row['state']}")
            state, owner = "claimed", agent_id
        else:
            if row["state"] != "claimed" or row["owner"] != agent_id:
                raise ValueError("Only the current owner can release or complete this work item")
            state, owner = "open", None
            if operation == "complete":
                path = _text(args.get("path"), "path", 280)
                if row["target_path"] and _target(shared, path) != row["target_path"]:
                    raise ValueError("Complete with the declared target_path")
                try:
                    _, version = shared.read_version(path)
                except FileNotFoundError as exc:
                    raise ValueError(f"Publish {path} to the shared workspace before completing the item") from exc
                write = shared.last_write(path)
                if not version.get("write_id") or version["write_id"] != write.get("write_id") or write.get("agent_id") != agent_id:
                    raise ValueError("Complete needs a current shared file version you published")
                artifact = json.dumps({"path": write["path"], "version": shared.version(path), **version})
                state, owner = "done", agent_id
        self._db.execute(
            "UPDATE work_items SET state = ?, owner = ?, artifact = ?, revision = revision + 1 WHERE id = ?",
            (state, owner, artifact, item_id),
        )
        return item_id


def _target(shared: Workspace, value: Any) -> str:
    candidate = shared.resolve(_text(value, "target_path", 280))
    if candidate.is_dir():
        raise ValueError("target_path must name a file")
    return candidate.relative_to(shared.root).as_posix()


def _item_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    if item["target_path"] is None:
        del item["target_path"]
    if item["artifact"] is not None:
        item["artifact"] = json.loads(item["artifact"])
    return item


def _text(value: Any, field: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    text = value.strip()
    if (required and not text) or len(text) > limit:
        raise ValueError(f"{field} must contain {'1' if required else '0'} to {limit} characters")
    return text


def _number(value: Any, field: str, *, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value < 2**63:
        raise ValueError(f"{field} must be an integer of at least {minimum}")
    return value
