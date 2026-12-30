"""Collaboration transport separated from private agent environments."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from typing import Protocol

from swarm_lab.harness.types import SwarmMessage


class CollaborationPort(Protocol):
    async def publish(self, message: SwarmMessage) -> list[str]: ...

    async def inbox(self, agent_id: str) -> list[str]: ...

    def retire(self, agent_id: str, inputs: dict[str, str]) -> None: ...

    async def notify(self, sender: str, text: str) -> None: ...


class LocalMessageBoard:
    """Bounded recent context; the run log retains the complete messages.

    Addressed messages stay addressed even on a broadcast-board topology.
    This implementation is event-loop confined. Publish has no await between
    persistence and delivery; a future broker adapter owns its own transaction.
    """

    def __init__(
        self,
        agent_ids: list[str],
        *,
        run_id: str,
        history_limit: int,
        record: Callable[[SwarmMessage], None],
        tag_messages: bool = False,
    ) -> None:
        if history_limit < 1 or len(set(agent_ids)) != len(agent_ids):
            raise ValueError("board needs unique identities and positive history_limit")
        self._mailboxes = {agent_id: deque[str](maxlen=history_limit) for agent_id in agent_ids}
        self.run_id = run_id
        self._record = record
        self.tag_messages = tag_messages

    async def publish(self, message: SwarmMessage) -> list[str]:
        if message.run_id != self.run_id:
            raise ValueError("message belongs to a different run")
        if message.sender not in self._mailboxes:
            raise ValueError(f"unknown sender: {message.sender}")
        recipients = list(dict.fromkeys(message.recipients))
        if any(recipient not in self._mailboxes or recipient == message.sender for recipient in recipients):
            raise ValueError("recipients must be registered peers")
        stored = message.model_copy(deep=True, update={"recipients": recipients})
        self._record(stored)
        tag = f"[ref:msg-{stored.id}] " if self.tag_messages else ""
        for recipient in recipients:
            self._mailboxes[recipient].append(f"{tag}{stored.sender}: {stored.text}")
        return recipients

    async def inbox(self, agent_id: str) -> list[str]:
        return list(self._mailboxes[agent_id])

    async def notify(self, sender: str, text: str) -> None:
        """Project a separately logged phase notice (e.g. a mentor critique)."""
        for mailbox in self._mailboxes.values():
            mailbox.append(f"{sender}: {text}")

    def retire(self, agent_id: str, inputs: dict[str, str]) -> None:
        """Drop fully shown entries from automatic context only. The durable inbox retains them."""
        if not self.tag_messages or not inputs:
            return
        prefixes = {f"[ref:msg-{key}]" for key, channel in inputs.items() if channel in ("board", "inbox")}
        mailbox = self._mailboxes[agent_id]
        self._mailboxes[agent_id] = deque(
            (line for line in mailbox if line.partition(" ")[0] not in prefixes), maxlen=mailbox.maxlen
        )

    def checkpoint(self) -> dict[str, list[str]]:
        return {agent_id: list(mailbox) for agent_id, mailbox in self._mailboxes.items()}

    def restore(self, checkpoint: dict[str, list[str]]) -> None:
        if checkpoint.keys() != self._mailboxes.keys():
            raise ValueError("Message board checkpoint belongs to a different team")
        for agent_id, lines in checkpoint.items():
            self._mailboxes[agent_id].clear()
            self._mailboxes[agent_id].extend(lines)
