from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import BinaryIO

from swarm_lab.harness.agents import build_agents, remember
from swarm_lab.harness.budget import Budget, token_cost
from swarm_lab.harness.bus import MessageBus
from swarm_lab.harness.incentives import consensus_reached, score_round
from swarm_lab.harness.metrics import compute_metrics
from swarm_lab.harness.policy import (
    build_prompt,
    complete_admitted,
    mock_reply,
    parse_agent_reply,
    truncate,
)
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.topologies import neighbor_map, speakers_for_round
from swarm_lab.harness.trace import (
    TraceLog,
    record_deliveries,
    record_round_handoffs,
    record_stance_changes,
)
from swarm_lab.harness.types import (
    AgentState,
    RunConfig,
    RunMetrics,
    SwarmEvent,
    SwarmMessage,
)
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.providers.registry import ProviderRegistry


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SwarmEngine:
    def __init__(
        self,
        store: RunStore,
        registry: ProviderRegistry,
        workspace_root: str | None = None,
    ) -> None:
        self.store = store
        self.registry = registry
        self.workspace_root = workspace_root or str(store.path.parent / "workspaces")

    async def run(
        self,
        run_id: str,
        config: RunConfig,
        *,
        should_stop: Callable[[], bool],
        resume_checkpoint: dict | None = None,
        ownership: BinaryIO | None = None,
        stop_event: asyncio.Event | None = None,
    ) -> tuple[str, RunMetrics]:
        from swarm_lab.experiments.registry import is_teamwork_experiment

        if is_teamwork_experiment(config.experiment):
            from swarm_lab.harness.teamwork import SwarmRunner

            teamwork = SwarmRunner(self.store, self.registry, self.workspace_root)
            return await teamwork.run(
                run_id, config, should_stop=should_stop, resume_checkpoint=resume_checkpoint, ownership=ownership,
                stop_event=stop_event,
            )
        agents = build_agents(config)
        agent_index = {agent.id: agent for agent in agents}
        bus = MessageBus(
            [agent.id for agent in agents],
            broadcast=config.topology == "broadcast_board",
        )
        budget = Budget(config)
        seq = self.store.next_seq(run_id)
        trace = TraceLog(self.store, run_id)
        previous_speakers: list[str] = []
        consensus_time: int | None = 0 if consensus_reached(agents, config) else None
        rounds_completed = 0
        stop_reason = "rounds_completed"
        status = "completed"

        provider: ChatProvider | None = None
        if config.provider != "mock":
            provider = self.registry.get(config.provider)

        self.store.save_snapshot(run_id, 0, agents)
        seq = self._event(
            run_id,
            seq,
            "run_started",
            payload={
                "experiment": config.experiment,
                "preset": config.preset,
                "n_agents": config.n_agents,
                "topology": config.topology,
                "incentive": config.incentive,
                "provider": config.provider,
                "seed": config.seed,
                "target": config.target,
                "committed_fraction": config.committed_fraction,
                "agents": [agent.model_dump() for agent in agents],
            },
        )

        try:
            for round_index in range(1, config.rounds + 1):
                if should_stop():
                    status = "stopped"
                    stop_reason = "stopped_by_user"
                    break
                if budget.exhausted:
                    status = "budget_exhausted"
                    stop_reason = budget.reason or "budget exhausted"
                    break

                neighbors = neighbor_map(config, round_index)
                speakers = speakers_for_round(config, round_index)
                heard = bus.snapshot_inboxes(limit=config.history_limit)
                stances_before = {agent.id: agent.stance for agent in agents}
                record_round_handoffs(
                    trace,
                    config=config,
                    round_index=round_index,
                    speakers=speakers,
                    previous_speakers=previous_speakers,
                )
                previous_speakers = list(speakers)
                seq = self._event(
                    run_id,
                    seq,
                    "round_started",
                    payload={
                        "round": round_index,
                        "speakers": speakers,
                        "neighbors": neighbors,
                    },
                )

                replies = await self._speak_round(
                    run_id=run_id,
                    config=config,
                    round_index=round_index,
                    speakers=speakers,
                    agents=agent_index,
                    neighbors=neighbors,
                    heard=heard,
                    provider=provider,
                    budget=budget,
                    should_stop=should_stop,
                    seq_start=seq, trace=trace,
                )
                seq = replies["seq"]
                if replies["stopped"]:
                    status = "stopped"
                    stop_reason = "stopped_by_user"
                    break
                if replies["budget_hit"]:
                    status = "budget_exhausted"
                    stop_reason = budget.reason or "budget exhausted"
                    # still deliver whatever was produced this round

                for item in replies["messages"]:
                    delivered = bus.publish(item)
                    self.store.append_message(item)
                    record_deliveries(
                        trace,
                        message=item,
                        recipients=delivered,
                        agents=agent_index,
                    )
                    seq = self._event(
                        run_id,
                        seq,
                        "message",
                        agent_id=item.sender,
                        payload={
                            "round": round_index,
                            "sender": item.sender,
                            "recipients": delivered,
                            "text": item.text,
                            "stance": item.stance,
                            "tokens": item.tokens,
                            "latency_ms": item.latency_ms,
                            "cost_usd": item.cost_usd,
                        },
                    )
                    seq = self._event(
                        run_id,
                        seq,
                        "delivery",
                        agent_id=item.sender,
                        payload={"round": round_index, "recipients": delivered},
                    )
                    speaker = agent_index[item.sender]
                    speaker.messages_sent += 1
                    if item.stance:
                        speaker.stance = item.stance
                    remember(
                        speaker,
                        f"round {round_index}: said {item.text}",
                        config.memory_limit,
                    )

                inbox_now = bus.snapshot_inboxes(limit=config.history_limit)
                record_stance_changes(
                    trace,
                    round_index=round_index,
                    agents=agents,
                    stances_before=stances_before,
                    heard=heard,  # Only the pre-decision snapshot was in the prompt.
                )
                for agent in agents:
                    heard_msgs = inbox_now[agent.id]
                    if heard_msgs:
                        last = heard_msgs[-1]
                        remember(
                            agent,
                            f"round {round_index}: heard {last.sender}: {last.text}",
                            config.memory_limit,
                        )
                    seq = self._event(
                        run_id,
                        seq,
                        "agent_update",
                        agent_id=agent.id,
                        payload={
                            "round": round_index,
                            "stance": agent.stance,
                            "payoff": agent.payoff,
                            "memory": agent.memory,
                        },
                    )

                score_round(agents, config)
                rounds_completed = round_index
                if consensus_reached(agents, config) and consensus_time is None:
                    consensus_time = round_index
                self.store.save_snapshot(run_id, round_index, agents)
                seq = self._event(
                    run_id,
                    seq,
                    "round_ended",
                    payload={
                        "round": round_index,
                        "stances": {agent.id: agent.stance for agent in agents},
                        "budget": budget.snapshot().model_dump(),
                    },
                )
                seq = self._event(
                    run_id,
                    seq,
                    "budget",
                    payload=budget.snapshot().model_dump(),
                )

                if status == "budget_exhausted":
                    break
                if config.stop_on_consensus and consensus_reached(agents, config):
                    stop_reason = "consensus"
                    break
        except Exception as exc:  # noqa: BLE001 - persist failure for replay
            status = "failed"
            stop_reason = "error"
            self.store.update_run(run_id, status="failed", error=str(exc), finished_at=utc_now())
            self._event(run_id, self.store.next_seq(run_id), "run_failed", payload={"error": str(exc)})
            raise

        metrics = compute_metrics(
            agents=agents,
            config=config,
            message_volume=len(bus.history()),
            tokens=budget.tokens_used,
            cost_usd=budget.cost_usd,
            rounds_completed=rounds_completed,
            consensus_time=consensus_time,
            messages=bus.history(),
        )
        finished_kind = "run_stopped" if status == "stopped" else "run_finished"
        self._event(
            run_id,
            seq,
            finished_kind,
            payload={
                "status": status,
                "stop_reason": stop_reason,
                "metrics": metrics.model_dump(),
            },
        )
        self.store.update_run(
            run_id,
            status=status,  # type: ignore[arg-type]
            finished_at=utc_now(),
            stop_reason=stop_reason,
            metrics=metrics,
            budget=budget.snapshot(),
        )
        return status, metrics

    async def _speak_round(
        self,
        *,
        run_id: str,
        config: RunConfig,
        round_index: int,
        speakers: list[str],
        agents: dict[str, AgentState],
        neighbors: dict[str, list[str]],
        heard: dict[str, list[SwarmMessage]],
        provider: ChatProvider | None,
        budget: Budget,
        should_stop: Callable[[], bool],
        seq_start: int,
        trace: TraceLog,
    ) -> dict:
        semaphore = asyncio.Semaphore(config.concurrency)
        seq_lock = asyncio.Lock()
        budget_lock = asyncio.Lock()
        seq = seq_start
        messages: list[SwarmMessage] = []
        stopped = False
        budget_hit = False

        async def speak(agent_id: str) -> SwarmMessage | None:
            nonlocal seq, stopped, budget_hit
            if should_stop():
                stopped = True
                return None
            agent = agents[agent_id]
            prompt = build_prompt(
                agent=agent,
                config=config,
                round_index=round_index,
                neighbors=neighbors[agent_id],
                heard=heard[agent_id],
            )
            async with seq_lock:
                seq = self._event(
                    run_id,
                    seq,
                    "prompt",
                    agent_id=agent_id,
                    payload={
                        "round": round_index,
                        "messages": [item.model_dump() for item in prompt],
                        "recent_message_ids": [m.id for m in heard[agent_id]],
                    },
                )

            started = time.perf_counter()
            if config.provider == "mock":
                text = mock_reply(
                    agent=agent,
                    config=config,
                    round_index=round_index,
                    heard=heard[agent_id],
                )
                input_tokens = max(1, sum(len(item.content.split()) for item in prompt))
                output_tokens = max(1, len(text.split()))
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                model = config.model or "mock-scripted"
            else:
                if provider is None:
                    raise ProviderError(f"{config.provider} is unavailable")
                async with semaphore:
                    turn = {"agent_id": agent_id, "round": round_index, "phase": "main",
                            "assignment_id": f"main.{round_index}.{agent_id}"}
                    trace.add("agent_turn", {**turn, "stage": "started",
                              "queue_ms": round((time.perf_counter()-started)*1000, 2)})
                    try:
                        result = await complete_admitted(
                            provider,
                            prompt,
                            model=config.model,
                            max_tokens=config.max_tokens,
                            attempts=config.retry_attempts,
                            budget=budget,
                            lock=budget_lock,
                            provider_name=config.provider,
                            attempt_context=turn,
                            attempt_trace=lambda payload: trace.add("model_attempt", payload),
                            should_stop=should_stop,
                        )
                    except BaseException as exc:
                        stage = "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
                        trace.add("agent_turn", {**turn, "stage": stage})
                        raise
                    else:
                        trace.add("agent_turn", {**turn, "stage": "finished"})
                if result is None:
                    budget_hit = True
                    return None
                text = result.text
                input_tokens = result.input_tokens
                output_tokens = result.output_tokens
                latency_ms = result.latency_ms
                model = result.model

            tokens = input_tokens + output_tokens
            cost = token_cost(config.provider, input_tokens, output_tokens, model)
            if config.provider == "mock":
                if not budget.can_spend(tokens, cost):
                    budget_hit = True
                    return None
                budget.record(tokens, cost, model)

            parsed = parse_agent_reply(text, config.vocabulary, agent.stance, config)
            stance, message = parsed.stance, parsed.message
            message = truncate(message, config.max_message_chars)
            async with seq_lock:
                seq = self._event(
                    run_id,
                    seq,
                    "reply",
                    agent_id=agent_id,
                    payload={
                        "round": round_index,
                        "text": text,
                        "stance": stance,
                        "decision_source": parsed.source,
                        "message": message,
                        "tokens": tokens,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "latency_ms": latency_ms,
                        "cost_usd": cost,
                        "model": model,
                        "provider": config.provider,
                    },
                )
            if parsed.source == "invalid_decision":
                remember(agent, "Last decision was invalid. No update sent. Use the requested JSON fields.",
                         config.memory_limit)
                return None
            return SwarmMessage(
                id=uuid.uuid4().hex,
                run_id=run_id,
                round=round_index,
                sender=agent_id,
                recipients=list(neighbors[agent_id]),
                text=message,
                stance=stance,
                tokens=tokens,
                latency_ms=latency_ms,
                cost_usd=cost,
            )

        results = await asyncio.gather(*(speak(agent_id) for agent_id in speakers))
        for item in results:
            if item is not None:
                messages.append(item)
        messages.sort(key=lambda item: item.sender)
        return {
            "seq": seq,
            "messages": messages,
            "stopped": stopped or should_stop(),
            "budget_hit": budget_hit or budget.exhausted,
        }

    def _event(
        self,
        run_id: str,
        seq: int,
        kind: str,
        *,
        agent_id: str | None = None,
        payload: dict | None = None,
    ) -> int:
        event = SwarmEvent(
            seq=seq,
            run_id=run_id,
            ts=utc_now(),
            kind=kind,  # type: ignore[arg-type]
            agent_id=agent_id,
            payload=payload or {},
        )
        self.store.append_event(event)
        return seq + 1
