"""Run inputs that agents can discover and read through their tool grants."""

import json
from collections.abc import Sequence
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field

from swarm_lab.harness.kit import ToolSpec

CONTEXT_READ = "context_read"
MAX_CONTEXT_DOCUMENTS = 24


class ContextDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
    title: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=4_000)
    agents: list[str] | None = Field(default=None, max_length=1_000)

    def metadata(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "sha256": sha256(self.content.encode("utf-8")).hexdigest()}


class ContextPack:
    def __init__(self, documents: Sequence[ContextDocument]) -> None:
        self.documents = {doc.id: doc for doc in documents}
        self.metadata = {doc.id: doc.metadata() for doc in documents}
        self.shared_ids = {doc.id for doc in documents if doc.agents is None}
        self.by_agent: dict[str, set[str]] = {}
        for doc in documents:
            for identity in doc.agents or ():
                self.by_agent.setdefault(identity, set()).add(doc.id)

    def has_access(self, agent_id: str) -> bool:
        return bool(self.shared_ids or self.by_agent.get(agent_id))

    def fingerprint_entries(self) -> list[dict]:
        return [
            {**self.metadata[doc.id], "agents": None if doc.agents is None else sorted(set(doc.agents))}
            for doc in self.documents.values()
        ]

    def tool(self) -> ToolSpec:
        def read(*, agent_id: str, args: dict, **_kwargs) -> dict:
            visible = self.shared_ids | self.by_agent.get(agent_id, set())
            key = args.get("id")
            offset = args.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("Context offset must be a nonnegative integer")
            if key is None:
                entries = [
                    {"id": doc.id, "title": doc.title[:32]}
                    for doc in self.documents.values() if doc.id in visible
                ]
                page = entries[offset:offset + 4]
                while len(page) > 1 and len(json.dumps(page)) > 675:
                    page.pop()
                end = offset + len(page)
                return {"documents": page, "next_offset": end if end < len(entries) else None}
            if not isinstance(key, str) or key not in visible:
                raise ValueError("Context document is unavailable for this agent")
            content = self.documents[key].content
            if offset >= len(content):
                raise ValueError("Context offset is past the end of this document")
            excerpt = content[offset:offset + 500]
            while len(json.dumps(excerpt)) > 500:
                excerpt = excerpt[:len(excerpt) // 2]
            end = offset + len(excerpt)
            return {
                "id": key, "sha256": self.metadata[key]["sha256"],
                "content": excerpt, "offset": offset, "next_offset": end if end < len(content) else None,
            }

        return ToolSpec(
            CONTEXT_READ, read, "private",
            'List your assigned run documents with {}, or read a versioned document with {"id":"…"}. Pass next_offset as offset for the next page.',
            effect="local_read", reference_field="content",
        )
