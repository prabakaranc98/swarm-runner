from __future__ import annotations

from collections import defaultdict

from swarm_lab.harness.types import SwarmMessage


class MessageBus:
    """In-memory delivery fabric. Topology decides who hears whom."""

    def __init__(self, agent_ids: list[str], *, broadcast: bool = False) -> None:
        self.agent_ids = list(agent_ids)
        self.broadcast = broadcast
        self._inbox: dict[str, list[SwarmMessage]] = defaultdict(list)
        self._board: list[SwarmMessage] = []
        self._history: list[SwarmMessage] = []

    def publish(self, message: SwarmMessage) -> list[str]:
        delivered = list(message.recipients)
        self._history.append(message)
        if self.broadcast:
            self._board.append(message)
            delivered = [agent_id for agent_id in self.agent_ids if agent_id != message.sender]
            message.recipients = delivered
        for recipient in delivered:
            self._inbox[recipient].append(message)
        return delivered

    def inbox(self, agent_id: str, *, limit: int | None = None) -> list[SwarmMessage]:
        items = list(self._inbox[agent_id])
        if limit is not None:
            return items[-limit:]
        return items

    def board(self, *, limit: int | None = None) -> list[SwarmMessage]:
        if limit is not None:
            return list(self._board[-limit:])
        return list(self._board)

    def history(self) -> list[SwarmMessage]:
        return list(self._history)

    def snapshot_inboxes(self, *, limit: int) -> dict[str, list[SwarmMessage]]:
        return {agent_id: self.inbox(agent_id, limit=limit) for agent_id in self.agent_ids}
