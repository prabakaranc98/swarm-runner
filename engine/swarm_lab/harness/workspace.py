from __future__ import annotations

import json
from pathlib import Path


HIDDEN_NAMES = {".ledger.jsonl", ".memory", "agent.sqlite"}


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "notes").mkdir(exist_ok=True)
        (self.root / ".memory").mkdir(exist_ok=True)
        self.ledger_path = self.root / ".ledger.jsonl"

    def resolve(self, relative: str) -> Path:
        cleaned = (relative or ".").strip() or "."
        if cleaned.startswith("/") or cleaned.startswith("~"):
            raise ValueError("path must be relative to the run workspace")
        candidate = (self.root / cleaned).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("path escapes the run workspace")
        return candidate

    def list_files(self, relative: str = ".") -> list[str]:
        target = self.resolve(relative)
        if not target.exists():
            return []
        if target.is_file():
            return [self._rel(target)]
        found: list[str] = []
        for path in sorted(target.rglob("*")):
            if not path.is_file():
                continue
            rel = self._rel(path)
            if rel.startswith(".memory/") or rel in {".ledger.jsonl", "agent.sqlite"}:
                continue
            found.append(rel)
        return found

    def listing_text(self) -> str:
        files = self.list_files(".")
        if not files:
            return "- (workspace is empty)"
        return "\n".join(f"- {name}" for name in files)

    def read(self, relative: str, *, limit: int = 12_000) -> str:
        path = self.resolve(relative)
        if not path.is_file():
            raise FileNotFoundError(relative)
        text = path.read_text(encoding="utf-8")
        if len(text) > limit:
            return text[:limit] + "\n…[truncated]"
        return text

    def write(self, relative: str, content: str, *, agent_id: str, round_index: int) -> dict:
        path = self.resolve(relative)
        if path == self.root or path.name.startswith("."):
            raise ValueError("refusing to write a hidden or root path")
        path.parent.mkdir(parents=True, exist_ok=True)
        previous = path.read_text(encoding="utf-8") if path.is_file() else None
        path.write_text(content, encoding="utf-8")
        record = {
            "path": self._rel(path),
            "agent_id": agent_id,
            "round": round_index,
            "bytes": len(content.encode("utf-8")),
            "revision": previous is not None,
            "previous_bytes": len(previous.encode("utf-8")) if previous is not None else 0,
        }
        with self.ledger_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        return record

    def ledger(self) -> list[dict]:
        if not self.ledger_path.is_file():
            return []
        rows: list[dict] = []
        for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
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

    def __init__(self, root: Path, agent_ids: list[str]) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.shared = Workspace(self.root / "shared")
        self.private = {agent_id: Workspace(self.root / "agents" / agent_id) for agent_id in agent_ids}

    def agent(self, agent_id: str) -> Workspace:
        try:
            return self.private[agent_id]
        except KeyError as exc:
            raise KeyError(f"no private workspace for {agent_id}") from exc

    def publish(self, agent_id: str, path: str, *, round_index: int) -> dict:
        content = self.agent(agent_id).read(path)
        record = self.shared.write(path, content, agent_id=agent_id, round_index=round_index)
        record["scope"] = "shared"
        record["from_private"] = path
        return record

    def handoff_file(self, from_agent: str, to_agent: str, path: str, *, round_index: int) -> dict:
        source = self.agent(from_agent)
        try:
            content = source.read(path)
        except FileNotFoundError:
            content = self.shared.read(path)
        record = self.agent(to_agent).write(path, content, agent_id=from_agent, round_index=round_index)
        record["scope"] = "private"
        record["to_agent"] = to_agent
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
