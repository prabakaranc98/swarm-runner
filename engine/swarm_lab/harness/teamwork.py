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
from swarm_lab.harness.primitives import PARALLEL_EXECUTION
from swarm_lab.harness.swarm_harness import SwarmHarness
from swarm_lab.harness.layout import storage_layout
from swarm_lab.harness.budget import Budget, token_cost
from swarm_lab.harness.memory import MEMORY_FILE, consolidate_memory, note_memory
from swarm_lab.harness.models import (
    LUNA_MODEL,
    assign_agent_models,
    follow_stronger_model,
    model_note,
    provider_for_model,
)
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
from swarm_lab.harness.recap import blog_from_trace, build_run_recap
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.tools import run_agent_tool  # noqa: F401 - tests and older callers
from swarm_lab.harness.topologies import neighbor_map
from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.types import AgentState, RunConfig, RunMetrics, SwarmEvent, SwarmMessage
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.providers.registry import ProviderRegistry

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
MAX_TOOL_STEPS = 12
MEMORY_TOOLS = {"memory_read", "memory_write"}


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
        assigned = assign_agent_models(config, [agent.id for agent in agents])
        model_fallbacks: list[str] = []
        for agent in agents:
            agent.model = assigned[agent.id]
            agent.provider = provider_for_model(agent.model, config.provider)
            agent.secondary_incentive = (config.secondary_incentives or {}).get(agent.id)
            if config.agent_goals and agent.id in config.agent_goals:
                agent.private_goal = config.agent_goals[agent.id]
            if agent.provider == "mistral" and config.provider != "mock":
                try:
                    self.registry.get("mistral")
                except ProviderError:
                    agent.model = LUNA_MODEL
                    agent.provider = "openai"
                    assigned[agent.id] = agent.model
                    model_fallbacks.append(agent.id)
        prompts = {agent.id: plugin.system_prompt(agent, config) for agent in agents}
        initial_dispositions = [
            _initial_for(plugin, agent, config, prompts[agent.id]) for agent in agents
        ]
        space = SwarmSpace(self.workspace_root / run_id, [agent.id for agent in agents])
        swarm = SwarmHarness(space, agents, config, plugin)
        kit = swarm.kit
        harnesses = swarm.harnesses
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
        turn_slots = asyncio.Semaphore(max(1, config.concurrency))
        memory_log: list[dict[str, Any]] = []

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
                "execution": PARALLEL_EXECUTION,
                "tool_kit": list(kit.names()),
                "environments": swarm.environments(),
                "purpose": config.purpose,
                "mentor": bool(getattr(plugin, "mentor", None)),
                "agent_models": assigned,
                "model_note": model_note(config),
                "model_fallbacks": model_fallbacks,
                "mentor_enabled": config.mentor_enabled,
                "lead_id": config.lead_id,
                "secondary_incentives": config.secondary_incentives or {},
                "storage": storage_layout(space.root, [agent.id for agent in agents], self.store.path),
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

                speakers = set(_speakers(config, agents, round_index))

                async def run_one(agent: AgentState) -> None:
                    if agent.id not in speakers:
                        return
                    async with turn_slots:
                        await self._timed_turn(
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
                seq = self._record_disagreements(run_id, seq, round_index, messages, trace)
                if round_index % 3 == 0:
                    seq = self._consolidate_round(
                        run_id=run_id,
                        seq=seq,
                        agents=agents,
                        harnesses=harnesses,
                        config=config,
                        round_index=round_index,
                        phase="work",
                        trace=trace,
                        memory_log=memory_log,
                    )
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

            if status == "completed" and not should_stop():
                seq = self._consolidate_round(
                    run_id=run_id,
                    seq=seq,
                    agents=agents,
                    harnesses=harnesses,
                    config=config,
                    round_index=rounds_completed,
                    phase="sleep",
                    trace=trace,
                    memory_log=memory_log,
                )
                self.store.save_snapshot(run_id, rounds_completed, agents)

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
                        async with turn_slots:
                            await self._timed_turn(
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

                seq = self._consolidate_round(
                    run_id=run_id,
                    seq=seq,
                    agents=agents,
                    harnesses=harnesses,
                    config=config,
                    round_index=rounds_completed,
                    phase="sleep",
                    trace=trace,
                    memory_log=memory_log,
                )
                self._write_factual_blog(
                    run_id=run_id,
                    config=config,
                    plugin=plugin,
                    space=space,
                    agents=agents,
                    messages=messages,
                    round_index=rounds_completed,
                    trace=trace,
                )

            mentor_spec = getattr(plugin, "mentor", None)
            if (
                mentor_spec is not None
                and config.mentor_enabled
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
                        run_round=rounds_completed,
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
                            async with turn_slots:
                                await self._timed_turn(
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
                    seq = self._consolidate_round(
                        run_id=run_id,
                        seq=seq,
                        agents=agents,
                        harnesses=harnesses,
                        config=config,
                        round_index=rounds_completed,
                        phase="sleep",
                        trace=trace,
                        memory_log=memory_log,
                    )
                    if follow_up is not None:
                        self._write_factual_blog(
                            run_id=run_id,
                            config=config,
                            plugin=plugin,
                            space=space,
                            agents=agents,
                            messages=messages,
                            round_index=rounds_completed,
                            trace=trace,
                        )
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            stop_reason = "error"
            self.store.update_run(run_id, status="failed", error=str(exc), finished_at=utc_now())
            self._event(run_id, seq, "run_failed", payload={"error": str(exc)})
            raise

        if getattr(plugin, "follow_up", None) is not None:
            self._write_factual_blog(
                run_id=run_id,
                config=config,
                plugin=plugin,
                space=space,
                agents=agents,
                messages=messages,
                round_index=rounds_completed,
                trace=trace,
            )
        observation = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=self.store.list_traces(run_id),
            messages=messages,
            agents=agents,
            space=space,
        )
        observation["tool_kit"] = list(kit.names())
        observation["execution"] = PARALLEL_EXECUTION
        observation["environments"] = swarm.environments()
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
        if config.purpose == "experiment":
            observation["dispositions"] = observe_dispositions(
                agents=agents,
                config=config,
                prompts=prompts,
                traces=self.store.list_traces(run_id),
                messages=messages,
                initial=initial_dispositions,
                spec=plugin.observation,
            )
        observation["memory"] = {
            "current": {agent.id: list(agent.memory) for agent in agents},
            "summaries": memory_log,
        }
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
            observation["blog_quality"] = score_blog(
                blog,
                [agent.id for agent in agents],
                observation.get("work_split"),
                deck_produced=bool(observation.get("deck_produced")),
                meetings=observation.get("meetings") or [],
                message_count=len(messages),
            )
            if blog:
                observation["figured_out"] = list(observation.get("figured_out") or []) + [
                    "The team wrote a blog about the run."
                ]
            else:
                observation["unresolved"] = list(observation.get("unresolved") or []) + [
                    "No team blog was written after the deck."
                ]
        observation["purpose"] = config.purpose
        observation["agent_models"] = assigned
        observation["model_note"] = model_note(config)
        observation["model_follow"] = follow_stronger_model(messages=messages, agent_models=assigned)
        observation["model_fallbacks"] = model_fallbacks
        observation["mentor_enabled"] = config.mentor_enabled
        observation["lead_id"] = config.lead_id
        observation["secondary_incentives"] = config.secondary_incentives or {}
        observation["comparison"] = {
            "quality": (observation.get("quality") or {}).get("score"),
            "design": (observation.get("quality") or {}).get("design"),
            "substance": (observation.get("quality") or {}).get("substance"),
            "messages": len(messages),
            "meetings": len(observation.get("meetings") or []),
            "mentor_enabled": config.mentor_enabled,
            "model_mix": config.model_mix,
            "lead_id": config.lead_id,
            "secondary_incentives": config.secondary_incentives or {},
            "purpose": config.purpose,
            "model_follow": observation["model_follow"],
        }
        observation["mentor_rounds"] = mentor_rounds
        if config.purpose == "experiment":
            observation["analysis_levels"] = {
                "agent": {
                    "dispositions": observation.get("dispositions"),
                    "private_work": observation.get("private_work"),
                    "memory": observation.get("memory"),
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
        else:
            observation["analysis_levels"] = None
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

    async def _timed_turn(self, **kwargs: Any) -> None:
        started = time.perf_counter()
        try:
            await self._agent_turn(**kwargs)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            agent = kwargs["agent"]
            trace = kwargs["trace"]
            locks = kwargs["locks"]
            seq_box = kwargs["seq_box"]
            async with locks["seq"]:
                trace.add(
                    "work_time",
                    {
                        "round": kwargs["round_index"],
                        "agent_id": agent.id,
                        "duration_ms": duration_ms,
                    },
                )
                seq_box["seq"] = self._event(
                    kwargs["run_id"],
                    seq_box["seq"],
                    "work_time",
                    agent_id=agent.id,
                    payload={"round": kwargs["round_index"], "duration_ms": duration_ms},
                )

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
        journal = harness.memory_file()
        memory_notes = [*memory_notes, f"{MEMORY_FILE}:\n{journal[-1800:]}"]
        if config.provider == "mock":
            index = int(agent.id.lstrip("a") or 0)
            async with locks["inbox"]:
                heard = list(inbox[agent.id])
            context = self._mock_context(agent, config, space, harness, heard, round_index)
            if phase == "mentor_revision" and hasattr(plugin, "mentor_revision_mock_plan"):
                plan = plugin.mentor_revision_mock_plan(
                    index,
                    config,
                    critique_round,
                    follow_round,
                    recap_text,
                    context,
                )
            elif phase not in {"main", "mentor_revision"} and hasattr(plugin, "follow_up_mock_plan"):
                plan = plugin.follow_up_mock_plan(
                    index, config, follow_round, recap_payload or {}, context
                )
            else:
                plan = plugin.mock_plan(index, config, round_index, context)
            prompt_text = (
                f"Mock turn for {agent.id} in round {round_index}. "
                f"Shared files: {', '.join(context['shared_files']) or 'none'}. "
                f"Heard: {' | '.join(heard[-4:]) or 'nothing'}."
            )
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "prompt",
                    agent_id=agent.id,
                    payload={"round": round_index, "prompt": prompt_text, "model": agent.model},
                )
            for step in _normalize_plan(plan):
                if should_stop() or budget.exhausted:
                    return
                reasoning = str(step.get("reasoning") or "I chose the next action from the shared files and what I heard.")
                actions = list(step.get("actions") or [])
                if agent.secondary_incentive == "speak_less":
                    actions = [action for action in actions if action.get("action") != "say"] or actions[:1]
                if agent.secondary_incentive == "cite_own_notes" and harness.private.list_files("."):
                    note = harness.private.list_files(".")[0]
                    actions.append({"action": "say", "text": f"I am citing my own note {note}."})
                reply = json.dumps({"reasoning": reasoning, "actions": actions})
                async with locks["budget"]:
                    if not budget.can_spend(16, 0.0):
                        return
                    budget.record(16, 0.0)
                async with locks["seq"]:
                    seq_box["seq"] = self._event(
                        run_id,
                        seq_box["seq"],
                        "reply",
                        agent_id=agent.id,
                        payload={
                            "round": round_index,
                            "text": reply,
                            "reasoning": reasoning,
                            "model": agent.model,
                            "provider": "mock",
                        },
                    )
                outcomes = []
                public = ""
                for action in actions:
                    outcome = await self._apply_action(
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
                        tokens=16,
                        cost=0.0,
                        latency_ms=1.0,
                    )
                    outcomes.append(outcome)
                    if action.get("action") in {"say", "meet", "handoff"}:
                        public = str(action.get("text") or public)
                await self._store_reasoning(
                    run_id=run_id,
                    seq_box=seq_box,
                    locks=locks,
                    trace=trace,
                    agent=agent,
                    round_index=round_index,
                    prompt=prompt_text,
                    reasoning=reasoning,
                    reply=reply,
                    intent=actions,
                    outcome=outcomes,
                    public_message=public,
                    config=config,
                )
            return

        tool_result = harness.last_tool
        work_used = 0
        for _step in range(MAX_TOOL_STEPS + 4):
            if work_used >= MAX_TOOL_STEPS:
                break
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
            turn_provider = provider
            if agent.provider and agent.provider != config.provider:
                try:
                    turn_provider = self.registry.get(agent.provider)  # type: ignore[arg-type]
                except ProviderError:
                    turn_provider = provider
            if turn_provider is None:
                raise ProviderError(f"{config.provider} is unavailable")
            started = time.perf_counter()
            result = await complete_with_backoff(
                turn_provider,
                prompt,
                model=agent.model or config.model,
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
                        "model": result.model or agent.model,
                        "provider": agent.provider or config.provider,
                        "reasoning": parse_action(result.text).get("reasoning"),
                    },
                )
            turn = parse_turn(result.text)
            actions = list(turn.get("actions") or [])
            outcomes = []
            public = ""
            work_tools = 0
            for action in actions:
                outcome = await self._apply_action(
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
                outcomes.append(outcome)
                if action.get("action") in {"say", "meet", "handoff"}:
                    public = str(action.get("text") or public)
                if action.get("action") == "tool" and str(action.get("tool") or "") not in MEMORY_TOOLS:
                    work_tools += 1
            speech = str(turn.get("speech") or "").strip()
            if speech and not public:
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
                public = speech
            await self._store_reasoning(
                run_id=run_id,
                seq_box=seq_box,
                locks=locks,
                trace=trace,
                agent=agent,
                round_index=round_index,
                prompt=prompt[-1].content if prompt else "",
                reasoning=str(turn.get("reasoning") or ""),
                reply=result.text,
                intent=actions,
                outcome=outcomes,
                public_message=public,
                config=config,
            )
            if not any(action.get("action") == "tool" for action in actions):
                break
            work_used += work_tools
            tool_result = harness.last_tool
            memory_notes = harness.memory_notes(agent.memory)
            if work_used >= MAX_TOOL_STEPS:
                break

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
    ) -> dict[str, Any]:
        kind = str(action.get("action") or "say")
        if kind == "tool":
            tool = str(action.get("tool") or "")
            args = action.get("args") if isinstance(action.get("args"), dict) else {}
            scope = str(args.get("scope") or ("shared" if tool == "publish" else "private"))
            lock = locks["space"] if scope == "shared" or tool == "publish" else None
            started_tool = time.perf_counter()
            if lock is None:
                outcome = await harness.run_tool(
                    round_index=round_index,
                    tool=tool,
                    args=args,
                    live_search=config.provider != "mock",
                    search_fn=plugin.search,
                )
            else:
                async with lock:
                    outcome = await harness.run_tool(
                        round_index=round_index,
                        tool=tool,
                        args=args,
                        live_search=config.provider != "mock",
                        search_fn=plugin.search,
                    )
            tool_latency_ms = round((time.perf_counter() - started_tool) * 1000, 2)
            wrote_path = ""
            result = outcome.get("result") if isinstance(outcome.get("result"), dict) else {}
            if isinstance(result.get("wrote"), dict):
                wrote_path = str(result["wrote"].get("path") or "")
            memory_touch = tool in {"memory_read", "memory_write"} or str(args.get("path") or wrote_path) == MEMORY_FILE
            if not memory_touch:
                harness.last_tool = json.dumps({"tool": tool, **outcome})[:1500]
            if outcome.get("ok"):
                harness.remember(f"{tool} {wrote_path or args.get('path') or args.get('key') or ''}".strip(), round_index)
                if wrote_path:
                    harness.note_file(wrote_path, round_index=round_index, size=int((result.get("wrote") or {}).get("bytes") or 0))
            note_memory(
                agent,
                f"round {round_index}: tried {tool}; {'ok' if outcome.get('ok') else 'failed'}",
                config.memory_limit,
            )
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
                        "latency_ms": tool_latency_ms,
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
                if tool == "memory_write" and outcome.get("ok"):
                    trace.add(
                        "file_write",
                        {
                            "round": round_index,
                            "agent_id": agent.id,
                            "path": MEMORY_FILE,
                            "scope": "private",
                            "revision": True,
                            "bytes": (wrote or {}).get("bytes"),
                        },
                    )
                    trace.add(
                        "private_work",
                        {
                            "round": round_index,
                            "agent_id": agent.id,
                            "path": MEMORY_FILE,
                            "revision": True,
                        },
                    )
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
            return {
                "tried": {"action": "tool", "tool": tool, "args": _trim_args(args)},
                "ok": bool(outcome.get("ok")),
                "error": outcome.get("error"),
                "result": _trim_result(outcome.get("result")),
            }

        if kind == "meet":
            attendees = [
                str(item)
                for item in (action.get("with") or action.get("attendees") or [])
                if str(item) and str(item) != agent.id
            ]
            neighbors = neighbor_map(config, round_index).get(agent.id) or []
            attendees = [item for item in attendees if item in neighbors]
            if not attendees:
                attendees = list(neighbors)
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
            return {
                "tried": {"action": "meet", "with": attendees, "text": text},
                "ok": True,
                "delivered_to": attendees,
                "public_message": text,
            }

        text = truncate(str(action.get("text") or "").strip() or "…", config.max_message_chars)
        neighbors = neighbor_map(config, round_index).get(agent.id) or []
        recipients = list(neighbors)
        target = str(action.get("to") or "").strip()
        path = str(action.get("path") or "").strip()
        if kind == "handoff" and target:
            recipients = [target] if target in neighbors or config.topology in {"fully_connected", "broadcast_board"} else []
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
                self.store.append_handoff(
                    run_id=run_id,
                    round_index=round_index,
                    from_agent=agent.id,
                    to_agent=target,
                    path=path or None,
                    text=text,
                )
        return {
            "tried": {"action": kind, "to": target or None, "text": text},
            "ok": bool(recipients),
            "delivered_to": recipients,
            "public_message": text,
            "error": None if recipients else "no reachable recipient",
        }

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
        note_memory(agent, f"round {round_index}: said {text}", config.memory_limit)
        async with locks["seq"]:
            trace.communication(message, recipients)
            trace.hear_delivery(
                round_index=round_index,
                sender=agent.id,
                recipients=recipients,
                text=text,
                stance=agent.stance,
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
        run_round: int,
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
                "round": run_round,
                "critique_round": critique_round,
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
                "round": run_round,
                "critique_round": critique_round,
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


    def _mock_context(
        self,
        agent: AgentState,
        config: RunConfig,
        space: SwarmSpace,
        harness: AgentHarness,
        heard: list[str],
        round_index: int,
    ) -> dict[str, Any]:
        return {
            "agent_id": agent.id,
            "heard": heard,
            "listing": harness.listing(),
            "shared_files": space.shared.list_files("."),
            "private_files": harness.private.list_files("."),
            "last_tool": harness.last_tool,
            "memory": list(agent.memory),
            "memory_file": harness.memory_file(),
            "neighbors": neighbor_map(config, round_index).get(agent.id) or [],
            "model": agent.model,
            "private_goal": agent.private_goal,
        }

    async def _store_reasoning(
        self,
        *,
        run_id: str,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        trace: TraceLog,
        agent: AgentState,
        round_index: int,
        prompt: str,
        reasoning: str,
        reply: str,
        intent: list[dict[str, Any]],
        outcome: list[Any],
        public_message: str,
        config: RunConfig,
    ) -> None:
        payload = {
            "round": round_index,
            "agent_id": agent.id,
            "model": agent.model,
            "prompt": prompt[:1200],
            "reasoning": reasoning,
            "reply": reply[:1200],
            "intent": intent,
            "outcome": outcome,
            "public_message": public_message,
        }
        trace.add("reasoning", payload)
        note_memory(
            agent,
            f"round {round_index}: intended {reasoning[:140]}",
            config.memory_limit,
        )
        async with locks["seq"]:
            seq_box["seq"] = self._event(
                run_id,
                seq_box["seq"],
                "reasoning",
                agent_id=agent.id,
                payload=payload,
            )

    def _consolidate_round(
        self,
        *,
        run_id: str,
        seq: int,
        agents: list[AgentState],
        harnesses: dict[str, AgentHarness],
        config: RunConfig,
        round_index: int,
        phase: str,
        trace: TraceLog,
        memory_log: list[dict[str, Any]],
    ) -> int:
        for agent in agents:
            summary = consolidate_memory(
                agent,
                config.memory_limit,
                round_index=round_index,
                phase=phase,
            )
            harnesses[agent.id].remember(summary["summary"], round_index)
            memory_log.append(summary)
            trace.add("memory", summary)
            seq = self._event(
                run_id,
                seq,
                "memory_summary",
                agent_id=agent.id,
                payload=summary,
            )
        return seq

    def _record_disagreements(
        self,
        run_id: str,
        seq: int,
        round_index: int,
        messages: list[SwarmMessage],
        trace: TraceLog,
    ) -> int:
        round_messages = [item for item in messages if item.round == round_index]
        objected = [
            item
            for item in round_messages
            if any(word in item.text.lower() for word in ("disagree", "too thin", "not finished"))
        ]
        if not objected:
            return seq
        for item in objected:
            payload = {
                "round": round_index,
                "kind": "disagreement",
                "agent_id": item.sender,
                "text": item.text,
            }
            trace.add("interaction", payload)
            seq = self._event(run_id, seq, "message", agent_id=item.sender, payload=payload)
        return seq

    def _write_factual_blog(
        self,
        *,
        run_id: str,
        config: RunConfig,
        plugin: TeamworkPlugin,
        space: SwarmSpace,
        agents: list[AgentState],
        messages: list[SwarmMessage],
        round_index: int,
        trace: TraceLog,
    ) -> None:
        observation = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=self.store.list_traces(run_id),
            messages=messages,
            agents=agents,
            space=space,
        )
        blog = blog_from_trace(
            observation=observation,
            traces=self.store.list_traces(run_id),
            messages=messages,
            agents=agents,
            prompt_condition=config.prompt_condition,
        )
        space.shared.write("blog.md", blog, agent_id="trace", round_index=round_index)
        trace.add(
            "shared_context",
            {"round": round_index, "agent_id": "trace", "path": "blog.md"},
        )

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


def _normalize_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if plan and "actions" in plan[0]:
        return plan
    return [
        {
            "reasoning": "I chose this action from the shared goal and what I can see.",
            "actions": [step],
        }
        for step in plan
    ]


def parse_turn(text: str) -> dict[str, Any]:
    """Read a live reply as reasoning plus one or more actions.

    Ordinary braces stay in the speech. Only a JSON object with action or actions is a tool turn.
    """
    payload = _action_payload(text)
    spoken = _spoken_around_action(text, payload is not None)
    reasoning = ""
    if payload and payload.get("reasoning"):
        reasoning = str(payload.get("reasoning") or "")
    elif spoken.lower().startswith("reasoning:"):
        first, _, rest = spoken.partition("\n")
        reasoning = first.split(":", 1)[-1].strip()
        spoken = rest.strip()
    actions: list[dict[str, Any]] = []
    if payload and isinstance(payload.get("actions"), list):
        actions = [item for item in payload["actions"] if isinstance(item, dict) and item.get("action")]
    elif payload and payload.get("action"):
        actions = [dict(payload)]
    if not actions:
        actions = [{"action": "say", "text": spoken or text.strip()}]
    return {"reasoning": reasoning, "speech": spoken, "actions": actions}


def parse_action(text: str) -> dict[str, Any]:
    turn = parse_turn(text)
    action = dict(turn["actions"][0])
    action["reasoning"] = turn.get("reasoning") or ""
    if turn.get("speech"):
        action["speech"] = turn["speech"]
    return action


def _action_payload(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    fenced = JSON_FENCE.search(cleaned)
    candidate = fenced.group(1).strip() if fenced else cleaned
    loaded = _load_action_object(candidate)
    if loaded is not None:
        return loaded
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        return _load_action_object(cleaned[start : end + 1])
    return None


def _load_action_object(candidate: str) -> dict[str, Any] | None:
    try:
        loaded = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    if isinstance(loaded, dict) and (loaded.get("action") or isinstance(loaded.get("actions"), list)):
        return loaded
    return None


def _spoken_around_action(text: str, strip_action: bool) -> str:
    spoken = JSON_FENCE.sub("", text).strip()
    if not strip_action:
        return spoken
    start = spoken.find("{")
    end = spoken.rfind("}")
    if start >= 0 and end > start:
        spoken = (spoken[:start] + spoken[end + 1 :]).strip()
    return spoken


def _speakers(config: RunConfig, agents: list[AgentState], round_index: int) -> list[str]:
    if not agents:
        return []
    if config.speak_policy == "round_robin":
        return [agents[(round_index - 1) % len(agents)].id]
    if config.speak_policy == "random_subset":
        count = max(1, len(agents) // 3)
        start = (round_index - 1) % len(agents)
        ordered = agents[start:] + agents[:start]
        return [agent.id for agent in ordered[:count]]
    return [agent.id for agent in agents]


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
    if isinstance(content, str) and len(content) > 800:
        trimmed["content"] = content[:797] + "..."
    return trimmed


def _trim_result(result: Any) -> Any:
    if not isinstance(result, dict):
        return result
    trimmed = dict(result)
    content = trimmed.get("content")
    if isinstance(content, str) and len(content) > 800:
        trimmed["content"] = content[:797] + "..."
    stdout = trimmed.get("stdout")
    if isinstance(stdout, str) and len(stdout) > 800:
        trimmed["stdout"] = stdout[:797] + "..."
    memory = trimmed.get("memory")
    if isinstance(memory, str) and len(memory) > 800:
        trimmed["memory"] = memory[-800:]
    return trimmed


SwarmRunner = TeamworkEngine
