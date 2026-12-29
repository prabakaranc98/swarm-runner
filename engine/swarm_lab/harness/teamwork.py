from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from swarm_lab.experiments.plugin import TeamworkPlugin
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agents import remember
from swarm_lab.harness.budget import Budget, token_cost
from swarm_lab.harness.disposition import observe_dispositions
from swarm_lab.harness.mentor import (
    choose_mentor_backend,
    diff_snapshots,
    mentor_messages,
    mock_critique,
    responders_since,
    snapshot_work,
)
from swarm_lab.harness.observe import detect_revisions, observe_teamwork, score_blog
from swarm_lab.harness.policy import complete_with_backoff, truncate
from swarm_lab.harness.recap import build_run_recap
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.types import AgentState, RunConfig, RunMetrics, SwarmEvent, SwarmMessage
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.providers.registry import ProviderRegistry

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
MAX_TOOL_STEPS = 4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TeamworkEngine:
    """General swarm runner.

    Each agent has a private harness. The swarm layer holds the common goal,
    shared context, messages, meetings, and handoffs. Agents run in parallel
    and decide themselves when to meet or pass work. The experiment plugin
    supplies the goal, prompts, mock plan, search, and observation spec.
    """

    def __init__(
        self,
        store: RunStore,
        registry: ProviderRegistry,
        workspace_root: str | Path,
    ) -> None:
        self.store = store
        self.registry = registry
        self.workspace_root = Path(workspace_root)

    async def run(
        self,
        run_id: str,
        config: RunConfig,
        *,
        should_stop: Callable[[], bool],
        plugin: TeamworkPlugin | None = None,
    ) -> tuple[str, RunMetrics]:
        plugin = plugin or get_teamwork_plugin(config.experiment)
        agents = plugin.build_agents(config)
        prompts = {agent.id: plugin.system_prompt(agent, config) for agent in agents}
        initial_dispositions = [
            _initial_for(plugin, agent, config, prompts[agent.id]) for agent in agents
        ]
        space = SwarmSpace(self.workspace_root / run_id, [agent.id for agent in agents])
        harnesses = {agent.id: AgentHarness(agent.id, space) for agent in agents}
        budget = Budget(config)
        seq = self.store.next_seq(run_id)
        trace = TraceLog(self.store, run_id)
        messages: list[SwarmMessage] = []
        inbox: dict[str, list[str]] = {agent.id: [] for agent in agents}
        rounds_completed = 0
        stop_reason = "rounds_completed"
        status = "completed"
        mentor_rounds: list[dict[str, Any]] = []
        locks = {
            "seq": asyncio.Lock(),
            "space": asyncio.Lock(),
            "inbox": asyncio.Lock(),
            "budget": asyncio.Lock(),
        }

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
                "runner": "swarm",
                "n_agents": config.n_agents,
                "prompt_condition": config.prompt_condition,
                "common_goal": plugin.common_goal,
                "provider": config.provider,
                "seed": config.seed,
                "workspace": str(space.root),
                "shared": str(space.shared.root),
                "private": {agent.id: str(space.agent(agent.id).root) for agent in agents},
                "agents": [agent.model_dump() for agent in agents],
                "system_prompts": prompts,
                "initial_dispositions": initial_dispositions,
                "parallel": True,
                "purpose": config.purpose,
                "mentor": bool(getattr(plugin, "mentor", None)),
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

                seq = self._event(
                    run_id,
                    seq,
                    "round_started",
                    payload={
                        "round": round_index,
                        "speakers": [agent.id for agent in agents],
                        "parallel": True,
                    },
                )
                seq_box = {"seq": seq}

                async def run_one(agent: AgentState) -> None:
                    await self._agent_turn(
                        run_id=run_id,
                        config=config,
                        plugin=plugin,
                        agent=agent,
                        agents=agents,
                        round_index=round_index,
                        space=space,
                        harness=harnesses[agent.id],
                        inbox=inbox,
                        messages=messages,
                        trace=trace,
                        budget=budget,
                        provider=provider,
                        seq_box=seq_box,
                        locks=locks,
                        should_stop=should_stop,
                    )

                await asyncio.gather(*(run_one(agent) for agent in agents))
                seq = seq_box["seq"]
                if should_stop():
                    status = "stopped"
                    stop_reason = "stopped_by_user"
                elif budget.exhausted:
                    status = "budget_exhausted"
                    stop_reason = budget.reason or "budget exhausted"
                if status in {"stopped", "budget_exhausted"}:
                    rounds_completed = round_index
                    self.store.save_snapshot(run_id, round_index, agents)
                    break

                rounds_completed = round_index
                self.store.save_snapshot(run_id, round_index, agents)
                seq = self._event(
                    run_id,
                    seq,
                    "round_ended",
                    payload={
                        "round": round_index,
                        "files": space.all_files(),
                        "budget": budget.snapshot().model_dump(),
                    },
                )
                seq = self._event(run_id, seq, "budget", payload=budget.snapshot().model_dump())

            follow_up = getattr(plugin, "follow_up", None)
            if (
                follow_up is not None
                and status == "completed"
                and not should_stop()
                and not budget.exhausted
            ):
                deck_observation = observe_teamwork(
                    spec=plugin.observation,
                    workspace=space.shared,
                    traces=self.store.list_traces(run_id),
                    messages=messages,
                    agents=agents,
                    space=space,
                )
                recap_text = build_run_recap(
                    observation=deck_observation,
                    traces=self.store.list_traces(run_id),
                    messages=messages,
                    agents=agents,
                )
                recap_payload = {
                    **deck_observation,
                    "meetings": deck_observation.get("meetings") or [],
                }
                seq = self._event(
                    run_id,
                    seq,
                    "follow_up_started",
                    payload={
                        "id": follow_up.id,
                        "goal": follow_up.goal,
                        "rounds": follow_up.rounds,
                        "after_round": rounds_completed,
                    },
                )
                for follow_round in range(1, follow_up.rounds + 1):
                    if should_stop():
                        status = "stopped"
                        stop_reason = "stopped_by_user"
                        break
                    if budget.exhausted:
                        status = "budget_exhausted"
                        stop_reason = budget.reason or "budget exhausted"
                        break
                    round_index = config.rounds + follow_round
                    seq = self._event(
                        run_id,
                        seq,
                        "round_started",
                        payload={
                            "round": round_index,
                            "speakers": [agent.id for agent in agents],
                            "parallel": True,
                            "phase": follow_up.id,
                        },
                    )
                    seq_box = {"seq": seq}

                    async def run_follow(agent: AgentState) -> None:
                        await self._agent_turn(
                            run_id=run_id,
                            config=config,
                            plugin=plugin,
                            agent=agent,
                            agents=agents,
                            round_index=round_index,
                            space=space,
                            harness=harnesses[agent.id],
                            inbox=inbox,
                            messages=messages,
                            trace=trace,
                            budget=budget,
                            provider=provider,
                            seq_box=seq_box,
                            locks=locks,
                            should_stop=should_stop,
                            phase=follow_up.id,
                            recap_text=recap_text,
                            recap_payload=recap_payload,
                            follow_round=follow_round,
                            follow_rounds=follow_up.rounds,
                        )

                    await asyncio.gather(*(run_follow(agent) for agent in agents))
                    seq = seq_box["seq"]
                    rounds_completed = round_index
                    self.store.save_snapshot(run_id, round_index, agents)
                    seq = self._event(
                        run_id,
                        seq,
                        "round_ended",
                        payload={
                            "round": round_index,
                            "phase": follow_up.id,
                            "files": space.all_files(),
                            "budget": budget.snapshot().model_dump(),
                        },
                    )
                    seq = self._event(run_id, seq, "budget", payload=budget.snapshot().model_dump())

            mentor_spec = getattr(plugin, "mentor", None)
            if (
                mentor_spec is not None
                and status == "completed"
                and not should_stop()
                and not budget.exhausted
            ):
                mentor_provider_name, mentor_model, mentor_source = choose_mentor_backend(
                    self.registry,
                    run_provider=config.provider,
                    run_model=config.model,
                )
                mentor_provider = None
                if mentor_provider_name != "mock":
                    mentor_provider = self.registry.get(mentor_provider_name)
                follow_up = getattr(plugin, "follow_up", None)
                blog_names = follow_up.artifact_names if follow_up is not None else ("blog.md",)
                for critique_round in range(1, mentor_spec.critique_rounds + 1):
                    if should_stop() or budget.exhausted:
                        break
                    deck = space.shared.artifact(plugin.observation.artifact_names)
                    blog = space.shared.artifact(blog_names)
                    before = snapshot_work(
                        spec=plugin.observation,
                        deck=deck,
                        blog=blog,
                        agent_ids=[agent.id for agent in agents],
                        revisions=detect_revisions(space.shared, space=space),
                        traces=self.store.list_traces(run_id),
                        messages=messages,
                    )
                    critique = await self._mentor_critique(
                        run_id=run_id,
                        config=config,
                        critique_round=critique_round,
                        deck=deck,
                        blog=blog,
                        provider=mentor_provider,
                        provider_name=mentor_provider_name,
                        model=mentor_model,
                        budget=budget,
                        seq_box_start=seq,
                        trace=trace,
                    )
                    seq = critique["seq"]
                    critique_text = critique["text"]
                    traces_before_revision = self.store.list_traces(run_id)
                    start_seq = (traces_before_revision[-1].seq + 1) if traces_before_revision else 1
                    async with locks["inbox"]:
                        for agent in agents:
                            inbox[agent.id].append(f"mentor: {critique_text}")
                    for revision_round in range(1, mentor_spec.revision_rounds + 1):
                        if should_stop() or budget.exhausted:
                            break
                        round_index = (
                            config.rounds
                            + (follow_up.rounds if follow_up is not None else 0)
                            + (critique_round - 1) * mentor_spec.revision_rounds
                            + revision_round
                        )
                        seq = self._event(
                            run_id,
                            seq,
                            "round_started",
                            payload={
                                "round": round_index,
                                "speakers": [agent.id for agent in agents],
                                "parallel": True,
                                "phase": "mentor_revision",
                                "critique_round": critique_round,
                            },
                        )
                        seq_box = {"seq": seq}

                        async def run_revision(agent: AgentState) -> None:
                            await self._agent_turn(
                                run_id=run_id,
                                config=config,
                                plugin=plugin,
                                agent=agent,
                                agents=agents,
                                round_index=round_index,
                                space=space,
                                harness=harnesses[agent.id],
                                inbox=inbox,
                                messages=messages,
                                trace=trace,
                                budget=budget,
                                provider=provider,
                                seq_box=seq_box,
                                locks=locks,
                                should_stop=should_stop,
                                phase="mentor_revision",
                                recap_text=critique_text,
                                recap_payload={"critique": critique_text},
                                follow_round=revision_round,
                                follow_rounds=mentor_spec.revision_rounds,
                                critique_round=critique_round,
                            )

                        await asyncio.gather(*(run_revision(agent) for agent in agents))
                        seq = seq_box["seq"]
                        rounds_completed = round_index
                        self.store.save_snapshot(run_id, round_index, agents)
                        seq = self._event(
                            run_id,
                            seq,
                            "round_ended",
                            payload={
                                "round": round_index,
                                "phase": "mentor_revision",
                                "files": space.all_files(),
                                "budget": budget.snapshot().model_dump(),
                            },
                        )
                    after_deck = space.shared.artifact(plugin.observation.artifact_names)
                    after_blog = space.shared.artifact(blog_names)
                    after = snapshot_work(
                        spec=plugin.observation,
                        deck=after_deck,
                        blog=after_blog,
                        agent_ids=[agent.id for agent in agents],
                        revisions=detect_revisions(space.shared, space=space),
                        traces=self.store.list_traces(run_id),
                        messages=messages,
                    )
                    traces_now = self.store.list_traces(run_id)
                    mentor_rounds.append(
                        {
                            "critique_round": critique_round,
                            "critique": critique_text,
                            "mentor_provider": mentor_provider_name,
                            "mentor_model": mentor_model,
                            "mentor_source": mentor_source,
                            "before": before,
                            "after": after,
                            "changes": diff_snapshots(before, after),
                            "responders": responders_since(traces_now, start_seq=start_seq),
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            stop_reason = "error"
            self.store.update_run(run_id, status="failed", error=str(exc), finished_at=utc_now())
            self._event(run_id, seq, "run_failed", payload={"error": str(exc)})
            raise

        observation = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=self.store.list_traces(run_id),
            messages=messages,
            agents=agents,
            space=space,
        )
        observation["experiment"] = plugin.id
        observation["common_goal"] = plugin.common_goal
        observation["prompt_condition"] = config.prompt_condition
        observation["system_prompts"] = prompts
        observation["harness"] = {
            "parallel": True,
            "private_workspaces": True,
            "shared_context": True,
            "meetings": True,
            "handoffs": True,
        }
        observation["dispositions"] = observe_dispositions(
            agents=agents,
            config=config,
            prompts=prompts,
            traces=self.store.list_traces(run_id),
            messages=messages,
            initial=initial_dispositions,
            spec=plugin.observation,
        )
        follow_up = getattr(plugin, "follow_up", None)
        if follow_up is not None:
            blog = space.shared.artifact(follow_up.artifact_names)
            observation["follow_up"] = {
                "id": follow_up.id,
                "goal": follow_up.goal,
                "rounds": follow_up.rounds,
            }
            observation["blog_markdown"] = blog
            observation["blog_produced"] = bool(blog)
            observation["blog_quality"] = score_blog(blog, [agent.id for agent in agents])
            if blog:
                observation["figured_out"] = list(observation.get("figured_out") or []) + [
                    "The team wrote a blog about the run."
                ]
            else:
                observation["unresolved"] = list(observation.get("unresolved") or []) + [
                    "No team blog was written after the deck."
                ]
        observation["purpose"] = config.purpose
        observation["mentor_rounds"] = mentor_rounds
        observation["analysis_levels"] = {
            "agent": {
                "dispositions": observation.get("dispositions"),
                "private_work": observation.get("private_work"),
            },
            "interaction": {
                "meetings": observation.get("meetings"),
                "shared_context": observation.get("shared_context"),
            },
            "team": {
                "subgoals": observation.get("subgoals"),
                "work_split": observation.get("work_split"),
                "quality": observation.get("quality"),
                "blog_quality": observation.get("blog_quality"),
            },
            "critique": mentor_rounds,
        }
        if mentor_rounds:
            observation["figured_out"] = list(observation.get("figured_out") or []) + [
                "An outside mentor reviewed the deck and blog, and the team revised after each critique."
            ]
        self.store.save_teamwork(run_id, observation)
        _apply_observed_activity(agents, observation)
        self.store.save_snapshot(run_id, rounds_completed, agents)

        metrics = teamwork_metrics(
            agents=agents,
            observation=observation,
            message_volume=len(messages),
            tokens=budget.tokens_used,
            cost_usd=budget.cost_usd,
            rounds_completed=rounds_completed,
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
                "deck_produced": observation.get("deck_produced"),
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

    async def _agent_turn(
        self,
        *,
        run_id: str,
        config: RunConfig,
        plugin: TeamworkPlugin,
        agent: AgentState,
        agents: list[AgentState],
        round_index: int,
        space: SwarmSpace,
        harness: AgentHarness,
        inbox: dict[str, list[str]],
        messages: list[SwarmMessage],
        trace: TraceLog,
        budget: Budget,
        provider: ChatProvider | None,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        should_stop: Callable[[], bool],
        phase: str = "main",
        recap_text: str = "",
        recap_payload: dict[str, Any] | None = None,
        follow_round: int = 0,
        follow_rounds: int = 0,
        critique_round: int = 0,
    ) -> None:
        await asyncio.sleep(0)
        if should_stop() or budget.exhausted:
            return
        memory_notes = harness.memory_notes(agent.memory)
        if config.provider == "mock":
            index = int(agent.id.lstrip("a") or 0)
            if phase == "mentor_revision" and hasattr(plugin, "mentor_revision_mock_plan"):
                plan = plugin.mentor_revision_mock_plan(
                    index,
                    config,
                    critique_round,
                    follow_round,
                    recap_text,
                )
            elif phase not in {"main", "mentor_revision"} and hasattr(plugin, "follow_up_mock_plan"):
                plan = plugin.follow_up_mock_plan(
                    index, config, follow_round, recap_payload or {}
                )
            else:
                plan = plugin.mock_plan(index, config, round_index)
            for step in plan:
                if should_stop() or budget.exhausted:
                    return
                await self._apply_action(
                    run_id=run_id,
                    config=config,
                    plugin=plugin,
                    agent=agent,
                    agents=agents,
                    round_index=round_index,
                    space=space,
                    harness=harness,
                    inbox=inbox,
                    messages=messages,
                    trace=trace,
                    action=step,
                    seq_box=seq_box,
                    locks=locks,
                    tokens=12,
                    cost=0.0,
                    latency_ms=1.0,
                )
            return

        tool_result = harness.last_tool
        for _step in range(MAX_TOOL_STEPS):
            if should_stop() or budget.exhausted:
                return
            async with locks["inbox"]:
                heard = list(inbox[agent.id])
            if phase == "mentor_revision" and hasattr(plugin, "mentor_revision_messages"):
                prompt = plugin.mentor_revision_messages(
                    agent=agent,
                    config=config,
                    round_index=round_index,
                    heard=heard,
                    workspace_listing=harness.listing(),
                    memory_notes=memory_notes,
                    last_tool_result=tool_result,
                    critique=recap_text,
                    critique_round=critique_round,
                    revision_round=follow_round,
                    revision_rounds=follow_rounds,
                )
            elif phase not in {"main", "mentor_revision"} and hasattr(plugin, "follow_up_messages"):
                prompt = plugin.follow_up_messages(
                    agent=agent,
                    config=config,
                    round_index=round_index,
                    heard=heard,
                    workspace_listing=harness.listing(),
                    memory_notes=memory_notes,
                    last_tool_result=tool_result,
                    recap=recap_text,
                    blog_round=follow_round,
                    blog_rounds=follow_rounds,
                )
            else:
                prompt = plugin.messages(
                    agent=agent,
                    config=config,
                    round_index=round_index,
                    heard=heard,
                    workspace_listing=harness.listing(),
                    memory_notes=memory_notes,
                    last_tool_result=tool_result,
                )
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "prompt",
                    agent_id=agent.id,
                    payload={"round": round_index, "messages": [item.model_dump() for item in prompt]},
                )
            if provider is None:
                raise ProviderError(f"{config.provider} is unavailable")
            started = time.perf_counter()
            result = await complete_with_backoff(
                provider,
                prompt,
                model=config.model,
                max_tokens=max(config.max_tokens, 400),
                attempts=config.retry_attempts,
            )
            tokens = result.input_tokens + result.output_tokens
            cost = token_cost(config.provider, result.input_tokens, result.output_tokens)
            async with locks["budget"]:
                if not budget.can_spend(tokens, cost):
                    return
                budget.record(tokens, cost)
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "reply",
                    agent_id=agent.id,
                    payload={
                        "round": round_index,
                        "text": result.text,
                        "tokens": tokens,
                        "latency_ms": result.latency_ms
                        or round((time.perf_counter() - started) * 1000, 2),
                        "cost_usd": cost,
                        "model": result.model,
                        "provider": config.provider,
                    },
                )
            action = parse_action(result.text)
            await self._apply_action(
                run_id=run_id,
                config=config,
                plugin=plugin,
                agent=agent,
                agents=agents,
                round_index=round_index,
                space=space,
                harness=harness,
                inbox=inbox,
                messages=messages,
                trace=trace,
                action=action,
                seq_box=seq_box,
                locks=locks,
                tokens=tokens,
                cost=cost,
                latency_ms=result.latency_ms,
            )
            speech = str(action.get("speech") or "").strip()
            if action.get("action") == "tool" and speech:
                await self._apply_action(
                    run_id=run_id,
                    config=config,
                    plugin=plugin,
                    agent=agent,
                    agents=agents,
                    round_index=round_index,
                    space=space,
                    harness=harness,
                    inbox=inbox,
                    messages=messages,
                    trace=trace,
                    action={"action": "say", "text": speech},
                    seq_box=seq_box,
                    locks=locks,
                    tokens=tokens,
                    cost=0.0,
                    latency_ms=result.latency_ms,
                )
            if action.get("action") != "tool":
                break
            tool_result = harness.last_tool
            memory_notes = harness.memory_notes(agent.memory)

    async def _apply_action(
        self,
        *,
        run_id: str,
        config: RunConfig,
        plugin: TeamworkPlugin,
        agent: AgentState,
        agents: list[AgentState],
        round_index: int,
        space: SwarmSpace,
        harness: AgentHarness,
        inbox: dict[str, list[str]],
        messages: list[SwarmMessage],
        trace: TraceLog,
        action: dict[str, Any],
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        tokens: int,
        cost: float,
        latency_ms: float,
    ) -> None:
        kind = str(action.get("action") or "say")
        if kind == "tool":
            tool = str(action.get("tool") or "")
            args = action.get("args") if isinstance(action.get("args"), dict) else {}
            scope = str(args.get("scope") or ("shared" if tool == "publish" else "private"))
            lock = locks["space"] if scope == "shared" or tool == "publish" else None
            if lock is None:
                outcome = run_agent_tool(
                    space,
                    agent_id=agent.id,
                    round_index=round_index,
                    tool=tool,
                    args=args,
                    live_search=config.provider != "mock",
                    search_fn=plugin.search,
                )
            else:
                async with lock:
                    outcome = run_agent_tool(
                        space,
                        agent_id=agent.id,
                        round_index=round_index,
                        tool=tool,
                        args=args,
                        live_search=config.provider != "mock",
                        search_fn=plugin.search,
                    )
            harness.last_tool = json.dumps(outcome)[:1500]
            remember(agent, f"round {round_index}: {tool}", config.memory_limit)
            agent.stance = tool
            async with locks["seq"]:
                trace.add(
                    "tool_call",
                    {
                        "round": round_index,
                        "agent_id": agent.id,
                        "tool": tool,
                        "scope": scope,
                        "args": _trim_args(args),
                        "ok": outcome.get("ok"),
                        "error": outcome.get("error"),
                        "result": _trim_result(outcome.get("result")),
                    },
                )
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "tool_call",
                    agent_id=agent.id,
                    payload={"round": round_index, "tool": tool, "ok": outcome.get("ok"), "scope": scope},
                )
                wrote = (outcome.get("result") or {}).get("wrote") if outcome.get("ok") else None
                if tool in {"fs_write", "publish"} and wrote:
                    work_kind = "shared_context" if scope == "shared" or tool == "publish" else "private_work"
                    trace.add(
                        "file_write",
                        {
                            "round": round_index,
                            "agent_id": agent.id,
                            "path": wrote.get("path"),
                            "scope": work_kind == "shared_context" and "shared" or "private",
                            "revision": wrote.get("revision"),
                            "bytes": wrote.get("bytes"),
                        },
                    )
                    trace.add(
                        work_kind,
                        {
                            "round": round_index,
                            "agent_id": agent.id,
                            "path": wrote.get("path"),
                            "revision": wrote.get("revision"),
                        },
                    )
                    seq_box["seq"] = self._event(
                        run_id,
                        seq_box["seq"],
                        "file_write",
                        agent_id=agent.id,
                        payload={"round": round_index, "path": wrote.get("path"), "scope": scope},
                    )
                    agent.stance = f"wrote {wrote.get('path')}"
                if tool == "marp_render" and outcome.get("ok"):
                    trace.add(
                        "file_write",
                        {
                            "round": round_index,
                            "agent_id": agent.id,
                            "path": "deck.html",
                            "scope": scope,
                            "revision": False,
                        },
                    )
                    trace.add(
                        "shared_context" if scope == "shared" else "private_work",
                        {"round": round_index, "agent_id": agent.id, "path": "deck.html"},
                    )
            return

        if kind == "meet":
            attendees = [
                str(item)
                for item in (action.get("with") or action.get("attendees") or [])
                if str(item) and str(item) != agent.id
            ]
            if not attendees:
                attendees = [other.id for other in agents if other.id != agent.id]
            text = truncate(str(action.get("text") or "Can we meet?").strip(), config.max_message_chars)
            await self._deliver(
                run_id=run_id,
                config=config,
                agent=agent,
                round_index=round_index,
                recipients=attendees,
                text=text,
                inbox=inbox,
                messages=messages,
                trace=trace,
                seq_box=seq_box,
                locks=locks,
                tokens=tokens,
                latency_ms=latency_ms,
                cost=cost,
            )
            async with locks["seq"]:
                trace.add(
                    "meeting",
                    {
                        "round": round_index,
                        "caller": agent.id,
                        "attendees": attendees,
                        "text": text,
                    },
                )
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "meeting",
                    agent_id=agent.id,
                    payload={"round": round_index, "attendees": attendees, "text": text},
                )
            return

        text = truncate(str(action.get("text") or "").strip() or "…", config.max_message_chars)
        recipients = [other.id for other in agents if other.id != agent.id]
        target = str(action.get("to") or "").strip()
        path = str(action.get("path") or "").strip()
        if kind == "handoff" and target:
            recipients = [target]
            text = truncate(f"HANDOFF to {target}: {text}", config.max_message_chars)
            if path:
                async with locks["space"]:
                    try:
                        moved = space.handoff_file(agent.id, target, path, round_index=round_index)
                    except (FileNotFoundError, ValueError, OSError, KeyError):
                        moved = None
                if moved:
                    async with locks["seq"]:
                        trace.add(
                            "private_work",
                            {
                                "round": round_index,
                                "agent_id": target,
                                "path": moved.get("path"),
                                "from_agent": agent.id,
                            },
                        )
        await self._deliver(
            run_id=run_id,
            config=config,
            agent=agent,
            round_index=round_index,
            recipients=recipients,
            text=text,
            inbox=inbox,
            messages=messages,
            trace=trace,
            seq_box=seq_box,
            locks=locks,
            tokens=tokens,
            latency_ms=latency_ms,
            cost=cost,
        )
        if kind == "handoff" and target:
            async with locks["seq"]:
                trace.add(
                    "handoff",
                    {
                        "round": round_index,
                        "reason": "work_handoff",
                        "from_agent": agent.id,
                        "to_agent": target,
                        "path": path or None,
                        "text": text,
                    },
                )

    async def _deliver(
        self,
        *,
        run_id: str,
        config: RunConfig,
        agent: AgentState,
        round_index: int,
        recipients: list[str],
        text: str,
        inbox: dict[str, list[str]],
        messages: list[SwarmMessage],
        trace: TraceLog,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        tokens: int,
        latency_ms: float,
        cost: float,
    ) -> None:
        message = SwarmMessage(
            id=uuid.uuid4().hex,
            run_id=run_id,
            round=round_index,
            sender=agent.id,
            recipients=recipients,
            text=text,
            stance=agent.stance,
            tokens=tokens,
            latency_ms=latency_ms,
            cost_usd=cost,
        )
        async with locks["inbox"]:
            messages.append(message)
            self.store.append_message(message)
            for recipient in recipients:
                if recipient in inbox:
                    inbox[recipient].append(f"{agent.id}: {text}")
        agent.messages_sent += 1
        remember(agent, f"round {round_index}: said {text}", config.memory_limit)
        async with locks["seq"]:
            trace.communication(message, recipients)
            for recipient in recipients:
                trace.hear(
                    round_index=round_index,
                    sender=agent.id,
                    recipient=recipient,
                    text=text,
                    stance=agent.stance,
                    recipient_stance="",
                )
            seq_box["seq"] = self._event(
                run_id,
                seq_box["seq"],
                "message",
                agent_id=agent.id,
                payload={
                    "round": round_index,
                    "sender": agent.id,
                    "recipients": recipients,
                    "text": text,
                },
            )

    async def _mentor_critique(
        self,
        *,
        run_id: str,
        config: RunConfig,
        critique_round: int,
        deck: str | None,
        blog: str | None,
        provider: ChatProvider | None,
        provider_name: str,
        model: str | None,
        budget: Budget,
        seq_box_start: int,
        trace: TraceLog,
    ) -> dict[str, Any]:
        seq = seq_box_start
        if config.provider == "mock" or provider is None or provider_name == "mock":
            text = mock_critique(critique_round=critique_round, deck=deck, blog=blog)
            tokens = 0
            cost = 0.0
        else:
            result = await complete_with_backoff(
                provider,
                mentor_messages(deck=deck, blog=blog, critique_round=critique_round),
                model=model,
                max_tokens=max(config.max_tokens, 400),
                attempts=config.retry_attempts,
            )
            text = result.text.strip() or mock_critique(
                critique_round=critique_round, deck=deck, blog=blog
            )
            tokens = result.input_tokens + result.output_tokens
            cost = token_cost(provider_name, result.input_tokens, result.output_tokens)  # type: ignore[arg-type]
            if budget.can_spend(tokens, cost):
                budget.record(tokens, cost)
        trace.add(
            "mentor_critique",
            {
                "round": critique_round,
                "agent_id": "mentor",
                "text": text,
                "provider": provider_name,
                "model": model,
            },
        )
        seq = self._event(
            run_id,
            seq,
            "mentor_critique",
            agent_id="mentor",
            payload={
                "round": critique_round,
                "text": text,
                "provider": provider_name,
                "model": model,
                "tokens": tokens,
                "cost_usd": cost,
            },
        )
        return {"text": text, "seq": seq}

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


