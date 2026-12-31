from __future__ import annotations

import json
import os
import stat
import threading
import uuid
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

from swarm_lab.harness.failures import ToolPrecondition

if TYPE_CHECKING:
    from swarm_lab.harness.work_board import WorkBoard

AGENT_DATABASE_FILES = {"agent.sqlite", "agent.sqlite-wal", "agent.sqlite-shm", "agent.sqlite-journal"}
HIDDEN_NAMES = {".ledger.jsonl", ".memory", *AGENT_DATABASE_FILES}
STAGED_WRITE_PREFIX = ".swarm-write-"


class Workspace:
    def __init__(self, root: Path, *, initialize: bool = True) -> None:
        self.root = root.resolve()
        self.ledger_path = self.root / ".ledger.jsonl"
        self._ledger_lock = threading.Lock()
        self._ledger_rows: list[dict] | None = None
        self._latest_writes: dict[str, dict] = {}
        self._ledger_sig: tuple[int, int, int] | None = None
        if initialize:
            self.initialize()

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "notes").mkdir(exist_ok=True)
        (self.root / ".memory").mkdir(exist_ok=True)

    def resolve(self, relative: str) -> Path:
        cleaned = (relative or ".").strip() or "."
        if cleaned.startswith("/") or cleaned.startswith("~"):
            raise ValueError("path must be relative to the run workspace")
        candidate = (self.root / cleaned).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("path escapes the run workspace")
        relative_parts = candidate.relative_to(self.root).parts
        if relative_parts and relative_parts[0].casefold() in AGENT_DATABASE_FILES:
            raise ValueError("The agent database is reserved for the runtime")
        return candidate

    def file_stamps(self, paths: tuple[str, ...]) -> dict[str, list[int] | None] | None:
        """Cheap invalidation for a recorded view on the same local filesystem."""
        stamps: dict[str, list[int] | None] = {}
        for path in paths:
            try:
                info = self.resolve(path).stat()
            except (FileNotFoundError, NotADirectoryError):
                stamps[path] = None
            except (OSError, ValueError, RuntimeError):
                return None
            else:
                if not stat.S_ISREG(info.st_mode):
                    return None
                stamps[path] = [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        return stamps

    def list_files(self, relative: str = ".") -> list[str]:
        target = self.resolve(relative)
        if not target.exists():
            return []
        if target.is_file():
            return [] if target.name.startswith(STAGED_WRITE_PREFIX) else [self._rel(target)]
        found: list[str] = []
        for path in sorted(target.rglob("*")):
            if not path.is_file():
                continue
            rel = self._rel(path)
            if rel.startswith(".memory/") or rel.casefold() in HIDDEN_NAMES or path.name.startswith(STAGED_WRITE_PREFIX):
                continue
            found.append(rel)
        return found

    def version(self, relative: str) -> int:
        path = self._rel(self.resolve(relative)) if relative not in {".", ""} else relative
        with self._ledger_lock:
            return sum(1 for row in self._ledger_locked() if str(row.get("path") or "") == path)

    def last_author(self, relative: str) -> str | None:
        path = self._rel(self.resolve(relative)) if relative not in {".", ""} else relative
        writer = None
        with self._ledger_lock:
            for row in self._ledger_locked():
                if str(row.get("path") or "") == path:
                    writer = str(row.get("agent_id") or "") or writer
        return writer

    def listing_text(self) -> str:
        files = self.list_files(".")
        if not files:
            return "- (workspace is empty)"
        versions: dict[str, int] = {}
        authors: dict[str, str | None] = {}
        with self._ledger_lock:
            for row in self._ledger_locked():
                path = str(row.get("path") or "")
                versions[path] = versions.get(path, 0) + 1
                writer = str(row.get("agent_id") or "")
                if writer:
                    authors[path] = writer
                elif path not in authors:
                    authors[path] = None
        lines = []
        for name in files:
            writer = authors.get(name)
            version = versions.get(name, 0)
            if writer:
                lines.append(f"- {name} (author {writer}, version {version})")
            else:
                lines.append(f"- {name}")
        return "\n".join(lines)

    def read(self, relative: str, *, limit: int = 12_000) -> str:
        path = self.resolve(relative)
        if not path.is_file():
            raise FileNotFoundError(relative)
        text = path.read_text(encoding="utf-8")
        if limit and len(text) > limit:
            return text[:limit] + "\n…[truncated]"
        return text

    def write(
        self, relative: str, content: str, *, agent_id: str, round_index: int, handoff_id: str | None = None,
        exclusive: bool = False,
    ) -> dict:
        path = self.resolve(relative)
        if path == self.root or path.name.startswith("."):
            raise ValueError("refusing to write a hidden or root path")
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8")
        write_id = uuid.uuid4().hex
        with self._ledger_lock:
            previous = path.stat() if path.is_file() else None
            staged = path.with_name(f"{STAGED_WRITE_PREFIX}{write_id}")
            created = False
            try:
                with staged.open("xb") as handle:
                    created = True
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                if previous is not None:
                    staged.chmod(stat.S_IMODE(previous.st_mode))
                if exclusive:
                    # A sender must never replace an existing private file, even in a race.
                    os.link(staged, path)
                else:
                    os.replace(staged, path)
            finally:
                if created:
                    staged.unlink(missing_ok=True)

            record = {
                "path": self._rel(path), "agent_id": agent_id, "round": round_index, "bytes": len(data),
                "write_id": write_id, "sha256": sha256(data).hexdigest(), "revision": previous is not None,
                "previous_bytes": previous.st_size if previous is not None else 0,
            }
            if handoff_id:
                record["handoff_id"] = handoff_id
            with self.ledger_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
                handle.flush()
            self._ledger_rows = None
            self._ledger_sig = None
        return record

    def last_write(self, relative: str) -> dict[str, Any]:
        path = self._rel(self.resolve(relative))
        with self._ledger_lock:
            self._ledger_locked()
            return dict(self._latest_writes.get(path, {}))

    def read_version(self, relative: str) -> tuple[str, dict[str, Any]]:
        """Return the exact bytes as text and identify the ledger write only if they match."""
        path = self.resolve(relative)
        if not path.is_file():
            raise FileNotFoundError(relative)
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        row = self.last_write(relative)
        provenance = {"sha256": digest}
        if row.get("sha256") == digest:
            provenance.update({key: row[key] for key in ("write_id", "handoff_id") if key in row})
        return data.decode("utf-8"), provenance

    def latest_versions(self) -> dict[str, str]:
        """Snapshot the current recorded write per path without copying the full history."""
        with self._ledger_lock:
            self._ledger_locked()
            return {path: row["write_id"] for path, row in self._latest_writes.items() if row.get("write_id")}

    def ledger(self) -> list[dict]:
        with self._ledger_lock:
            return [dict(row) for row in self._ledger_locked()]

    def _ledger_signature(self) -> tuple[int, int, int] | None:
        try:
            stat = self.ledger_path.stat()
        except FileNotFoundError:
            return None
        return (stat.st_ino, stat.st_mtime_ns, stat.st_size)

    def ledger_revision(self):
        """Cache key for in-process prompt projections only."""
        with self._ledger_lock:
            return self._ledger_signature()

    def _parse_ledger_file(self) -> list[dict]:
        if not self.ledger_path.is_file():
            return []
        rows: list[dict] = []
        for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows

    def _ledger_locked(self) -> list[dict]:
        signature = self._ledger_signature()
        if self._ledger_rows is not None and self._ledger_sig == signature:
            return self._ledger_rows
        rows: list[dict] = []
        for _ in range(3):
            signature = self._ledger_signature()
            rows = self._parse_ledger_file()
            self._latest_writes = {row["path"]: row for row in rows if row.get("path")}
            if self._ledger_signature() == signature:
                self._ledger_rows = rows
                self._ledger_sig = signature
                return rows
        self._ledger_rows = None
        self._ledger_sig = None
        return rows

    def memory_path(self, agent_id: str) -> Path:
        safe = "".join(ch for ch in agent_id if ch.isalnum() or ch in {"-", "_"})
        return self.root / ".memory" / f"{safe}.json"

    def memory_load(self, agent_id: str) -> dict[str, str]:
        path = self.memory_path(agent_id)
        if not path.is_file():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return {}
        return {str(key): str(value) for key, value in payload.items()}

    def memory_save(self, agent_id: str, data: dict[str, str]) -> None:
        path = self.memory_path(agent_id)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def deck_markdown(self) -> str | None:
        return self.artifact(("slides.md", "deck.md", "presentation.md"))

    def artifact(self, names: tuple[str, ...] | list[str]) -> str | None:
        for name in names:
            path = self.root / name
            if path.is_file():
                return path.read_text(encoding="utf-8")
        return None

    def _rel(self, path: Path) -> str:
        return str(path.resolve().relative_to(self.root))


class SwarmSpace:
    """Shared context plus one private workspace per agent."""

    def __init__(self, root: Path, agent_ids: list[str], *, initialize: bool = True) -> None:
        self.root = root.resolve()
        self.shared = Workspace(self.root / "shared", initialize=initialize)
        self.private = {
            agent_id: Workspace(self.root / "agents" / agent_id, initialize=False)
            for agent_id in agent_ids
        }
        self.searches: list[dict[str, str]] = []
        self.claims: dict[str, dict[str, Any]] = {}
        self.seen: dict[str, dict[str, int]] = {agent_id: {} for agent_id in agent_ids}
        self.shared_reads: dict[str, dict[str, str]] = {}
        self.received: dict[str, list[dict[str, str]]] = {agent_id: [] for agent_id in agent_ids}
        self.work_board: WorkBoard | None = None
        self.contributions = None
        self.changes = None
        self.project = None
        self.inbox_page = None
        self.board_history = None

    def agent(self, agent_id: str) -> Workspace:
        try:
            return self.private[agent_id]
        except KeyError as exc:
            raise KeyError(f"no private workspace for {agent_id}") from exc

    def seen_version(self, agent_id: str, path: str) -> int | None:
        return self.seen.setdefault(agent_id, {}).get(path)

    def mark_seen(self, agent_id: str, path: str) -> None:
        self.seen.setdefault(agent_id, {})[path] = self.shared.version(path)

    def open_claims(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.claims.values()]

    def claim(self, agent_id: str, key: str, *, round_index: int, claim_ref: str | None = None) -> dict[str, Any]:
        cleaned = (key or "").strip()
        if not cleaned:
            raise ValueError("claim key is required")
        holder = self.claims.get(cleaned)
        if holder and holder.get("agent_id") != agent_id:
            raise ValueError(f"{cleaned} is claimed by {holder.get('agent_id')}")
        record = {"key": cleaned, "agent_id": agent_id, "round": round_index}
        if claim_ref:
            record["claim_ref"] = claim_ref
        self.claims[cleaned] = record
        return record

    def release_claim(self, agent_id: str, key: str) -> None:
        holder = self.claims.get(key)
        if holder and holder.get("agent_id") == agent_id:
            self.claims.pop(key, None)

    def path_written_by(self, agent_id: str, path: str) -> bool:
        try:
            self.agent(agent_id).read(path, limit=0)
            return True
        except (FileNotFoundError, KeyError, OSError, ValueError):
            pass
        try:
            self.shared.read(path, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            return False
        return (self.shared.last_author(path) or "") == agent_id

    def release_unfulfilled_claims(self, agent_id: str) -> list[str]:
        """Drop this agent's claims that ended without a write of the claimed path."""
        released: list[str] = []
        for key, record in list(self.claims.items()):
            if str(record.get("agent_id") or "") != agent_id:
                continue
            if self.path_written_by(agent_id, key):
                continue
            self.claims.pop(key, None)
            released.append(key)
        return released

    def expire_unused_claims(self, round_index: int) -> list[str]:
        """Drop a claim the holder never wrote, so the path is free next round."""
        released: list[str] = []
        for key, record in list(self.claims.items()):
            claimed_round = int(record.get("round") or 0)
            holder = str(record.get("agent_id") or "")
            if claimed_round >= round_index:
                continue
            if holder and self.path_written_by(holder, key):
                continue
            self.claims.pop(key, None)
            released.append(key)
        return released

    def foreign_claim(self, agent_id: str, path: str) -> str | None:
        holder = self.claims.get((path or "").strip())
        if holder and holder.get("agent_id") and holder.get("agent_id") != agent_id:
            return str(holder.get("agent_id"))
        return None

    def note_handoff(self, to_agent: str, *, from_agent: str, path: str, excerpt: str, handoff_id: str | None) -> None:
        self.received.setdefault(to_agent, []).append(
            {"from_agent": from_agent, "path": path, "excerpt": excerpt[:400], "handoff_id": handoff_id or ""}
        )

    def refuse_stale(self, agent_id: str, path: str) -> None:
        try:
            self.shared.read(path, limit=0)
        except FileNotFoundError:
            return
        version = self.shared.version(path)
        seen = self.seen_version(agent_id, path)
        writer = self.shared.last_author(path) or "unknown"
        if seen != version:
            raise ToolPrecondition("unread_write_version",
                f"{path} is version {version} by {writer}. Read that version before writing over it."
            )

    def write_shared(self, agent_id: str, path: str, content: str, *, round_index: int) -> dict:
        self.refuse_stale(agent_id, path)
        record = self.shared.write(path, content, agent_id=agent_id, round_index=round_index)
        self.mark_seen(agent_id, path)
        record["scope"] = "shared"
        return record

    def publish(self, agent_id: str, path: str, *, round_index: int) -> dict:
        from_private = True
        try:
            content, source = self.agent(agent_id).read_version(path)
        except FileNotFoundError:
            from_private = False
            try:
                content, source = self.shared.read_version(path)
            except FileNotFoundError as exc:
                raise FileNotFoundError(
                    f"{path} is not in your private workspace. "
                    "Write it with fs_write scope shared, or read the shared file before publishing."
                ) from exc
            if self.seen_version(agent_id, path) != self.shared.version(path):
                raise ValueError(
                    f"{path} is already shared. Read that shared version, "
                    "or write it with fs_write scope shared."
                )
        if from_private:
            self.refuse_stale(agent_id, path)
        record = self.shared.write(path, content, agent_id=agent_id, round_index=round_index)
        self.mark_seen(agent_id, path)
        record["scope"] = "shared"
        record["from_private"] = path if from_private else None
        record["source_write_id"] = source.get("write_id")
        record["already_shared"] = not from_private
        return record

    def handoff_file(
        self, from_agent: str, to_agent: str, path: str, *, round_index: int, handoff_id: str | None = None
    ) -> dict:
        source = self.agent(from_agent)
        recipient = self.agent(to_agent)
        path = path.strip()
        parts = Path(path).parts
        if (not parts or any(part.startswith(".") for part in parts)
                or parts[0].casefold() == "memory" or any(part.casefold().startswith("agent.sqlite") for part in parts)):
            raise ValueError("Hand off an ordinary project file such as notes/draft.md outside memory/ and hidden folders")
        source_scope = "private"
        try:
            content, source_record = source.read_version(path)
        except FileNotFoundError:
            source_scope = "shared"
            content, source_record = self.shared.read_version(path)
        def deliver(destination: str) -> dict:
            return recipient.write(destination, content, agent_id=from_agent, round_index=round_index,
                                   handoff_id=handoff_id, exclusive=True)
        try:
            record = deliver(path)
        except (FileExistsError, NotADirectoryError):
            record = deliver(f"incoming/{uuid.uuid4().hex}/{parts[-1]}")
        record["source_path"] = path
        record["scope"] = "private"
        record["to_agent"] = to_agent
        record["source_scope"] = source_scope
        record["source_write_id"] = source_record.get("write_id")
        self.note_handoff(to_agent, from_agent=from_agent, path=record["path"], excerpt=content, handoff_id=handoff_id)
        self.received[to_agent][-1].update(write_id=record["write_id"], sha256=record["sha256"])
        return record

    def combined_listing(self, agent_id: str) -> str:
        private = self.agent(agent_id).listing_text()
        shared = self.shared.listing_text()
        return f"Private workspace:\n{private}\nShared context:\n{shared}"

    def all_files(self) -> list[str]:
        files = [f"shared/{path}" for path in self.shared.list_files(".")]
        for agent_id, workspace in self.private.items():
            files.extend(f"agents/{agent_id}/{path}" for path in workspace.list_files("."))
        return files

    def all_ledgers(self) -> list[dict]:
        rows = [{**row, "scope": "shared"} for row in self.shared.ledger()]
        for agent_id, workspace in self.private.items():
            rows.extend({**row, "scope": "private", "owner": agent_id} for row in workspace.ledger())
        return rows
