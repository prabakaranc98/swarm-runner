from __future__ import annotations

from datetime import datetime, timezone

from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage, TraceEntry, TraceKind

HEAR_SAMPLE = 8


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceLog:
    """Append-only run trace of communications, handoffs, and interactions."""

    def __init__(self, store: RunStore, run_id: str) -> None:
        self.store = store
        self.run_id = run_id
        self.seq = store.next_trace_seq(run_id)

    def add(self, kind: TraceKind, payload: dict) -> None:
        entry = TraceEntry(
            seq=self.seq,
            run_id=self.run_id,
            ts=utc_now(),
            kind=kind,
            payload=payload,
        )
        self.store.append_trace(entry)
        self.seq += 1

    def communication(
        self,
        message: SwarmMessage,
        recipients: list[str],
    ) -> None:
        self.add(
            "communication",
            {
                "round": message.round,
                "message_id": message.id,
                "sender": message.sender,
                "recipients": list(recipients),
                "text": message.text,
                "stance": message.stance,
                "tokens": message.tokens,
                "latency_ms": message.latency_ms,
                "cost_usd": message.cost_usd,
            },
        )

    def hear_delivery(
        self,
        *,
        round_index: int,
        sender: str,
        recipients: list[str],
        text: str,
        stance: str | None,
        recipient_stance: str = "",
    ) -> None:
        """Record who heard a message. Large broadcasts keep a sample, not one row per listener."""
        if len(recipients) <= HEAR_SAMPLE:
            for recipient in recipients:
                self.hear(
                    round_index=round_index,
                    sender=sender,
                    recipient=recipient,
                    text=text,
                    stance=stance,
                    recipient_stance=recipient_stance,
                )
            return
        self.add(
            "interaction",
            {
                "round": round_index,
                "kind": "hear",
                "sender": sender,
                "recipient": recipients[0] if recipients else "",
                "recipients": list(recipients[:HEAR_SAMPLE]),
                "recipient_count": len(recipients),
                "sampled": True,
                "text": text,
                "stance": stance,
                "recipient_stance": recipient_stance,
                "influenced": False,
            },
        )

    def hear(
        self,
        *,
        round_index: int,
        sender: str,
        recipient: str,
        text: str,
        stance: str | None,
        recipient_stance: str,
    ) -> None:
        self.add(
            "interaction",
            {
                "round": round_index,
                "kind": "hear",
                "sender": sender,
                "recipient": recipient,
                "text": text,
                "stance": stance,
                "recipient_stance": recipient_stance,
                "influenced": False,
            },
        )

    def influence(
        self,
        *,
        round_index: int,
        sender: str,
        recipient: str,
        from_stance: str,
        to_stance: str,
        heard_text: str,
    ) -> None:
        self.add(
            "interaction",
            {
                "round": round_index,
                "kind": "influence",
                "sender": sender,
                "recipient": recipient,
                "from_stance": from_stance,
                "to_stance": to_stance,
                "text": heard_text,
                "influenced": True,
            },
        )

    def turn_handoff(
        self,
        *,
        round_index: int,
        from_agent: str,
        to_agent: str,
    ) -> None:
        self.add(
            "handoff",
            {
                "round": round_index,
                "reason": "speak_turn",
                "from_agent": from_agent,
                "to_agent": to_agent,
            },
        )

    def stance_handoff(
        self,
        *,
        round_index: int,
        from_agent: str,
        to_agent: str,
        from_stance: str,
        to_stance: str,
    ) -> None:
        self.add(
            "handoff",
            {
                "round": round_index,
                "reason": "adopted_heard_stance",
                "from_agent": from_agent,
                "to_agent": to_agent,
                "from_stance": from_stance,
                "to_stance": to_stance,
            },
        )

    def share_handoff(
        self,
        *,
        round_index: int,
        sender: str,
        recipients: list[str],
        text: str,
    ) -> None:
        self.add(
            "handoff",
            {
                "round": round_index,
                "reason": "shared_finding",
                "from_agent": sender,
                "to_agents": list(recipients),
                "text": text,
            },
        )


def record_round_handoffs(
    trace: TraceLog,
    *,
    config: RunConfig,
    round_index: int,
    speakers: list[str],
    previous_speakers: list[str],
) -> None:
    if config.speak_policy != "round_robin":
        return
    if not previous_speakers or not speakers:
        return
    if previous_speakers[0] == speakers[0]:
        return
    trace.turn_handoff(
        round_index=round_index,
        from_agent=previous_speakers[0],
        to_agent=speakers[0],
    )


def record_deliveries(
    trace: TraceLog,
    *,
    message: SwarmMessage,
    recipients: list[str],
    agents: dict[str, AgentState],
) -> None:
    trace.communication(message, recipients)
    if "SHARE" in message.text.upper():
        trace.share_handoff(
            round_index=message.round,
            sender=message.sender,
            recipients=recipients,
            text=message.text,
        )
    sample = recipients[0] if recipients else ""
    listener = agents.get(sample) if sample else None
    trace.hear_delivery(
        round_index=message.round,
        sender=message.sender,
        recipients=recipients,
        text=message.text,
        stance=message.stance,
        recipient_stance=listener.stance if listener else "",
    )


def record_stance_changes(
    trace: TraceLog,
    *,
    round_index: int,
    agents: list[AgentState],
    stances_before: dict[str, str],
    heard: dict[str, list[SwarmMessage]],
) -> None:
    for agent in agents:
        before = stances_before.get(agent.id, agent.stance)
        if before == agent.stance:
            continue
        source = _source_of_stance(heard.get(agent.id, []), agent.stance)
        if source is None:
            continue
        trace.influence(
            round_index=round_index,
            sender=source.sender,
            recipient=agent.id,
            from_stance=before,
            to_stance=agent.stance,
            heard_text=source.text,
        )
        trace.stance_handoff(
            round_index=round_index,
            from_agent=source.sender,
            to_agent=agent.id,
            from_stance=before,
            to_stance=agent.stance,
        )


def _source_of_stance(heard: list[SwarmMessage], stance: str) -> SwarmMessage | None:
    for message in reversed(heard):
        if message.stance == stance:
            return message
    return heard[-1] if heard else None