def _initial_for(
    plugin: TeamworkPlugin,
    agent: AgentState,
    config: RunConfig,
    system_prompt: str,
) -> dict[str, Any]:
    initial = getattr(plugin, "initial_disposition", None)
    if callable(initial):
        return initial(agent, config, system_prompt)
    from swarm_lab.harness.disposition import initial_disposition

    return initial_disposition(
        agent=agent,
        config=config,
        system_prompt=system_prompt,
        spec=plugin.observation,
    )


def parse_action(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    payload: dict[str, Any] | None = None
    fenced = JSON_FENCE.search(cleaned)
    candidate = fenced.group(1).strip() if fenced else cleaned
    try:
        loaded = json.loads(candidate)
        if isinstance(loaded, dict) and loaded.get("action"):
            payload = loaded
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            try:
                loaded = json.loads(cleaned[start : end + 1])
                if isinstance(loaded, dict) and loaded.get("action"):
                    payload = loaded
            except json.JSONDecodeError:
                payload = None
    spoken = _spoken_around_action(text)
    if payload is None:
        return {"action": "say", "text": spoken or text.strip()}
    if spoken:
        payload = dict(payload)
        payload["speech"] = spoken
        if payload.get("action") == "say" and not str(payload.get("text") or "").strip():
            payload["text"] = spoken
    return payload


def _spoken_around_action(text: str) -> str:
    spoken = JSON_FENCE.sub("", text).strip()
    start = spoken.find("{")
    end = spoken.rfind("}")
    if start >= 0 and end > start:
        spoken = (spoken[:start] + spoken[end + 1 :]).strip()
    return spoken


def teamwork_metrics(
    *,
    agents: list[AgentState],
    observation: dict[str, Any],
    message_volume: int,
    tokens: int,
    cost_usd: float,
    rounds_completed: int,
) -> RunMetrics:
    quality = observation.get("quality") or {}
    free_riders = observation.get("free_riders") or []
    n = len(agents) or 1
    return RunMetrics(
        consensus_time=None,
        convention_winner="deck" if observation.get("deck_produced") else None,
        message_volume=message_volume,
        free_riding=round(len(free_riders) / n, 4),
        task_success=bool(observation.get("deck_produced")),
        polarization=0.0,
        cost_usd=cost_usd,
        tokens=tokens,
        rounds_completed=rounds_completed,
        unique_stances=len({agent.stance for agent in agents}),
        mean_payoff=round(float(quality.get("score") or 0.0), 4),
    )


def _apply_observed_activity(agents: list[AgentState], observation: dict[str, Any]) -> None:
    by_id = {row["agent_id"]: row for row in observation.get("work_split") or []}
    for agent in agents:
        row = by_id.get(agent.id)
        if not row:
            continue
        agent.stance = str(row.get("inferred_role") or agent.stance)


def _trim_args(args: dict[str, Any]) -> dict[str, Any]:
    trimmed = dict(args)
    content = trimmed.get("content")
    if isinstance(content, str) and len(content) > 240:
        trimmed["content"] = content[:237] + "..."
    return trimmed


def _trim_result(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    trimmed = dict(result)
    content = trimmed.get("content")
    if isinstance(content, str) and len(content) > 240:
        trimmed["content"] = content[:237] + "..."
    stdout = trimmed.get("stdout")
    if isinstance(stdout, str) and len(stdout) > 240:
        trimmed["stdout"] = stdout[:237] + "..."
    return trimmed


SwarmRunner = TeamworkEngine
