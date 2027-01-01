from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Callable
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from swarm_lab.experiments.artifact_review import REVIEW_ARTIFACT
from swarm_lab.experiments.plugin import TeamworkPlugin, annotate_observation, artifact_status, required_artifact_report
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.activations import OwnershipLost, Wait, local_study_clock
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.collaboration import CollaborationPort, LocalMessageBoard
from swarm_lab.harness.scheduler import ScheduleEvent, TurnAssignment
from swarm_lab.harness import repair
from swarm_lab.harness.disputes import PanelJob, label_passages, plan_panels
from swarm_lab.harness.agent_turn import (
    MAX_INVALID_REPLIES,
    ActionCall,
    AdmittedReply,
    CompletionCall,
    ContextSnapshot,
    EventKind,
    PromptInput,
    StopReason,
    TurnPorts,
    TurnPersistence,
    TurnProfile,
    TurnRequest,
    TurnResult,
    supplied_refs,
    visible_refs,
    delivered_cursor,
    message_inputs,
    step_limit_event,
    extract_action_objects,
    parse_actions,
)
from swarm_lab.harness.agents import agent_id
from swarm_lab.harness.artifact_provenance import TRACE_RECAP_PATH, blog_artifacts
from swarm_lab.harness.primitives import PARALLEL_EXECUTION
from swarm_lab.harness.swarm_harness import SwarmHarness
from swarm_lab.harness.layout import storage_layout
from swarm_lab.harness.budget import Budget, strict_capstone, token_cost
from swarm_lab.harness.interactions import ACTION_KINDS, normalize_interaction
from swarm_lab.harness.memory import MEMORY_FILE, consolidate_memory, note_memory, record_tool_memory
from swarm_lab.harness.effects import record_action_effect
from swarm_lab.harness.models import (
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
from swarm_lab.harness.policy import complete_admitted, is_generation_timeout, truncate, validate_counted_luna
from swarm_lab.harness.context import (
    CRITIQUE_CHARS,
    LISTING_CHARS,
    RECAP_CHARS,
    bound_heard,
    bound_text,
    bound_tool_result,
    bound_turn_results,
    change_notice,
    fit_messages,
    latest_teammate_updates,
    summarize_memory,
)
from swarm_lab.harness.recap import build_run_recap, shared_activity, trace_recap_markdown
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.study_scheduler import (
    BETWEEN_PHASES,
    CHECKPOINT_VERSION,
    FENCED_PHASE,
    IndependentStudyScheduler,
    PhaseProgress,
    StudyPhase,
    lock_study,
)
from swarm_lab.harness.tools import resolve_agent_tool_scope, run_agent_tool  # noqa: F401 - tests and older callers
from swarm_lab.harness.topologies import neighbors_for_agent
from swarm_lab.harness.trace import TraceLog
from swarm_lab.harness.work_board import WORK_UPDATE, WORK_WAIT, wait_from_outcome, work_topic
from swarm_lab.harness.team_speakers import main_participation as _main_participation, speakers as _speakers
from swarm_lab.harness.types import AgentState, RunConfig, RunMetrics, SwarmEvent, SwarmMessage
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.base import ChatProvider, ProviderError
from swarm_lab.providers.luna_responses import LUNA_MODEL
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage
from swarm_lab.harness.review_policy import active_criteria, policy_for

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
MAX_TOOL_STEPS = 12
MEMORY_TOOLS = {"memory_read", "memory_write"}


def _search_note_text(result: dict[str, Any], *, agent_id: str, shared: bool) -> str | None:
    hits = result.get("hits") if isinstance(result.get("hits"), list) else []
    if not hits:
        return None
    lines = [
        f"# Search hits for {result.get('query') or ''}".rstrip(),
        f"source: {result.get('source') or 'unknown'}",
        f"searcher: {agent_id}",
        (
            "These hits are on the shared board. Teammates can read this file. "
            "The listing shows the path and author; bodies stay out of the prompt until a read."
            if shared
            else "These hits are also kept in your private search file."
        ),
        "",
    ]
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        title = str(hit.get("title") or "untitled")
        url = str(hit.get("url") or "")
        snippet = str(hit.get("snippet") or "")
        lines.append(f"- {title} — {url}".rstrip(" —"))
        if snippet:
            lines.append(f"  {snippet}")
    return "\n".join(lines) + "\n"


def _store_private_search(space: SwarmSpace, agent_id: str, round_index: int, result: dict[str, Any]) -> str | None:
    """Keep successful search hits in a private file the searcher can reopen."""
    text = _search_note_text(result, agent_id=agent_id, shared=False)
    if text is None:
        return None
    path = "search/last.md"
    try:
        space.agent(agent_id).write(path, text, agent_id=agent_id, round_index=round_index)
    except (OSError, ValueError):
        return None
    return path


def _store_shared_search(space: SwarmSpace, agent_id: str, round_index: int, result: dict[str, Any]) -> str | None:
    """Publish search hits on the shared board, attributed to the searcher."""
    text = _search_note_text(result, agent_id=agent_id, shared=True)
    if text is None:
        return None
    path = f"search/{agent_id}.md"
    try:
        space.shared.write(path, text, agent_id=agent_id, round_index=round_index)
        space.mark_seen(agent_id, path)
    except (OSError, ValueError):
        return None
    return path


def _canonical_artifact_text(plugin: TeamworkPlugin, space: SwarmSpace) -> str | None:
    select = getattr(plugin, "canonical_artifact", None)
    if callable(select):
        row = select(space)
        if isinstance(row, dict):
            text = row.get("text")
            return None if text is None else str(text)
    return space.shared.artifact(tuple(plugin.observation.artifact_names))


def _last_shared_writer(space: SwarmSpace, path: str) -> str | None:
    from swarm_lab.harness.coordination import last_writer

    return last_writer(space, path)


def read_shared_brief_safe(space: SwarmSpace) -> dict[str, Any]:
    from swarm_lab.harness.coordination import read_shared_brief

    return read_shared_brief(space)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _can_wait_for_work(config: RunConfig, phase: str, tick: int, has_next_turn: bool = True) -> bool:
    return config.scheduling == "independent" and phase == "main" and tick < config.rounds and has_next_turn


def _work_wake_notice(wake: dict[str, Any] | None) -> str:
    if wake is None:
        return ""
    _, _, item = wake["topic"].partition(":")
    revision = wake["revision"]
    if revision is None:
        return f"Work wait expired for item #{item} after revision {wake['after_revision']}."
    return f"Work item #{item} reached revision {revision}. Use work_list with id {item} to read its current state."


def phase_rounds(config: RunConfig, plugin: TeamworkPlugin) -> tuple[int, int, int]:
    """Blog rounds, mentor critiques, and revision rounds. Unset config keeps the plugin default."""
    follow_up = getattr(plugin, "follow_up", None)
    mentor = getattr(plugin, "mentor", None)
    blog = int(config.blog_rounds or (follow_up.rounds if follow_up is not None else 0) or 0)
    critiques = 0
    revisions = 0
    if mentor is not None and config.mentor_enabled:
        critiques = int(config.mentor_critique_rounds or mentor.critique_rounds or 0)
        revisions = int(config.mentor_revision_rounds or mentor.revision_rounds or 0)
    return blog, critiques, revisions


def validate_strict_backends(config: RunConfig, registry: ProviderRegistry) -> None:
    if not strict_capstone(config):
        if config.provider != "mock" and config.agent_models:
            models = assign_agent_models(config, [agent_id(index) for index in range(config.n_agents)])
            for backend in {provider_for_model(name, config.provider) for name in models.values()}:
                registry.get(backend)
        return
    assignments = assign_agent_models(config, [agent_id(index) for index in range(config.n_agents)])
    backends = {
        (provider_for_model(model, config.provider), model, config.max_tokens)
        for model in assignments.values()
    }
    if config.mentor_enabled:
        backend, model, _ = choose_mentor_backend(registry, run_provider=config.provider, run_model=config.model)
        if backend != "mock":
            backends.add((backend, model, max(config.max_tokens, 400)))
    for backend, model, output in sorted(backends, key=str):
        provider = registry.get(backend)
        if config.luna_responses and backend == "openai" and model == LUNA_MODEL:
            validate_counted_luna(provider, output)
            # The exact input is not known at run creation. Each attempt must
            # obtain its own provider count and reserve it before generation.
            if output >= config.budget_tokens:
                raise ProviderError("Token budget cannot admit a counted Luna Responses attempt")
            continue
        bound = getattr(provider, "strict_bound", None)
        limit = bound(model, output) if callable(bound) else None
        if not callable(getattr(provider, "complete_once", None)) or type(limit) is not int or limit <= 0:
            raise ProviderError(f"No verified single-attempt token bound for {backend}/{model}")
        if limit > config.budget_tokens:
            raise ProviderError(f"Token budget cannot admit a verified {backend}/{model} attempt")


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
        resume_checkpoint: dict[str, Any] | None = None,
        ownership: BinaryIO | None = None,
        stop_event: asyncio.Event | None = None,
    ) -> tuple[str, RunMetrics]:
        if config.scheduling == "independent" and ownership is None:
            with lock_study(self.workspace_root / run_id) as held:
                return await self.run(
                    run_id, config, should_stop=should_stop, plugin=plugin,
                    resume_checkpoint=resume_checkpoint, ownership=held, stop_event=stop_event,
                )
        budget = Budget(config)
        trace = TraceLog(self.store, run_id)
        try:
            with ExitStack() as cleanup:
                return await self._run(
                    run_id, config, should_stop=should_stop, plugin=plugin, budget=budget, trace=trace,
                    cleanup=cleanup, resume_checkpoint=resume_checkpoint, stop_event=stop_event,
                )
        except (Exception, asyncio.CancelledError) as exc:
            cancelled = isinstance(exc, asyncio.CancelledError)
            status = "stopped" if cancelled else "failed"
            reason = "provider_error" if isinstance(exc, ProviderError) else "error"
            if isinstance(exc, OwnershipLost):
                reason = "activation_ownership_lost"
            if budget.bound_violated:
                reason = "provider_bound_violation"
            if cancelled:
                reason = "cancelled"
            snapshot = budget.snapshot()
            finished_at = utc_now()
            self.store.update_run(
                run_id,
                status=status,
                finished_at=finished_at,
                stop_reason=reason,
                error=None if cancelled else str(exc),
                budget=snapshot,
                terminal_event=SwarmEvent(
                    seq=self.store.next_seq(run_id), run_id=run_id, ts=finished_at,
                    kind="run_stopped" if cancelled else "run_failed",
                    payload={"status": status, "stop_reason": reason, "budget": snapshot.model_dump(), "error": str(exc)},
                ),
            )
            raise

    async def _run(
        self,
        run_id: str,
        config: RunConfig,
        *,
        should_stop: Callable[[], bool],
        plugin: TeamworkPlugin | None,
        budget: Budget,
        trace: TraceLog,
        cleanup: ExitStack,
        resume_checkpoint: dict[str, Any] | None,
        stop_event: asyncio.Event | None,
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
            if agent.provider == "mistral" and config.provider != "mock" and not budget.strict_tokens:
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
        independent = config.scheduling == "independent"
        worker_backend = "durable_sqlite" if independent else "local"
        positions = dict.fromkeys((agent.id for agent in agents), 0)
        phase_progress = None
        if resume_checkpoint is not None:
            if not independent or resume_checkpoint["config"] != config.model_dump(mode="json"):
                raise ValueError("Checkpoint configuration differs from the resolved independent run")
            restored = [AgentState.model_validate(item) for item in resume_checkpoint["agents"]]
            if [agent.id for agent in restored] != list(positions):
                raise ValueError("Checkpoint identities differ from the study team")
            agents = restored
            assigned = resume_checkpoint["assigned_models"]
            model_fallbacks = resume_checkpoint["model_fallbacks"]
            positions = resume_checkpoint["positions"]
            budget.restore(resume_checkpoint["budget"])
            if saved_phase := resume_checkpoint.get("phase_progress"):
                phase_progress = PhaseProgress.model_validate(saved_phase)
        space = SwarmSpace(self.workspace_root / run_id, [agent.id for agent in agents])
        policy = config.context_policy
        if policy.project_board or policy.share_trials or policy.trial_snapshot or policy.peer_critique:
            from swarm_lab.harness.project import Project
            space.project = Project(config, plugin, space.private)
        if config.context_policy.track_changes:
            from swarm_lab.harness.changes import ChangeRequests
            state = resume_checkpoint["workspace"]["changes"] if resume_checkpoint else None
            space.changes = ChangeRequests(state)
        participation = _main_participation(config, agents) if independent else {}
        execution = {
            **PARALLEL_EXECUTION, "scheduling": config.scheduling,
            "worker_backend": worker_backend, "phase_barriers": True,
        }
        if independent and (resume_checkpoint is None or resume_checkpoint.get("sparse_participation") is True):
            planned = sum(map(len, participation.values()))
            execution["main_turns_planned"] = planned
            execution["main_slots_omitted"] = len(agents) * config.rounds - planned
        clock = local_study_clock() if independent else time.time
        swarm = SwarmHarness(space, agents, config, plugin, documents=self.store.context_documents(run_id), clock=clock)
        cleanup.callback(swarm.close)
        kit = swarm.kit
        harnesses = swarm.harnesses
        seq = self.store.next_seq(run_id)
        messages: list[SwarmMessage] = []
        def board_history(name: str):
            spec = kit.get(name)
            if spec is None or spec.scope != "shared" or spec.effect != "board":
                raise ValueError("Only shared board tools may supply public receipts")
            return self.store.board_history(run_id, name)

        space.board_history = board_history
        space.inbox_page = lambda who, offset: self.store.list_messages(
            run_id, recipient=who, newest_first=True, offset=offset, limit=4)
        channel = LocalMessageBoard(
            [agent.id for agent in agents], run_id=run_id, history_limit=config.history_limit,
            record=self.store.append_message,
            tag_messages=config.provider != "mock",
        )
        if resume_checkpoint is not None:
            channel.restore(resume_checkpoint["inboxes"])
            messages = self.store.list_messages(run_id, delivery_order=True)
            if len(messages) != resume_checkpoint["message_count"]:
                raise ValueError("Message log differs from the sealed checkpoint")
            workspace = resume_checkpoint["workspace"]
            space.claims = workspace["claims"]
            space.seen = workspace["seen"]
            space.shared_reads = workspace.get("shared_reads", {})
            space.received = workspace["received"]
            space.searches = workspace["searches"]
            for identity, saved in resume_checkpoint["harnesses"].items():
                harness = swarm.harness(identity)
                harness.last_tool = saved["last_tool"]
                harness.pending_edit = saved.get("pending_edit")
                harness.read_decision = saved.get("read_decision", {})
                harness.last_inspect = saved["last_inspect"]
                harness.read_shared_paths = set(saved["read_shared_paths"])
        resume_phase = phase_progress.next_phase if phase_progress else None
        summarize_main = resume_phase in {None, "main_summary"}
        rounds_completed = phase_progress.rounds_completed if phase_progress else 0
        stop_reason = "rounds_completed"
        status = "completed"
        mentor_rounds = phase_progress.mentor_rounds if phase_progress else []
        locks = {
            "seq": asyncio.Lock(),
            "space": asyncio.Lock(),
            "budget": asyncio.Lock(),
        }
        memory_log = phase_progress.memory_log if phase_progress else []

        seq_box = {"seq": seq}
        agent_index = {agent.id: agent for agent in agents}

        criteria = active_criteria(plugin, staged=config.staged_review, panel=config.panel_source)

        def contributions_met():
            return space.contributions is None or space.contributions.report()["met"]

        def submission_progress():
            if space.contributions is None:
                return {}
            report = space.contributions.report()
            return {"contributions": {k: report[k] for k in ("eligible", "submitted", "minimum", "met")}}

        def review_state():
            from swarm_lab.harness.acceptance import evaluate

            return evaluate(criteria, space, self.store.review_receipts(run_id), required_artifact_report(plugin, space),
                            constraints=config.output_constraints, panel_size=config.dispute_panel_size, policy=policy_for(plugin))

        def ready_to_finish():
            # Only a study with an explicit objective check may close without a review checklist.
            if criteria:
                return review_state()["accepted"] and contributions_met()
            return bool(getattr(plugin, "stop_on_valid_artifact", False)
                        and contributions_met() and required_artifact_report(plugin, space)["ok"])

        # Only an explicit, objective document contract may close inside a turn.
        # Review and response protocols keep their scheduled decision points.
        early_check = (getattr(plugin, "stop_on_valid_artifact", False) and not criteria
                       and not config.context_policy.response_round and not config.context_policy.final_check
                       and not config.final_writer)

        def refresh_completion() -> None:
            nonlocal converged
            # Recheck the current version even if an earlier write passed. Already
            # admitted replies can contain multiple actions or a later revision.
            converged = ready_to_finish()

        def stop_turn() -> bool:
            return should_stop() or converged

        async def dispatch(assignment: TurnAssignment) -> str | Wait:
            harness = swarm.harness(assignment.agent_id)
            try:
                return await self._timed_turn(
                    run_id=run_id, config=config, plugin=plugin,
                    agent=agent_index[assignment.agent_id], agents=agents,
                    round_index=assignment.tick, space=space,
                    harness=harness, channel=channel,
                    messages=messages, trace=trace, budget=budget, provider=provider,
                    seq_box=seq_box, locks=locks,
                    should_stop=stop_turn if early_check and assignment.phase == "main" else should_stop,
                    after_tool=refresh_completion if early_check and assignment.phase == "main" else None,
                    phase=assignment.phase, **assignment.context,
                )
            finally:
                harness.store.release()

        async def dispatch_round(assignment: TurnAssignment) -> str:
            outcome = await dispatch(assignment)
            if isinstance(outcome, Wait):
                raise RuntimeError("A synchronized phase returned a board wait")
            return outcome

        def record_schedule(event: ScheduleEvent) -> None:
            item = event.assignment
            payload = {
                "round": item.tick, "agent_id": item.agent_id, "phase": item.phase,
                "stage": event.stage, "outcome": event.outcome,
                "queue_ms": event.queue_ms, "duration_ms": event.duration_ms,
                "assignment_id": f"{item.phase}.{item.tick}.{item.agent_id}",
                "scheduling": config.scheduling,
            }
            if "token_allowance" in item.context:
                payload["token_allowance"] = item.context["token_allowance"]
            if item.context.get("review_stage"):
                payload["review_stage"] = item.context["review_stage"]
            if job := item.context.get("repair_job"):
                payload["targets"] = [t.summary() for t in job.targets]
                if isinstance(job, repair.ReserveAssignment):
                    payload["reserve_review"] = True
            if event.detail:
                payload["detail"] = event.detail
            trace.add("agent_turn", payload)
            seq_box["seq"] = self._event(
                run_id, seq_box["seq"], "agent_turn", agent_id=item.agent_id, payload=payload,
            )

        scheduler = swarm.scheduler(dispatch_round, on_event=record_schedule)
        converged = False

        def stop_scheduling() -> bool:
            return should_stop() or budget.exhausted or converged

        activation_store: ActivationStore | None = None
        main_completed = (resume_checkpoint or {}).get("completed_main_steps", min(positions.values(), default=0))

        def snapshot(ticks: dict[str, int]) -> dict[str, Any]:
            return {
                "config": config.model_dump(mode="json"), "agents": [agent.model_dump(mode="json") for agent in agents],
                "assigned_models": assigned, "model_fallbacks": model_fallbacks, "positions": ticks,
                "completed_main_steps": main_completed,
                "budget": budget.checkpoint(), "inboxes": channel.checkpoint(), "message_count": len(messages),
                "capability_fingerprint": swarm.capability_fingerprint,
                "workspace": {"claims": space.claims, "seen": space.seen, "shared_reads": space.shared_reads,
                              **({"changes": space.changes.checkpoint()} if space.changes else {}),
                              "received": space.received, "searches": space.searches},
                "harnesses": {identity: {
                    "last_tool": harness.last_tool, "last_inspect": harness.last_inspect,
                    "pending_edit": harness.pending_edit, "read_decision": harness.read_decision,
                    "read_shared_paths": sorted(harness.read_shared_paths),
                } for identity, harness in harnesses.items()},
            }

        def save_phase(next_phase: StudyPhase, **blog_progress: Any) -> None:
            if activation_store is None or status != "completed" or stop_scheduling():
                return
            progress = PhaseProgress(
                next_phase=next_phase, rounds_completed=rounds_completed, mentor_rounds=mentor_rounds,
                memory_log=memory_log, **blog_progress,
            )
            if not activation_store.seal_checkpoint(run_id, BETWEEN_PHASES, {
                **snapshot(positions), "version": CHECKPOINT_VERSION,
                "sparse_participation": resume_checkpoint is None or resume_checkpoint.get("sparse_participation") is True,
                "phase_progress": progress.model_dump(mode="json"),
            }):
                raise RuntimeError("Cannot seal a phase while activations are unsettled")

        def fence_phase() -> None:
            if activation_store is not None and not activation_store.seal_checkpoint(run_id, FENCED_PHASE, {}):
                raise RuntimeError("Cannot start phase work while activations are unsettled")

        provider: ChatProvider | None = None
        if config.provider != "mock":
            provider = self.registry.get(config.provider)

        if resume_checkpoint is not None:
            recovery = {"agent_ticks": positions, "worker_backend": worker_backend}
            if phase_progress is not None:
                recovery.update(next_phase=resume_phase, rounds_completed=rounds_completed)
            if "turn_cursor" in resume_checkpoint:
                recovery["action_cursor"] = {
                    "agent_id": resume_checkpoint["owner"]["agent_id"], "tick": resume_checkpoint["tick"],
                    "step": resume_checkpoint["turn_cursor"]["step"],
                    "acknowledged_actions": resume_checkpoint["turn_cursor"]["next_action"],
                }
            seq = self._event(run_id, seq, "run_resumed", payload=recovery)
        else:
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
                    "execution": execution,
                    "tool_kit": list(kit.names()),
                    "capability_fingerprint": swarm.capability_fingerprint,
                    **({"context_documents": swarm.context_manifest} if swarm.context_manifest else {}),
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
            if independent:
                activation_store = ActivationStore(space.root / "activations.sqlite", clock=clock)
                cleanup.callback(activation_store.close)
            if activation_store is not None and phase_progress is None:
                if resume_checkpoint is None:
                    seq = self._event(
                        run_id, seq, "round_started",
                        payload={"round": 1, "speakers": _speakers(config, agents, 1), "parallel": True,
                                 "scheduling": "independent", "clock": "agent-local"},
                    )
                seq_box["seq"] = seq

                def progress(positions: dict[str, int], completed: int) -> None:
                    nonlocal main_completed, rounds_completed, converged
                    if completed <= main_completed:
                        return
                    main_completed = completed
                    converged = ready_to_finish()
                    rounds_completed = completed
                    self.store.save_snapshot(run_id, completed, agents)
                    seq_box["seq"] = self._event(
                        run_id, seq_box["seq"], "round_ended",
                        payload={"round": completed, "scheduling": "independent",
                                 **submission_progress(),
                                 "clock": "agent-local", "agent_ticks": positions,
                                 "budget": budget.snapshot().model_dump()},
                    )

                durable = IndependentStudyScheduler(
                    activation_store, run_id, concurrency=config.concurrency, ticks=config.rounds,
                    dispatch=dispatch, participation=participation,
                    final_barrier=config.context_policy.final_barrier, max_turn_lead=config.max_turn_lead,
                    should_stop=stop_scheduling, record=record_schedule, on_progress=progress, snapshot=snapshot,
                    save_turn_cursors=lambda: config.provider != "mock" and plugin.turn_protocol == "actions" and not budget.exhausted,
                    stop_event=stop_event,
                )
                swarm.work_board.on_revision = durable.signal
                positions = await durable.run(positions, resume_checkpoint=resume_checkpoint)
                seq = seq_box["seq"]
                # A terminal checkpoint may contain partially completed local ticks.
                rounds_completed = max(positions.values(), default=0)
            if independent and summarize_main:
                fence_phase()
                self.store.save_snapshot(run_id, rounds_completed, agents)
                if should_stop():
                    status, stop_reason = "stopped", "stopped_by_user"
                elif budget.exhausted:
                    status, stop_reason = "budget_exhausted", budget.reason or "budget exhausted"

            main_ticks = range(1, config.rounds + 1) if config.scheduling == "rounds" else ()
            draft_attempts: dict[str, set[str]] = {}
            for round_index in main_ticks:
                if should_stop():
                    status = "stopped"
                    stop_reason = "stopped_by_user"
                    break
                if budget.exhausted:
                    status = "budget_exhausted"
                    stop_reason = budget.reason or "budget exhausted"
                    break

                if space.project and space.project.trials:
                    space.project.trials.begin_round(config, space.private, round_index)
                space.expire_unused_claims(round_index)
                speakers = _speakers(config, agents, round_index)
                batches = [("", speakers)]
                review_round = config.rounds - config.repair_rounds
                cycle = None
                response_batches = {}
                if config.context_policy.peer_critique and round_index == config.work_rounds - 1:
                    grants = {who: swarm.harness(who).permissions for who in speakers}
                    space.project.assign(config, space.shared, speakers, grants)
                if config.context_policy.final_check and round_index == config.rounds:
                    grants = {who: swarm.harness(who).permissions for who in speakers}
                    space.project.final.freeze(config, space.project, space.shared, grants, required_artifact_report(plugin, space))
                    speakers = list(space.project.final.jobs)
                    batches = [("final_check", speakers)] if speakers else []
                elif config.context_policy.response_round and round_index == config.work_rounds:
                    owners, others = space.changes.response_batches(speakers, space.shared)
                    response_batches = {"authors": owners, "remaining": others}
                    batches = [("", batch) for batch in (owners, others) if batch]
                elif config.panel_source:
                    from swarm_lab.harness.panel_replay import import_case
                    import_case(self.store, self.workspace_root, config, criteria, space.shared, trace)
                    before = review_state()
                    permissions = {who: swarm.harness(who).permissions for who in speakers}
                    occupied, corrections, blocked = set(), {}, {}
                    cycle = {"index": 1, "before": repair.summary(before), "blocked": blocked,
                             "panel_size": config.dispute_panel_size, "source": config.panel_source}
                    batches = [("panel", [])]
                elif criteria and config.staged_review and round_index >= review_round:
                    permissions = {who: swarm.harness(who).permissions for who in speakers}
                    if round_index == review_round:
                        from swarm_lab.harness.acceptance import review_batches
                        batches = review_batches(speakers, review_state(), permissions, leads=config.file_leads)
                    else:
                        before = review_state()
                        corrections, blocked = repair.plan_corrections(
                            before, permissions, leads=config.file_leads, previous_drafts=draft_attempts)
                        cycle = {"index": round_index - review_round, "before": repair.summary(before),
                                 "blocked": blocked}
                        waves = repair.correction_batches(corrections, policy_for(plugin))
                        cycle["correction_batches"] = waves
                        batches = [("correct", wave) for wave in waves] + [("recheck", [])]
                        occupied = set(corrections)
                        if config.dispute_panel_size and round_index == config.rounds:
                            batches.append(("panel", []))
                            cycle["panel_size"] = config.dispute_panel_size
                        batches.append(("reserve", []))
                elif config.final_writer and round_index == config.rounds:
                    batches = [("peers", [who for who in speakers if who != config.final_writer]),
                               ("final_writer", [config.final_writer])]
                seq = self._event(
                    run_id,
                    seq,
                    "round_started",
                    payload={
                        "round": round_index,
                        "speakers": speakers,
                        "review_batches": dict(batches) if len(batches) > 1 and not cycle and not config.final_writer and not response_batches else {},
                        **({"response_batches": response_batches} if response_batches else {}),
                        **({"final_checks": space.project.final.report(space.shared)}
                           if config.context_policy.final_check and round_index == config.rounds else {}),
                        **({"critique_assignments": space.project.assignments}
                           if config.context_policy.peer_critique and round_index == config.work_rounds - 1 else {}),
                        **({"final_batches": dict(batches)} if config.final_writer and round_index == config.rounds else {}),
                        **({"repair_cycle": cycle} if cycle else {}),
                        "parallel": True,
                    },
                )
                seq_box = {"seq": seq}

                remaining_speakers = len(speakers)
                for stage, batch in batches:
                    jobs = {}
                    if cycle:
                        jobs = corrections
                        if stage == "recheck":
                            if stop_scheduling():
                                break
                            jobs, unavailable = repair.plan_rechecks(before, review_state(), permissions, corrections)
                            primary_checks = jobs
                            blocked.update(unavailable)
                            batch = list(jobs)
                            occupied.update(batch)
                            remaining_speakers = len(batch)
                            if cycle.get("panel_size"):
                                remaining_speakers += min(len(speakers) - len(occupied), cycle["panel_size"])
                        if stage == "panel":
                            if stop_scheduling():
                                break
                            jobs, unavailable = plan_panels(review_state(), permissions, occupied,
                                cycle["panel_size"], {a.id: a.provider for a in agents})
                            blocked.update(unavailable)
                            batch = list(jobs)
                            occupied.update(batch)
                            remaining_speakers = len(batch)
                        if stage == "reserve":
                            if stop_scheduling():
                                break
                            jobs = repair.plan_uncovered(review_state(), permissions, occupied, primary_checks)
                            stage = "recheck"
                            batch = list(jobs)
                            remaining_speakers = len(batch)
                        if not batch:
                            continue
                    assignment_context = {"review_stage": stage} if stage and not config.final_writer else {}
                    if config.context_policy.pace_tokens and remaining_speakers:
                        from swarm_lab.harness.context import turn_allowance
                        available = budget.budget_tokens - budget.tokens_used - budget.tokens_reserved - budget.tokens_unknown
                        assignment_context["token_allowance"] = turn_allowance(
                            available, config.rounds - round_index + 1, remaining_speakers)
                    await scheduler.run_round(
                        [TurnAssignment(who, round_index, context={
                            **assignment_context, **({"repair_job": jobs[who]} if jobs else {})
                        }) for who in batch],
                        should_stop=stop_scheduling,
                    )
                    remaining_speakers -= len(batch)
                    if stage == "correct":
                        for who in batch:
                            for target in jobs[who].targets:
                                if target.state == "missing":
                                    draft_attempts.setdefault(target.path, set()).add(who)
                seq = seq_box["seq"]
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
                        **submission_progress(),
                        "budget": budget.snapshot().model_dump(),
                        **({"project": space.project.stats()} if space.project else {}),
                        **({"final_checks": space.project.final.report(space.shared, closed=True)}
                           if config.context_policy.final_check and round_index == config.rounds else {}),
                        **({"repair_result": {"after": repair.summary(review_state()), "blocked": blocked}}
                           if cycle else {}),
                    },
                )
                seq = self._event(run_id, seq, "budget", payload=budget.snapshot().model_dump())

                awaiting_response = (config.context_policy.response_round and round_index < config.rounds
                                     and (config.context_policy.peer_critique or space.changes.has_pending(space.shared)))
                awaiting_writer = config.final_writer and round_index < config.rounds
                if not awaiting_writer and not awaiting_response and ready_to_finish():
                    converged = True
                    break

            if converged and not criteria and status == "completed":
                stop_reason = "artifact_validated"

            if summarize_main and status == "completed" and not should_stop():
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
            mentor_spec = getattr(plugin, "mentor", None)
            mentor_enabled = mentor_spec is not None and config.mentor_enabled
            required_now = tuple(plugin.observation.artifact_names)
            artifact_now = required_artifact_report(plugin, space) if summarize_main else {"ok": True}
            if (
                status == "completed"
                and not should_stop()
                and not budget.exhausted
                and required_now
                and not artifact_now.get("ok")
                and (follow_up is not None or mentor_enabled)
            ):
                missing = ", ".join(required_now)
                invalid = artifact_now.get("reason") not in {None, "missing"}
                skip_reason = "required_artifact_invalid" if invalid else "required_artifact_missing"
                detail = artifact_now.get("detail") or f"Required artifact missing: {missing}."
                skip_payload = {
                    "reason": skip_reason,
                    "artifact_reason": artifact_now.get("reason"),
                    "missing": list(required_now),
                    "skipped": ["blog", "mentor", "mentor_revision"] if follow_up is not None else ["mentor", "mentor_revision"],
                    "after_round": rounds_completed,
                    "error": f"{detail} Required: {missing}. Downstream blog and critique calls were skipped.",
                }
                trace.add("downstream_skipped", skip_payload)
                seq = self._event(run_id, seq, "downstream_skipped", payload=skip_payload)
                status = "failed"
                stop_reason = skip_reason
                self.store.update_run(
                    run_id,
                    error=skip_payload["error"],
                )
            if config.require_roundup_evidence and status == "completed" and summarize_main and artifact_now.get("ok"):
                from swarm_lab.experiments.capstone.evidence import evidence_gate
                gaps = evidence_gate(space, plugin, self.store.list_traces(run_id))
                if gaps:
                    status, stop_reason = "failed", "roundup_evidence_missing"
                    self.store.update_run(run_id, error="Skipped the blog and mentor. Draft needs review. " +
                                          " ".join(g["detail"] for g in gaps))
                    trace.add("downstream_skipped", {"reason": stop_reason, "gaps": gaps})
            if summarize_main:
                save_phase("blog" if follow_up is not None else "mentor" if mentor_enabled else "finalization")
            if (
                follow_up is not None
                and resume_phase in {None, "main_summary", "blog"}
                and status == "completed"
                and not should_stop()
                and not budget.exhausted
            ):
                blog_rounds = phase_rounds(config, plugin)[0]
                completed_blog = phase_progress.blog_rounds_completed if phase_progress else 0
                if completed_blog:
                    # Older checkpoints may embed directed content in the original observer recap.
                    recap_text = ""
                    recap_payload = shared_activity(phase_progress.recap_payload) if config.provider == "mock" else {}
                else:
                    # Preparing the follow-up can render files and append events.
                    fence_phase()
                    traces = self.store.list_traces(run_id)
                    deck_observation = observe_teamwork(
                        spec=plugin.observation,
                        workspace=space.shared,
                        traces=traces,
                        messages=messages,
                        agents=agents,
                        space=space,
                        artifact_markdown=_canonical_artifact_text(plugin, space),
                    )
                    annotate_observation(plugin, space, deck_observation, traces)
                    recap_full = build_run_recap(
                        observation=deck_observation,
                        traces=traces,
                        messages=messages,
                        agents=agents,
                    )
                    recap_text = bound_text(recap_full, RECAP_CHARS, durable="run traces")
                    # Only scripted follow-up policies receive the structured recap.
                    recap_payload = shared_activity(deck_observation) if config.provider == "mock" else {}
                    seq = self._event(
                        run_id,
                        seq,
                        "follow_up_started",
                        payload={
                            "id": follow_up.id,
                            "goal": follow_up.goal,
                            "rounds": blog_rounds,
                            "after_round": rounds_completed,
                        },
                    )
                for follow_round in range(completed_blog + 1, blog_rounds + 1):
                    if should_stop():
                        status = "stopped"
                        stop_reason = "stopped_by_user"
                        break
                    if budget.exhausted:
                        status = "budget_exhausted"
                        stop_reason = budget.reason or "budget exhausted"
                        break
                    fence_phase()
                    if completed_blog and follow_round == completed_blog + 1 and config.provider != "mock":
                        recap_text = self._fresh_recap(
                            run_id=run_id, plugin=plugin, space=space, messages=messages, agents=agents,
                        )
                    round_index = config.rounds + follow_round
                    space.expire_unused_claims(round_index)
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

                    await scheduler.run_round(
                        [TurnAssignment(agent.id, round_index, follow_up.id, {
                            "recap_text": recap_text, "recap_payload": recap_payload,
                            "follow_round": follow_round, "follow_rounds": blog_rounds,
                        }) for agent in agents],
                        should_stop=stop_scheduling,
                    )
                    seq = seq_box["seq"]
                    rounds_completed = round_index
                    self.store.save_snapshot(run_id, round_index, agents)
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
                        "round_ended",
                        payload={
                            "round": round_index,
                            "phase": follow_up.id,
                            "files": space.all_files(),
                            "budget": budget.snapshot().model_dump(),
                        },
                    )
                    seq = self._event(run_id, seq, "budget", payload=budget.snapshot().model_dump())
                    save_phase("blog", blog_rounds_completed=follow_round, recap_text=recap_text, recap_payload=recap_payload)

                fence_phase()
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
                save_phase("mentor" if mentor_enabled else "finalization")

            if (
                mentor_enabled
                and resume_phase != "finalization"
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
                blog_names = follow_up.artifact_names if follow_up is not None else ("blog.md",)
                _blog_rounds, critique_rounds, revision_rounds = phase_rounds(config, plugin)
                for critique_round in range(len(mentor_rounds) + 1, critique_rounds + 1):
                    if should_stop() or budget.exhausted:
                        break
                    fence_phase()
                    deck = _canonical_artifact_text(plugin, space)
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
                        budget_lock=locks["budget"],
                        seq_box_start=seq,
                        trace=trace,
                        run_round=rounds_completed,
                        should_stop=should_stop,
                    )
                    seq = critique["seq"]
                    critique_text = critique["text"]
                    if should_stop():
                        status = "stopped"
                        stop_reason = "stopped_by_user"
                        break
                    if budget.exhausted:
                        status = "budget_exhausted"
                        stop_reason = budget.reason or "budget exhausted"
                        break
                    if critique_text is None:
                        # Do not run revisions without a real critique.
                        break
                    traces_before_revision = self.store.list_traces(run_id)
                    start_seq = (traces_before_revision[-1].seq + 1) if traces_before_revision else 1
                    await channel.notify("mentor", critique_text)
                    for revision_round in range(1, revision_rounds + 1):
                        if should_stop() or budget.exhausted:
                            break
                        round_index = (
                            config.rounds
                            + (phase_rounds(config, plugin)[0] if follow_up is not None else 0)
                            + (critique_round - 1) * revision_rounds
                            + revision_round
                        )
                        space.expire_unused_claims(round_index)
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

                        await scheduler.run_round(
                            [TurnAssignment(agent.id, round_index, "mentor_revision", {
                                "recap_text": critique_text, "recap_payload": {"critique": critique_text},
                                "follow_round": revision_round, "follow_rounds": revision_rounds,
                                "critique_round": critique_round,
                            }) for agent in agents],
                            should_stop=stop_scheduling,
                        )
                        seq = seq_box["seq"]
                        rounds_completed = round_index
                        self.store.save_snapshot(run_id, round_index, agents)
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
                            "round_ended",
                            payload={
                                "round": round_index,
                                "phase": "mentor_revision",
                                "files": space.all_files(),
                                "budget": budget.snapshot().model_dump(),
                            },
                        )
                    after_deck = _canonical_artifact_text(plugin, space)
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
                    save_phase("mentor" if critique_round < critique_rounds else "finalization")
            fence_phase()
        finally:
            # Keep the settled budget available even if local artifact/trace
            # finalization fails before the atomic terminal write.
            self.store.update_run(run_id, budget=budget.snapshot())

        if budget.exhausted and status == "completed":
            status = "budget_exhausted"
            stop_reason = budget.reason or "token budget exhausted"

        required = tuple(plugin.observation.artifact_names)
        dashboard_inputs = plugin.observation.dashboard_archive_inputs
        dashboard_paths = (*required, *dashboard_inputs) if dashboard_inputs is not None else ()
        dashboard_before = space.shared.file_stamps(dashboard_paths) if dashboard_paths else None
        artifact_final = required_artifact_report(plugin, space)
        if status == "completed" and required and not artifact_final.get("ok"):
            status = "failed"
            invalid = artifact_final.get("reason") not in {None, "missing"}
            stop_reason = "required_artifact_invalid" if invalid else "required_artifact_missing"
            missing = ", ".join(required)
            detail = artifact_final.get("detail") or f"Required artifact missing: {missing}."
            self.store.update_run(
                run_id,
                error=f"{detail} Required: {missing}. The run did not finish with a required draft.",
            )

        traces = self.store.list_traces(run_id)
        observation = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=traces,
            messages=messages,
            agents=agents,
            space=space,
            artifact_markdown=_canonical_artifact_text(plugin, space),
        )
        annotate_observation(plugin, space, observation, traces)
        if config.context_policy.final_check:
            observation["final_checks"] = space.project.final.report(space.shared, closed=True)
            if (status == "completed" and config.context_policy.require_final_approval
                    and not observation["final_checks"]["approved"]):
                status, stop_reason = "failed", "final_approval_missing"
                self.store.update_run(run_id, error="The final version lacks an independent approval. "
                                      "Inspect final_checks for the exact version, verdict and evidence.")
        if config.require_roundup_evidence:
            from swarm_lab.experiments.capstone.evidence import evidence_gate
            gaps = evidence_gate(space, plugin, traces)
            observation["roundup_evidence_ok"] = not gaps
            if gaps and status == "completed":
                status, stop_reason = "failed", "roundup_evidence_missing"
                self.store.update_run(run_id, error=" ".join(g["detail"] for g in gaps))
        if finalize := getattr(plugin, "finalize_observation", None):
            finalize(observation, config)
        if criteria:
            gate = observation["acceptance"] = review_state()
            if status == "completed":
                if gate["accepted"]:
                    stop_reason = "panel_resolved" if config.panel_source else "peer_accepted"
                else:
                    status = "failed"
                    stop_reason = "panel_unresolved" if config.panel_source else "review_limit"
                    self.store.update_run(run_id, error="Review remains unresolved." if config.panel_source else
                                          "Draft delivered. Round limit reached before peer acceptance.")
        if space.contributions is not None:
            coverage = observation["contribution_report"] = space.contributions.report()
            if status == "completed" and not coverage["met"] and config.purpose == "work":
                status, stop_reason = "failed", "contribution_shortfall"
                self.store.update_run(run_id, error=(
                    f"Verified {coverage['submitted']} contributors. The configured minimum is {coverage['minimum']}."
                ))
        decision = observation.get("decision")
        if status == "completed" and decision and not decision["accepted"]:
            stop_reason = decision["state"]
            if config.purpose == "work":
                status = "failed"
                self.store.update_run(run_id, error="The report was submitted but no rule won an absolute majority.")
        if required:
            observation["deliverable"] = artifact_status(artifact_final)
        if artifact_final.get("ok") and artifact_final.get("path"):
            observation["artifact_versions"] = []
            for path in artifact_final.get("paths", (artifact_final["path"],)):
                try:
                    _, identity = space.shared.read_version(path)
                except (OSError, ValueError):
                    continue
                observation["artifact_versions"].append({"path": path, **identity})
        observation["quality_role"] = "diagnostic"
        observation["evidence_view"] = "finalized"
        observation["tool_kit"] = list(kit.names())
        observation["capability_fingerprint"] = swarm.capability_fingerprint
        if swarm.context_manifest:
            observation["context_documents"] = swarm.context_manifest
        observation["execution"] = execution
        observation["agent_runtime"] = {
            identity: worker.snapshot()
            for identity, worker in scheduler.workers.items()
        }
        if independent:
            for identity, counts in observation["runtime"]["agents"].items():
                observation["agent_runtime"][identity].update(
                    assignments_finished=counts.get("finished", 0), handler_errors=counts.get("failed", 0),
                )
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
            recap = trace_recap_markdown(
                observation=observation,
                traces=traces,
                messages=messages,
                agents=agents,
                prompt_condition=config.prompt_condition,
            )
            space.shared.write(TRACE_RECAP_PATH, recap, agent_id="trace", round_index=rounds_completed)
            entry = {"round": rounds_completed, "agent_id": "trace", "path": TRACE_RECAP_PATH}
            trace.add("shared_context", entry)
            observation["files"] = space.all_files()
            shared_artifacts = observation["storage"]["shared_artifacts"]
            if TRACE_RECAP_PATH not in shared_artifacts:
                shared_artifacts.append(TRACE_RECAP_PATH)
            observation.setdefault("shared_context", []).append(entry)
            observation.update(blog_artifacts(space, follow_up.artifact_names, traces))
            blog = observation["blog_markdown"]
            observation["follow_up"] = {
                "id": follow_up.id,
                "goal": follow_up.goal,
                "rounds": phase_rounds(config, plugin)[0],
            }
            observation["blog_quality"] = score_blog(
                blog,
                [agent.id for agent in agents],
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
        if dashboard_before is not None:
            stamps = space.shared.file_stamps((*dashboard_paths, ".ledger.jsonl"))
            if stamps is not None and all(stamps[path] == stamp for path, stamp in dashboard_before.items()):
                observation["dashboard_evidence"] = {
                    "version": 1,
                    "files": stamps,
                    "next_trace_seq": self.store.next_trace_seq(run_id),
                    "messages": len(messages),
                }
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
        if status != "completed":
            metrics = metrics.model_copy(update={"task_success": False})
        snapshot = budget.snapshot()
        finished_at = utc_now()
        self.store.update_run(
            run_id,
            status=status,  # type: ignore[arg-type]
            finished_at=finished_at,
            stop_reason=stop_reason,
            metrics=metrics,
            budget=snapshot,
            terminal_event=SwarmEvent(
                seq=seq, run_id=run_id, ts=finished_at,
                kind="run_stopped" if status == "stopped" else "run_finished",
                payload={
                    "status": status,
                    "stop_reason": stop_reason,
                    "metrics": metrics.model_dump(),
                    "budget": snapshot.model_dump(),
                    "deck_produced": observation.get("deck_produced"),
                },
            ),
        )
        return status, metrics

    async def _timed_turn(self, **kwargs: Any) -> str | Wait:
        started = time.perf_counter()
        outcome = "scripted" if kwargs["config"].provider == "mock" else "legacy"
        wait = None
        try:
            result = await self._agent_turn(**kwargs)
            if isinstance(result, TurnResult):
                if result.status == "yielded":
                    wait = wait_from_outcome(result.receipts[-1].outcome)
                else:
                    outcome = result.status
            elif isinstance(result, Wait):
                wait = result
            if wait is not None:
                outcome = "wait_requested"
        except ProviderError as exc:
            if not is_generation_timeout(exc):
                raise
            outcome = "failed"
            agent = kwargs["agent"]
            harness = kwargs["harness"]
            error = {
                "ok": False,
                "error": str(exc),
                "turn_failed": True,
                "reason": "generation_timeout",
            }
            harness.last_tool = json.dumps(error, ensure_ascii=True)
            note_memory(
                agent,
                f"round {kwargs['round_index']}: generation timed out; keep the shared objective",
                kwargs["config"].memory_limit,
            )
            trace = kwargs["trace"]
            seq_box = kwargs["seq_box"]
            locks = kwargs["locks"]
            async with locks["seq"]:
                trace.add(
                    "interaction",
                    {
                        "round": kwargs["round_index"],
                        "agent_id": agent.id,
                        "kind": "generation_timeout",
                        "reason": "generation_timeout",
                        "error": str(exc),
                    },
                )
                seq_box["seq"] = self._event(
                    kwargs["run_id"],
                    seq_box["seq"],
                    "reply",
                    agent_id=agent.id,
                    payload={
                        "round": kwargs["round_index"],
                        "error": str(exc),
                        "reason": "generation_timeout",
                        "turn_failed": True,
                    },
                )
        finally:
            persistence = kwargs.get("turn_persistence")
            if persistence is not None:
                persistence.invalidate()
            agent = kwargs["agent"]
            space = kwargs["space"]
            locks = kwargs["locks"]
            async with locks["space"]:
                released = space.release_unfulfilled_claims(agent.id)
            trace = kwargs["trace"]
            if released:
                harness = kwargs["harness"]
                note = "File claim expired without a write: " + ", ".join(released)
                harness.remember(note, kwargs["round_index"])
                if harness.last_tool and '"tool": "claim"' in harness.last_tool:
                    harness.last_tool = json.dumps({"tool": "claim", "active": False, "note": note})
                trace.add("interaction", {"kind": "claim_expired", "agent_id": agent.id,
                                           "round": kwargs["round_index"], "paths": released})
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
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

        kwargs["harness"].checkpoint(
            kwargs["phase"], kwargs["round_index"], outcome, list(kwargs["agent"].memory),
        )
        return wait if wait is not None else outcome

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
        channel: CollaborationPort,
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
        turn_persistence: TurnPersistence | None = None,
        work_wake: dict[str, Any] | None = None,
        has_next_turn: bool = True,
        review_stage: str = "",
        repair_job: repair.Assignment | None = None,
        token_allowance: int | None = None,
        after_tool: Callable[[], None] | None = None,
    ) -> TurnResult | Wait | None:
        await asyncio.sleep(0)
        if should_stop() or budget.exhausted:
            return
        from swarm_lab.harness.coordination import compact_listing

        if config.provider == "mock":
            shared_brief = await self._open_shared_context(
                space=space, harness=harness, agent=agent, round_index=round_index,
                trace=trace, seq_box=seq_box, locks=locks,
            )
            index = int(agent.id.lstrip("a") or 0)
            heard = await channel.inbox(agent.id)
            context = self._mock_context(agent, config, space, harness, heard, round_index)
            if work_wake is not None:
                context["work_wake"] = work_wake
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
                f"Heard: {' | '.join(heard[-4:]) or 'nothing'}. "
                f"{shared_brief['text'][:800]}"
            )
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "prompt",
                    agent_id=agent.id,
                    payload={"round": round_index, "prompt": prompt_text, "model": agent.model},
                )
            for step_index, step in enumerate(_normalize_plan(plan), 1):
                turn_id = f"{round_index}.{agent.id}.{step_index}"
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
                            "turn_id": turn_id,
                        },
                    )
                outcomes = []
                public = ""
                claim_lost = False
                wait = None
                for action_index, action in enumerate(actions, 1):
                    path = ""
                    if action.get("action") == "tool" and isinstance(action.get("args"), dict):
                        path = str(action["args"].get("path") or action["args"].get("key") or "")
                    holder = (space.claims.get(path) or {}).get("agent_id") if path else None
                    if (
                        action.get("action") == "tool"
                        and action.get("tool") in {"fs_write", "publish"}
                        and (claim_lost or (holder and holder != agent.id))
                    ):
                        continue
                    outcome = await self._apply_action(
                        run_id=run_id,
                        config=config,
                        plugin=plugin,
                        agent=agent,
                        round_index=round_index,
                        space=space,
                        harness=harness,
                        channel=channel,
                        messages=messages,
                        trace=trace,
                        action=action,
                        seq_box=seq_box,
                        locks=locks,
                        tokens=16,
                        cost=0.0,
                        latency_ms=1.0,
                        phase=phase,
                        has_next_turn=has_next_turn,
                        link={"turn_id": turn_id, "action_id": f"{turn_id}.{action_index}", "provider": "mock"},
                    )
                    outcomes.append(outcome)
                    if wait := wait_from_outcome(outcome):
                        break
                    if action.get("action") == "tool" and action.get("tool") == "claim" and not outcome.get("ok"):
                        claim_lost = True
                    if outcome.get("ok") and outcome.get("public_message"):
                        public = outcome["public_message"]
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
                    harness=harness,
                    phase=phase,
                )
                if wait is not None:
                    return wait
            return

        if plugin.turn_protocol == "actions":
            return await self._run_action_turn(
                run_id=run_id, config=config, plugin=plugin, agent=agent, agents=agents,
                round_index=round_index, space=space, harness=harness, channel=channel, messages=messages,
                trace=trace, budget=budget, provider=provider, seq_box=seq_box, locks=locks,
                should_stop=should_stop, phase=phase, recap_text=recap_text, follow_round=follow_round,
                follow_rounds=follow_rounds, critique_round=critique_round, turn_persistence=turn_persistence,
                work_wake=work_wake, has_next_turn=has_next_turn, review_stage=review_stage,
                token_allowance=token_allowance, repair_job=repair_job, after_tool=after_tool,
            )

        tool_result = harness.last_tool
        work_used = 0
        invalid_replies = 0
        turn_results: list[str] = []
        seen_updates: dict[str, str] = {}
        talk_follow_up = False
        missing_reads: set[str] = set()
        for _step in range(MAX_TOOL_STEPS + 4):
            if work_used >= MAX_TOOL_STEPS:
                break
            if should_stop() or budget.exhausted:
                return
            heard_all = await channel.inbox(agent.id)
            heard, seen_updates = latest_teammate_updates(heard_all, previous=seen_updates)
            shared_brief = await self._open_shared_context(
                space=space,
                harness=harness,
                agent=agent,
                round_index=round_index,
                trace=trace,
                seq_box=seq_box,
                locks=locks,
            )
            async with locks["space"]:
                listing = compact_listing(
                    space,
                    agent.id,
                    goal=agent.private_goal or "shared team goal",
                    artifacts=plugin.observation.artifact_names,
                    include_work="work_list" in harness.permissions,
                )
                notice = change_notice(space.shared.ledger())
                if wake_notice := _work_wake_notice(work_wake):
                    notice = f"{wake_notice}\n{notice}"
            listing = bound_text(
                f"{listing}\n{notice}",
                LISTING_CHARS,
                durable="shared file ledger",
                keep=[f"Goal: {agent.private_goal or 'shared team goal'}", notice],
            )
            memory_notes = [
                bound_text(note, 220, durable="memory/journal.md") if len(note) > 220 else note
                for note in summarize_memory(list(agent.memory), limit=config.context_policy.memory_entries)
            ]
            if turn_results:
                tool_result = "\n".join(turn_results)
            turn_id = f"{round_index}.{agent.id}.{_step + 1}"
            pending_heard = heard
            heard = bound_heard(pending_heard)
            original_results = tool_result
            if tool_result:
                durable_tool = "trace tool_call"
                if len(tool_result) > 1000:
                    durable_tool = "memory/last-tool-result.txt"
                    try:
                        space.agent(agent.id).write(
                            durable_tool,
                            tool_result,
                            agent_id=agent.id,
                            round_index=round_index,
                        )
                    except (OSError, ValueError):
                        durable_tool = "trace tool_call"
                if turn_results:
                    tool_result = bound_turn_results(turn_results, durable=durable_tool)
                else:
                    tool_result = bound_tool_result(tool_result, durable=durable_tool)
            if recap_text:
                recap_text = bound_text(
                    recap_text,
                    CRITIQUE_CHARS if phase == "mentor_revision" else RECAP_CHARS,
                    durable=(
                        f"mentor_critique event {critique_round}"
                        if phase == "mentor_revision"
                        else "run traces"
                    ),
                )
            if phase == "mentor_revision" and hasattr(plugin, "mentor_revision_messages"):
                prompt = plugin.mentor_revision_messages(
                    agent=agent,
                    config=config,
                    round_index=round_index,
                    heard=heard,
                    workspace_listing=listing,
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
                    workspace_listing=listing,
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
                    workspace_listing=listing,
                    memory_notes=memory_notes,
                    last_tool_result=tool_result,
                )
            prompt = fit_messages(
                harness.with_environment(prompt, omit_tools=() if _can_wait_for_work(config, phase, round_index, has_next_turn) else (WORK_WAIT,)),
                keep=[
                    f"Goal: {agent.private_goal or 'shared team goal'}",
                    notice,
                    "Shared objective:",
                    "Follow-up objective:",
                ],
            )
            user_text = "\n".join(item.content for item in prompt if item.role == "user")
            inputs = message_inputs(heard, user_text, original_results)
            input_refs = visible_refs((), user_text, original_results)
            input_refs.extend(f"msg-{key}" for key in inputs)
            seen_updates = delivered_cursor(seen_updates, pending_heard, inputs)
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "prompt",
                    agent_id=agent.id,
                    payload={
                        "round": round_index,
                        "turn_id": turn_id,
                        "input_refs": input_refs,
                        "message_inputs": inputs,
                        "messages": [item.model_dump() for item in prompt],
                    },
                )
            if missing_reads and turn_results:
                tool_result = "\n".join(turn_results)
            turn_provider = provider
            if agent.provider and agent.provider != config.provider:
                try:
                    turn_provider = self.registry.get(agent.provider)  # type: ignore[arg-type]
                except ProviderError:
                    if budget.strict_tokens:
                        raise
                    turn_provider = provider
            if turn_provider is None:
                raise ProviderError(f"{config.provider} is unavailable")
            started = time.perf_counter()
            call_cap = config.reply_limit(agent.id)
            accepted_attempt: dict[str, Any] = {}

            def _trace_attempt(payload: dict[str, Any], *, call: str) -> None:
                row = {**payload, "turn_id": turn_id, "call": call}
                trace.add("model_attempt", row)
                if row.get("state") == "settled" and not row.get("error") and not row.get("bound_violated"):
                    accepted_attempt["attempt_id"] = row.get("attempt_id")

            result = await complete_admitted(
                turn_provider,
                prompt,
                model=agent.model or config.model,
                max_tokens=call_cap,
                attempts=config.retry_attempts,
                budget=budget,
                lock=locks["budget"],
                provider_name=agent.provider or config.provider,
                use_luna_responses=config.luna_responses,
                should_stop=should_stop,
                attempt_trace=lambda payload: _trace_attempt(payload, call="turn"),
                attempt_context={
                    "round": round_index,
                    "agent_id": agent.id,
                    "phase": phase,
                    "call": "turn",
                    "turn_id": turn_id,
                },
            )
            if result is None:
                return
            tokens = result.input_tokens + result.output_tokens
            call_model = result.model or agent.model or config.model
            cost = token_cost(agent.provider or config.provider, result.input_tokens, result.output_tokens, call_model)
            turn = parse_turn(result.text, finish_reason=result.finish_reason)
            async with locks["seq"]:
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "reply",
                    agent_id=agent.id,
                    payload={
                        "round": round_index,
                        "text": result.text,
                        "turn_id": turn_id,
                        "attempt_id": accepted_attempt.get("attempt_id"),
                        "tokens": tokens,
                        "latency_ms": result.latency_ms
                        or round((time.perf_counter() - started) * 1000, 2),
                        "cost_usd": cost,
                        "model": result.model or agent.model,
                        "provider": result.provider,
                        **({"error": turn["error"]} if turn.get("broken") else {}),
                        "reasoning": turn.get("reasoning"),
                    },
                )
            if turn.get("broken"):
                error = {
                    "ok": False,
                    "error": str(turn.get("error") or "invalid action JSON"),
                    "reply": result.text[:400],
                }
                harness.last_tool = json.dumps(error, ensure_ascii=True)
                turn_results = [harness.last_tool]
                await self._store_reasoning(
                    run_id=run_id,
                    seq_box=seq_box,
                    locks=locks,
                    trace=trace,
                    agent=agent,
                    round_index=round_index,
                    prompt=prompt[-1].content if prompt else "",
                    reasoning=str(turn.get("reasoning") or "The reply did not contain a usable action."),
                    reply=result.text,
                    intent=[],
                    outcome=[error],
                    public_message="",
                    config=config,
                    harness=harness,
                    phase=phase,
                )
                invalid_replies += 1
                if invalid_replies >= MAX_INVALID_REPLIES:
                    break
                continue
            invalid_replies = 0
            actions = list(turn.get("actions") or [])
            outcomes = []
            public = ""
            work_tools = 0
            turn_results = []
            prior_missing = set(missing_reads)
            wait = None
            for action_index, action in enumerate(actions, 1):
                link = {
                    "turn_id": turn_id,
                    "action_id": f"{turn_id}.{action_index}",
                    "provider": result.provider,
                    "uses": supplied_refs(action.get("uses"), input_refs),
                }
                if (work_used + work_tools >= MAX_TOOL_STEPS and action.get("action") == "tool"
                        and action.get("tool") not in MEMORY_TOOLS):
                    skipped = step_limit_event(round_index, action, link)
                    async with locks["seq"]:
                        seq_box["seq"] = self._event(run_id, seq_box["seq"], "action",
                                                     agent_id=agent.id, payload=skipped)
                    outcomes.append(skipped)
                    break
                outcome = await self._apply_action(
                    run_id=run_id,
                    config=config,
                    plugin=plugin,
                    agent=agent,
                    round_index=round_index,
                    space=space,
                    harness=harness,
                    channel=channel,
                    messages=messages,
                    trace=trace,
                    action=action,
                    seq_box=seq_box,
                    locks=locks,
                    tokens=tokens,
                    cost=cost,
                    latency_ms=result.latency_ms,
                    phase=phase,
                    has_next_turn=has_next_turn,
                    link=link,
                )
                outcomes.append(outcome)
                turn_results.append(json.dumps(outcome, ensure_ascii=True))
                if wait := wait_from_outcome(outcome):
                    break
                if outcome.get("ok") and outcome.get("public_message"):
                    public = outcome["public_message"]
                if action.get("action") == "tool" and str(action.get("tool") or "") not in MEMORY_TOOLS:
                    work_tools += 1
                if (
                    action.get("action") == "tool"
                    and action.get("tool") == "fs_read"
                    and not outcome.get("ok")
                ):
                    missing_reads.add(str((action.get("args") or {}).get("path") or ""))
            await self._store_reasoning(
                run_id=run_id,
                seq_box=seq_box,
                locks=locks,
                trace=trace,
                agent=agent,
                round_index=round_index,
                prompt=prompt[-1].content if prompt else "",
                reasoning=str(turn.get("reasoning") or "No private reasoning was given."),
                reply=result.text,
                intent=actions,
                outcome=outcomes,
                public_message=public,
                config=config,
                harness=harness,
                phase=phase,
            )
            if wait is not None:
                return wait
            if not any(action.get("action") == "tool" for action in actions):
                said = any(action.get("action") == "say" for action in actions)
                if (
                    said and not talk_follow_up and (work_used == 0 or config.purpose == "work")
                    and not any(a.get("action") == "pass" for a in actions)
                ):
                    talk_follow_up = True
                    if all(outcome.get("ok") for outcome in outcomes):
                        turn_results.append(json.dumps({
                            "ok": True,
                            "note": "Your message was sent. Choose a permitted next action or pass.",
                        }))
                    tool_result = "\n".join(turn_results)
                    continue
                break
            work_used += work_tools
            tool_result = "\n".join(turn_results) if turn_results else harness.last_tool
            if work_used >= MAX_TOOL_STEPS:
                break
            if prior_missing and all(
                str(action.get("tool") or "") == "fs_read"
                and str((action.get("args") or {}).get("path") or "") in prior_missing
                for action in actions
                if action.get("action") == "tool"
            ):
                break

    async def _run_action_turn(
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
        channel: CollaborationPort,
        messages: list[SwarmMessage],
        trace: TraceLog,
        budget: Budget,
        provider: ChatProvider | None,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        should_stop: Callable[[], bool],
        phase: str,
        recap_text: str,
        follow_round: int,
        follow_rounds: int,
        critique_round: int,
        turn_persistence: TurnPersistence | None = None,
        work_wake: dict[str, Any] | None = None,
        has_next_turn: bool = True,
        review_stage: str = "",
        repair_job: repair.Assignment | None = None,
        token_allowance: int | None = None,
        after_tool: Callable[[], None] | None = None,
    ) -> TurnResult:
        """Bind swarm policy, storage, and shared actions to a single agent turn."""
        from swarm_lab.harness.coordination import compact_listing, deliverable_notice

        prompt_agent = repair_job.prompt_agent(agent) if repair_job else agent
        rechecking = repair_job is not None and repair_job.stage == "recheck"
        review_progress = repair.ReviewProgress()
        review_gate = None
        goal = prompt_agent.private_goal or "shared team goal"
        artifact_names = plugin.observation.artifact_names
        focus_work = config.context_policy.focus_work
        # The checklist contains the actual structural and version checks. A second
        # imperative "fix everything" notice misdirects reviewers and other authors.
        show_deliverable = bool(artifact_names) and phase in {"main", "mentor_revision"} and not focus_work
        last_main_turn = phase == "main" and (round_index >= config.work_rounds or not has_next_turn)
        assessed_writes: tuple[tuple[str, str], ...] | None = None
        deliverable = ""
        review_draft = getattr(plugin, "review_draft", None)
        show_review = (
            phase in {"main", "mentor_revision"}
            and REVIEW_ARTIFACT in harness.permissions
            and callable(review_draft)
        )
        reviewed_writes: tuple[tuple[str, str], ...] = ()
        review_notice = ""

        pending_delivery = None

        async def context() -> ContextSnapshot:
            nonlocal pending_delivery
            nonlocal assessed_writes, deliverable, reviewed_writes, review_notice
            nonlocal prompt_agent, review_gate
            heard = [] if isinstance(repair_job, PanelJob) else await channel.inbox(agent.id)
            drafts = ()
            contribution = None
            async with locks["space"]:
                harness.review_notice = ""
                if (space.contributions is None and config.context_policy.focus_work and not review_stage and not repair_job
                        and phase == "main" and (pending_work := getattr(plugin, "pending_contribution", None))):
                    contribution = pending_work(space, agent.id)
                if criteria := active_criteria(plugin, staged=config.staged_review, panel=config.panel_source):
                    from swarm_lab.harness.acceptance import evaluate, shared_digest
                    policy = policy_for(plugin)
                    gate = evaluate(criteria, space, self.store.review_receipts(run_id),
                                    required_artifact_report(plugin, space), constraints=config.output_constraints,
                                    panel_size=config.dispute_panel_size, policy=policy)
                    if focus_work and review_stage != "review":
                        from swarm_lab.harness.acceptance import missing_drafts
                        leads = ({t.path: agent.id for t in repair_job.targets if t.path not in submissions}
                                 if repair_job and repair_job.stage == "correct" else config.file_leads)
                        drafts = tuple(missing_drafts(gate, leads, agent.id))
                    if repair_job:
                        from swarm_lab.harness.acceptance import notice as gate_notice
                        pending = repair_job.pending(submissions) if rechecking else repair_job
                        harness.review_notice = gate_notice(gate, budget, focus={t.path for t in pending.targets})
                    else:
                        harness.review_notice = shared_digest(gate, space, budget, policy)
                    if config.staged_review or repair_job:
                        from swarm_lab.harness.acceptance import review_instructions
                        if isinstance(repair_job, PanelJob):
                            instruction = repair_job.instruction(ready=bool(panel_reads))
                        elif rechecking:
                            prompt_agent = pending.prompt_agent(agent)
                            review_gate = gate
                            instruction = pending.instruction()
                        else:
                            instruction = repair_job.instruction() if repair_job else review_instructions(
                                review_stage, gate, agent.id, leads=config.file_leads,
                                grants=harness.permissions.difference(omit_tools))
                        harness.review_notice = instruction + "\n" + harness.review_notice
                if isinstance(repair_job, PanelJob):
                    return ContextSnapshot([], goal, "", (), {r["path"]: r.get("write_id") for r in space.shared.ledger()})
                if space.contributions is not None:
                    contribution_notice, contribution = space.contributions.context(
                        agent.id, writable=phase == "main" and not repair_job and not review_stage)
                    harness.review_notice = contribution_notice + "\n" + harness.review_notice
                if progress := getattr(plugin, "shared_progress", None):
                    # Study-specific public measurements only, never per-agent private results.
                    harness.review_notice += "\n" + progress(space, agent.id)
                if config.context_policy.evidence_board and phase == "main" and not repair_job:
                    harness.review_notice += "\n" + plugin.contribution_rule.evidence_board(space, agent.id)
                if config.experiment == "mechanism_vote" and (choice := self.store.first_ballot(run_id, agent.id)):
                    harness.review_notice += (
                        f"\nYour vote for {choice} is recorded and final. Do not vote again. "
                        "Address a counterargument, contribute to the report, or pass if finished."
                    )
                if not repair_job and review_stage != "review":
                    opened = {t["handoff_id"] for t in space.received[agent.id]
                              if t.get("shown_write_id") and t.get("handoff_id")}
                    notices = self.store.handoff_notices(run_id, agent.id, opened=opened,
                                                         grants=harness.permissions.difference(omit_tools))
                    if notices:
                        harness.review_notice += "\nFile transfers.\n" + "\n".join(notices)
                listing = compact_listing(
                    space, agent.id, goal=prompt_agent.private_goal or goal, artifacts=() if show_deliverable or focus_work else artifact_names,
                    include_work="work_list" in harness.permissions,
                )
                ledger = space.shared.ledger()
                notice = change_notice(ledger)
                if show_deliverable:
                    matches = getattr(plugin, "is_submission_path", artifact_names.__contains__)
                    writes = {row["path"]: row.get("write_id", "") for row in ledger if matches(row.get("path", ""))}
                    key = tuple(sorted(writes.items()))
                    if config.require_roundup_evidence:
                        from swarm_lab.experiments.capstone.evidence import shared_findings
                        receipts = self.store.roundup_receipts(run_id)
                        harness.review_notice += shared_findings(space, ledger, receipts)
                        if key:
                            from swarm_lab.experiments.capstone.evidence import evidence_gate
                            gaps = evidence_gate(space, plugin, receipts)
                            harness.review_notice += "Current deck. " + (" ".join(g["detail"] for g in gaps)
                                or "Checks met. Preserve this version and pass.")
                            for receipt in reversed(receipts):
                                r = receipt.payload.get("result") or {}
                                if receipt.payload.get("tool") == "peer_check" and r.get("write_id") in writes.values():
                                    harness.review_notice += "\nLatest peer feedback: " + str(r.get("evidence"))[:500]
                                    break
                        else:
                            harness.review_notice += "No shared deck yet. Publish dated findings, then synthesize slides.md."
                    if key != assessed_writes or getattr(plugin, "requires_task_receipt", False):
                        report = artifact_status(required_artifact_report(plugin, space))
                        deliverable = deliverable_notice(report, artifact_names, last_main_turn=last_main_turn)
                        if phase == "main" and (pending := getattr(plugin, "pending_deliverable", None)):
                            pending_delivery = pending(report)
                        assessed_writes = key
                    contribution = contribution or pending_delivery
                if show_review and assessed_writes and assessed_writes != reviewed_writes:
                    try:
                        gaps = [check["label"] for check in review_draft(space.shared) if not check["met"]]
                    except (OSError, ValueError):
                        review_notice = "Shared draft review is temporarily unavailable."
                    else:
                        reviewed_writes = assessed_writes
                        review_notice = (
                            f"Shared draft gaps: {', '.join(gaps)}. Use review_artifact in shared scope for details."
                            if gaps else "Shared draft checks found their expected evidence. Check the content directly."
                        )
                if review_notice:
                    notice = f"{notice}\n{review_notice}" if notice else review_notice
                if wake_notice := _work_wake_notice(work_wake):
                    notice = f"{wake_notice}\n{notice}"
                if deliverable:
                    listing = f"{deliverable}\n{listing}"
                retained = ()
                if (config.context_policy.retain_updates and phase == "main" and not repair_job and not review_stage
                        and "inbox_read" in harness.permissions.difference(omit_tools)):
                    from swarm_lab.harness.project import recent_updates
                    retained = recent_updates(messages, agent.id)
                project_notices = {}
                trial_rows = []
                if space.project and phase == "main" and not repair_job and not review_stage:
                    project_notices = space.project.notices(
                        space, agent.id, harness.permissions.difference(omit_tools), ledger, round_index == config.work_rounds,
                        trial_rows=trial_rows)
                    if project_notices:
                        harness.review_notice = "\n".join([*project_notices.values(), harness.review_notice])
                candidate_refs = [claim.get("claim_ref") for claim in space.open_claims()]
                candidate_refs.extend(item.get("handoff_id") for item in space.received[agent.id])
                refs = tuple(ref for ref in candidate_refs if ref)
            versions = {r["path"]: r.get("write_id") for r in ledger}
            return ContextSnapshot(heard, listing, notice, refs, versions, project_notices=project_notices,
                                   trial_rows=tuple(trial_rows),
                                   retained_updates=retained,
                                   pending_edit=(harness.pending_edit if phase == "main" and not repair_job
                                                 and not review_stage and harness.pending_edit
                                                 and 0 <= round_index - harness.pending_edit["tick"] <= 1 else None),
                                   direct_updates=(space.changes.context(agent.id)
                                                   if space.changes and contribution and not repair_job else ()),
                                   change_requests=(space.changes.reminders(agent.id, space.shared)
                                                    if space.changes and not repair_job and phase == "main"
                                                    and review_stage != "review" else ()),
                                   missing_drafts=drafts,
                                   contribution=contribution,
                                   review_refs=review_progress.complete_refs(repair_job.pending(submissions), versions)
                                   if rechecking else (),
                                   evidence_queries=(repair_job.pending(submissions).evidence_queries(criteria)
                                       if repair_job and config.context_policy.recall_pages else None),
                                   assignment_goal=prompt_agent.private_goal if rechecking else None)

        revision = phase == "mentor_revision"
        revision_prompt = getattr(plugin, "mentor_revision_messages", None) if revision else None
        follow_up_prompt = (
            getattr(plugin, "follow_up_messages", None) if phase not in {"main", "mentor_revision"} else None
        )
        if follow_up_prompt is not None:
            recap_text = self._fresh_recap(
                run_id=run_id, plugin=plugin, space=space, messages=messages, agents=agents,
            )

        def study_prompt(context: PromptInput) -> list[ChatMessage]:
            if isinstance(repair_job, PanelJob):
                return repair_job.messages(plugin.common_goal, context.last_tool_result, config.shared_brief)
            kwargs = {
                "agent": prompt_agent, "config": config, "round_index": round_index,
                "heard": context.heard, "workspace_listing": context.workspace_listing,
                "memory_notes": context.memory_notes, "last_tool_result": context.last_tool_result,
            }
            if revision_prompt is not None:
                return revision_prompt(
                    **kwargs, critique=context.supplement, critique_round=critique_round,
                    revision_round=follow_round, revision_rounds=follow_rounds,
                )
            if follow_up_prompt is not None:
                recap = self._fresh_recap(
                    run_id=run_id, plugin=plugin, space=space, messages=messages, agents=agents,
                )
                return follow_up_prompt(
                    **kwargs, recap=recap, blog_round=follow_round, blog_rounds=follow_rounds,
                )
            return plugin.messages(**kwargs)

        async def complete(call: CompletionCall) -> AdmittedReply | None:
            turn_provider = provider
            if agent.provider and agent.provider != config.provider:
                try:
                    turn_provider = self.registry.get(agent.provider)  # type: ignore[arg-type]
                except ProviderError:
                    if budget.strict_tokens:
                        raise
            if turn_provider is None:
                raise ProviderError(f"{config.provider} is unavailable")
            attempt_id = None

            def trace_attempt(payload: dict[str, Any]) -> None:
                nonlocal attempt_id
                trace.add("model_attempt", {**payload, "turn_id": call.turn_id, "call": call.kind})
                if payload.get("state") == "settled" and not payload.get("error") and not payload.get("bound_violated"):
                    attempt_id = payload.get("attempt_id")

            result = await complete_admitted(
                turn_provider, call.messages, model=agent.model or config.model,
                max_tokens=call.max_tokens, attempts=config.retry_attempts,
                budget=budget, lock=locks["budget"], provider_name=agent.provider or config.provider,
                use_luna_responses=config.luna_responses,
                should_stop=should_stop, attempt_trace=trace_attempt,
                attempt_context={
                    "round": round_index, "agent_id": agent.id, "phase": phase,
                    "call": call.kind, "turn_id": call.turn_id,
                },
            )
            if result is None:
                return None
            cost = token_cost(
                agent.provider or config.provider, result.input_tokens, result.output_tokens,
                result.model or agent.model or config.model,
            )
            return AdmittedReply(result, attempt_id, cost)

        def replay_before_projection(call: ActionCall) -> bool:
            return (
                phase == "main" and space.work_board is not None and WORK_UPDATE in harness.permissions
                and call.action["action"] == "tool" and call.action.get("tool") == WORK_UPDATE
            )

        submissions: set[str] = set()
        panel_reads = []

        async def execute(call: ActionCall, *, denied=False) -> dict[str, Any]:
            before_projection = None
            if turn_persistence is not None and replay_before_projection(call):
                before_projection = turn_persistence.invalidate
            outcome = await self._apply_action(
                run_id=run_id, config=config, plugin=plugin, agent=agent,
                round_index=round_index, space=space, harness=harness, channel=channel, messages=messages,
                trace=trace, action=call.action, seq_box=seq_box, locks=locks,
                tokens=call.tokens, cost=call.cost_usd, latency_ms=call.latency_ms, phase=phase,
                has_next_turn=has_next_turn,
                link=call.trace_link(), record_review_candidate=False, before_projection=before_projection,
                disabled_tools=restricted, repair_job=repair_job, submissions=submissions, panel_reads=panel_reads,
                turn_denied=denied,
            )
            if phase == "main" and not repair_job and not review_stage:
                harness.remember_edit(call, outcome, round_index, config.context_policy.evidence_chars)
            if after_tool and outcome.get("ok") and call.action.get("action") == "tool":
                spec = harness.kit.get(call.action.get("tool"))
                if spec and spec.effect in {"workspace", "board", "opaque"}:
                    after_tool()
            if outcome.get("ok") and call.action.get("action") in ("say", "meet", "handoff"):
                harness.resolve_delivery(call.action)
            if isinstance(repair_job, PanelJob) and outcome.get("ok") and call.action.get("tool") == "fs_read":
                read = outcome.get("result") or {}
                if (read.get("scope") == "shared" and read.get("write_id") == repair_job.write_id
                        and read.get("path") == repair_job.targets[0].path):
                    # Only bytes from this read are eligible, never the paging footer.
                    page = read["content"][:12000]
                    panel_reads.append((call.turn_id, call.action_id, page))
                    read["content"] = label_passages(page, call.action_id) + read["content"][len(page):]
            if repair_job and outcome.get("ok") and call.action.get("tool") in {"peer_check", "fs_write"}:
                result = outcome.get("result") or {}
                submitted = result.get("wrote") or result
                if submitted.get("write_id") and submitted.get("path"):
                    submissions.add(submitted["path"])
                if all(target.path in submissions for target in repair_job.targets):
                    outcome["assignment_complete"] = True
            return outcome

        pending_updates = {}
        pending_pages = {}

        def review_hint(pages):
            for page in pages:
                review_progress.record(page)
            return review_progress.describe(repair_job.pending(submissions), review_gate)

        async def observe(kind: EventKind, payload: dict[str, Any]) -> None:
            async with locks["seq"]:
                seq_box["seq"] = self._event(run_id, seq_box["seq"], kind, agent_id=agent.id, payload=payload)
                if review_stage == "final_check":
                    # Evaluation has no inbox or action tools. Keep it out of the normal message lifecycle.
                    return
                if (space.changes or space.project) and not repair_job and phase == "main":
                    if kind == "prompt":
                        pending_pages[payload["turn_id"]] = payload.get("shared_pages", []), payload.get("change_requests", [])
                    elif kind == "reply":
                        pages, keys = pending_pages.pop(payload["turn_id"], ((), ()))
                        if not payload.get("provider_text_empty"):
                            if space.project:
                                space.project.observed(agent.id, pages)
                            if space.changes:
                                space.changes.observed(agent.id, pages)
                                space.changes.rotate(agent.id, keys)
                if config.context_policy.fresh_board and "inbox_read" in harness.permissions.difference(omit_tools):
                    if kind == "prompt":
                        pending_updates[payload["turn_id"]] = payload.get("message_inputs", {})
                    elif kind == "reply" and payload.get("parse") == "actions" and not payload.get("provider_text_empty"):
                        channel.retire(agent.id, pending_updates.pop(payload["turn_id"], {}))

        def stop() -> StopReason | None:
            if should_stop():
                return "stopped"
            return "denied" if budget.exhausted else None

        if review_stage == "final_check":
            return await space.project.final.review(agent.id, space.shared, config, plugin.common_goal, complete, observe)
        omit_tools = () if _can_wait_for_work(config, phase, round_index, has_next_turn) else (WORK_WAIT,)
        restricted = ()
        assignment = None
        if config.final_writer and phase == "main" and round_index == config.rounds:
            assignment = (
                "You are the final writer. Your teammates have finished. No more answers will arrive. "
                "Use their evidence to recompute the result, resolving outdated assumptions. Read any current "
                "draft once, then use fs_write in shared scope to save the corrected result. Cite sources in uses. "
                "If blocked, identify the missing fact. Avoid repeating a preliminary estimate."
                if agent.id == config.final_writer else
                f"{config.final_writer} will finish after you. Complete your own required submissions. "
                "If reachable, send that writer the facts they need. Otherwise use a permitted shared route. "
                "Distinguish your evidence from assumptions about other inputs."
            )
        if repair_job:
            restricted = repair_job.disabled(harness.kit, harness.permissions)
            omit_tools += restricted
        elif review_stage == "review":
            from swarm_lab.harness.acceptance import review_restrictions
            restricted = review_restrictions(harness.kit, harness.permissions)
            omit_tools += restricted
        return await harness.run_turn(
            TurnRequest(
                agent_id=agent.id, round_index=round_index, goal=goal,
                max_tokens=config.reply_limit(agent.id),
                max_work_steps=MAX_TOOL_STEPS,
                max_invalid_replies=MAX_INVALID_REPLIES,
                profile=TurnProfile(
                    build_prompt=lambda context: harness.with_environment(
                        study_prompt(context), omit_tools=(tuple(harness.permissions) if context.delivery_only else
                            tuple(harness.permissions - {"fs_write"}) if context.submission_only else omit_tools),
                        actions=True,
                        assignment=("Research is complete. Choose say or pass. No more tools."
                                    if context.delivery_only else repair_job.goal(submissions) if repair_job else assignment),
                        focus_work=focus_work, independent_panel=isinstance(repair_job, PanelJob),
                        file_leads=config.file_leads if not review_stage else None,
                        fresh_board=config.context_policy.fresh_board,
                        runtime_guide=config.context_policy.runtime_guide,
                        track_changes=bool(space.changes and not repair_job and phase == "main"),
                        response_deadline=(config.work_rounds if config.context_policy.response_round and phase == "main" else None),
                        final_barrier=config.context_policy.final_barrier and phase == "main",
                        closing_turn=config.context_policy.final_barrier and phase == "main" and round_index == config.rounds,
                        responding=config.context_policy.response_round and phase == "main" and round_index == config.work_rounds,
                    ), supplement=recap_text,
                    supplement_chars=CRITIQUE_CHARS if revision else RECAP_CHARS,
                    supplement_source=f"mentor_critique event {critique_round}" if revision else "run traces",
                    continue_after_work_message=config.purpose == "work",
                    final_writer=config.final_writer if assignment else None,
                    # Panel reads are annotated with quote IDs. Their offsets do not
                    # describe the original file, and they use a separate evidence rule.
                    context_policy=(config.context_policy.model_copy(update={"recall_pages": False, "retain_results": {}})
                                    if isinstance(repair_job, PanelJob) else config.context_policy),
                    token_allowance=token_allowance,
                    available_tools=frozenset(name for name in harness.permissions.difference(omit_tools)
                                              if harness.kit.get(name)),
                    allow_tool_shorthand=True,
                    review_context=bool(active_criteria(plugin, staged=config.staged_review, panel=config.panel_source))
                    or config.require_roundup_evidence,
                    talk_follow_up=("Sent. Continue only if you have unfinished work in your current role. Otherwise pass."
                                    if focus_work else
                        "Your message was sent. Tools are still available this turn. "
                        "Read a handed file, write, claim, search, publish, inspect, or pass."
                    ),
                ),
            ),
            TurnPorts(
                context=context, complete=complete, tool=execute, interact=execute, observe=observe, stop=stop,
                memory=harness.memory_port(lambda: list(agent.memory), round_index=round_index,
                                           isolated=isinstance(repair_job, PanelJob)),
                persistence=turn_persistence,
                replay_before_projection=replay_before_projection,
                denied_tool=lambda call: execute(call, denied=True),
                review_hint=review_hint if rechecking else None,
            ),
        )

    def _fresh_recap(
        self,
        *,
        run_id: str,
        plugin: TeamworkPlugin,
        space: SwarmSpace,
        messages: list[SwarmMessage],
        agents: list[AgentState],
    ) -> str:
        traces = self.store.list_traces(run_id)
        observation = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=traces,
            messages=messages,
            agents=agents,
            space=space,
            artifact_markdown=_canonical_artifact_text(plugin, space),
        )
        annotate_observation(plugin, space, observation, traces)
        recap_full = build_run_recap(
            observation=observation,
            traces=traces,
            messages=messages,
            agents=agents,
        )
        return bound_text(recap_full, RECAP_CHARS, durable="run traces")

    async def _apply_action(
        self, *, action: dict[str, Any], trace: TraceLog, agent: AgentState,
        harness: AgentHarness, round_index: int, phase: str = "main",
        link: dict[str, Any] | None = None, **kwargs: Any,
    ) -> dict[str, Any]:
        # Legacy callers may supply a tool envelope directly. Resolve it before
        # recording effects so routing, provenance and execution see the same action.
        action = normalize_interaction(action)
        if action.get("action") not in ACTION_KINDS:
            return {"tried": action, "ok": False, "delivered_to": [], "error": "Invalid interaction fields."}

        async def invoke() -> dict[str, Any]:
            return await self._dispatch_action(
                action=action, trace=trace, agent=agent, harness=harness,
                round_index=round_index, phase=phase, link=link, **kwargs,
            )

        kind = str(action.get("action") or "say")
        if kind == "pass":
            return await invoke()
        resource = None
        if kind == "tool":
            operation = str(action.get("tool") or "")
            spec = harness.kit.get(operation)
            effect = spec.effect if spec else "opaque"
            args = action.get("args") if isinstance(action.get("args"), dict) else {}
            path = args.get("path")
            scope, _ = resolve_agent_tool_scope(operation, args, kit=harness.kit)
            if isinstance(path, str) and scope and effect in {"local_read", "workspace"}:
                resource = {"path": path[:280], "scope": scope}
            if operation in {"work_list", WORK_UPDATE, WORK_WAIT} and type(args.get("id")) is int:
                resource = {"work_item_id": str(args["id"]), "scope": "shared"}
        else:
            operation = kind
            path = action.get("path")
            effect = "workspace" if kind == "handoff" and path else "board"
            if effect == "workspace" and isinstance(path, str):
                resource = {"path": path[:280], "scope": "recipient"}
        return await record_action_effect(
            trace, agent_id=agent.id, round_index=round_index, phase=phase,
            operation=operation, effect=effect, resource=resource, link=link or {}, invoke=invoke,
        )

    async def _dispatch_action(
        self,
        *,
        run_id: str,
        config: RunConfig,
        plugin: TeamworkPlugin,
        agent: AgentState,
        round_index: int,
        space: SwarmSpace,
        harness: AgentHarness,
        channel: CollaborationPort,
        messages: list[SwarmMessage],
        trace: TraceLog,
        action: dict[str, Any],
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        tokens: int,
        cost: float,
        latency_ms: float,
        phase: str = "main",
        link: dict[str, Any] | None = None,
        record_review_candidate: bool = True,
        before_projection: Callable[[], None] | None = None,
        disabled_tools: tuple[str, ...] = (),
        turn_denied: bool = False,
        repair_job: repair.Assignment | None = None,
        submissions: set[str] | None = None,
        panel_reads: list | None = None,
        has_next_turn: bool = True,
    ) -> dict[str, Any]:
        link = link or {}
        kind = str(action.get("action") or "say")
        if kind == "pass":
            return {"tried": {"action": "pass"}, "ok": True, "public_message": ""}
        if isinstance(repair_job, PanelJob) and kind != "tool":
            return {"tried": {"action": kind}, "ok": False, "error": "Panel review is independent. Read, check or pass."}
        if kind == "tool":
            tool = str(action.get("tool") or "").strip()
            args = action.get("args") if isinstance(action.get("args"), dict) else {}
            tool_args = dict(args)
            if tool in {"memory_write", "claim"}:
                tool_args["_action_ref"] = link.get("action_id")
            if tool == WORK_UPDATE:
                action_id = link.get("action_id")
                tool_args["_operation_id"] = f"{phase}:{action_id}" if action_id else None
            if tool == "memory_write":
                tool_args["round"] = round_index
            scope, scope_error = resolve_agent_tool_scope(tool, args, kit=harness.kit)
            lock = (
                locks["space"]
                if scope == "shared" or tool in {"publish", "inspect_artifact", "claim", "plan_update"}
                else None
            )
            started_tool = time.perf_counter()
            permission_denied = tool not in harness.permissions
            spec = harness.kit.get(tool)
            research_source = spec.research_source if spec else None
            if tool in disabled_tools:
                outcome = {"ok": False, "tool": tool, "error_code": "stage_restriction",
                           "error": "Tool unavailable in this stage. Follow the assigned task or pass."}
            elif repair_job and (error := repair_job.error(tool, scope, args.get("path"), submissions or set())):
                outcome = {"ok": False, "tool": tool, "error_code": "outside_assignment", "error": error}
            elif permission_denied:
                error = f"{tool} is not permitted for {agent.id}"
                if tool == "publish" and "fs_write" in harness.permissions:
                    error += ". Use fs_write with scope shared, path and your full text in args.content."
                outcome = {"ok": False, "tool": tool, "error": error}
            elif turn_denied:
                error = ("Waiting requires independent scheduling and a later scheduled main turn for this agent"
                         if tool == WORK_WAIT else "Tool unavailable this turn. Choose a listed tool or pass.")
                outcome = {"ok": False, "tool": tool, "error_code": "turn_restriction", "error": error}
            elif (research_source and getattr(plugin, "plan_path", None)
                  and not space.shared.artifact((plugin.plan_path,))):
                outcome = {"ok": False, "tool": tool, "error": f"Publish or coordinate the shared {plugin.plan_path} before search."}
            elif tool == "cast_vote" and (choice := self.store.first_ballot(run_id, agent.id)):
                outcome = {"ok": False, "tool": tool,
                           "error": f"Already voted for {choice}. Your first vote counts. Contribute or pass."}
            elif (phase == "blog" and tool in ("publish", "fs_write")
                  and args.get("path") in plugin.observation.artifact_names):
                outcome = {"ok": False, "tool": tool, "error": "Deck closed. Only update the team blog or notes."}
            elif scope_error:
                outcome = {"ok": False, "tool": tool, "error": scope_error, "error_code": "invalid_scope"}
            elif tool == WORK_WAIT and not _can_wait_for_work(config, phase, round_index, has_next_turn):
                outcome = {
                    "ok": False, "tool": tool,
                    "error": "Waiting requires independent scheduling and a later scheduled main turn for this agent",
                }
            elif lock is None:
                outcome = await harness.run_tool(
                    round_index=round_index,
                    tool=tool,
                    args=tool_args,
                    live_search=config.provider != "mock",
                    search_fn=plugin.search,
                )
            else:
                async with lock:
                    decision = f"{phase}:{link['turn_id']}" if link.get("turn_id") else None
                    path = str(args.get("path") or "")
                    prior = (space.seen.get(agent.id, {}).copy() if decision and tool in
                             {"fs_read", "inspect_artifact"} else None)
                    blocked = self._shared_write_guard(space, harness, agent.id, tool, args, scope)
                    if (not blocked and decision and scope == "shared" and tool in {"fs_write", "publish"}
                            and harness.read_decision.get(path) == decision):
                        blocked = {"ok": False, "tool": tool, "error_code": "unread_write_version",
                                   "error": "This reply requested the current version. Compare the read result "
                                            "before submitting a revision in a later reply."}
                    panel_receipt = None
                    if blocked is None and isinstance(repair_job, PanelJob) and tool == "peer_check":
                        panel_receipt = repair_job.receipt(args, panel_reads or [], link.get("turn_id"))
                        if not panel_receipt or space.shared.last_write(args["path"]).get("write_id") != repair_job.write_id:
                            blocked = {"ok": False, "tool": tool, "error_code": "panel_evidence",
                                       "error": "Use one displayed ID in args.passage or a single exact 12–360 character span in args.quote. Do not join passages. Read the assigned version first if needed."}
                    if blocked is None and repair_job and tool == "fs_write":
                        from swarm_lab.harness.output_constraints import revision_error, submission_error
                        if error := submission_error(args.get("path"), args.get("content"), config.output_constraints):
                            blocked = {"ok": False, "tool": tool, "error_code": "output_constraint", "error": error}
                        elif error := revision_error(plugin, space.shared, args.get("path"), args.get("content")):
                            blocked = {"ok": False, "tool": tool, "error_code": "revision_conflict", "error": error}
                    if blocked is not None:
                        outcome = blocked
                    else:
                        outcome = await harness.run_tool(
                            round_index=round_index,
                            tool=tool,
                            args=tool_args,
                            live_search=config.provider != "mock",
                            search_fn=plugin.search,
                        )
                        if prior is not None and outcome.get("ok"):
                            for name, version in space.seen.get(agent.id, {}).items():
                                if prior.get(name) != version:
                                    harness.read_decision[name] = decision
                        if panel_receipt and outcome.get("ok"):
                            outcome["result"]["panel"] = panel_receipt
            tool_latency_ms = round((time.perf_counter() - started_tool) * 1000, 2)
            wrote_path = ""
            result = outcome.get("result") if isinstance(outcome.get("result"), dict) else {}
            repeat = None
            if space.project and space.project.trials and phase == "main" and not repair_job:
                # Serial on the event loop, after successful tool execution, before the next prompt.
                repeat = space.project.trials.observe(agent.id, tool, outcome)
                if repeat and not space.project.trials.mode:
                    outcome["team_trial"] = repeat
            work_item = result.get("work_item") if outcome.get("ok") and tool == WORK_UPDATE else None
            waits = bool(outcome.get("ok") and tool == WORK_WAIT)
            notify = space.work_board.on_revision if space.work_board is not None else None
            if notify is not None:
                if work_item is not None:
                    notify(work_topic(work_item["id"]), work_item["revision"])
                elif waits:
                    notify(work_topic(result["id"]), result["current_revision"])
            if before_projection is not None:
                before_projection()
            if research_source:
                outcome["research_source"] = research_source
            if outcome.get("ok") and link.get("action_id") and (
                tool in {"fs_read", "inspect_artifact", "work_list"}
                or (tool == "memory_read" and (result.get("value") or result.get("memory_refs")))
                or (spec is not None and spec.reference_field and result.get(spec.reference_field))
            ):
                result["read_ref"] = link["action_id"]
            if isinstance(result.get("wrote"), dict):
                wrote_path = str(result["wrote"].get("path") or "")
            memory_touch = tool in {"memory_read", "memory_write", "plan_update", "context_focus"} or str(args.get("path") or wrote_path) == MEMORY_FILE
            if not memory_touch:
                harness.last_tool = json.dumps({"tool": tool, **outcome}, ensure_ascii=True)
            if outcome.get("ok") and not result.get("skipped"):
                harness.remember(f"{tool} {wrote_path or args.get('path') or args.get('key') or ''}".strip(), round_index)
                if wrote_path:
                    harness.note_file(wrote_path, round_index=round_index, size=int((result.get("wrote") or {}).get("bytes") or 0))
                if tool == "web_search":
                    query = str((result or {}).get("query") or args.get("query") or "")
                    private_path = _store_private_search(space, agent.id, round_index, result)
                    shared_path = None
                    if config.share_search_results:
                        space.searches.append({"agent_id": agent.id, "query": query, "round": str(round_index)})
                        shared_path = _store_shared_search(space, agent.id, round_index, result)
                    if isinstance(result, dict):
                        if private_path:
                            result["private_path"] = private_path
                        if shared_path:
                            result["shared_path"] = shared_path
                            result["share"] = "Hits posted to the shared board. Later searches may replace them."
                            result["scope"] = "shared"
                        if private_path or shared_path:
                            harness.last_tool = json.dumps({"tool": tool, **outcome}, ensure_ascii=True)
                if tool == "inspect_artifact" and record_review_candidate:
                    harness.last_inspect = {
                        "path": result.get("path"),
                        "rendered_path": result.get("rendered_path"),
                        "rendered_excerpt": str(result.get("rendered_excerpt") or "")[:400],
                        "after_mentor": phase == "mentor_revision",
                    }
                if tool == "fs_read" and scope == "shared":
                    harness.read_shared_paths.add(str(args.get("path") or wrote_path))
            if result.get("skipped") or outcome.get("effect_unknown"):
                state = "skipped" if result.get("skipped") else "outcome unknown"
                note_memory(agent, f"round {round_index}: {tool} {state}", config.memory_limit)
            else:
                record_tool_memory(agent, round_index, tool, scope, str(wrote_path or args.get("path") or ""),
                                   bool(outcome.get("ok")), config.memory_limit)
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
                        **({"research_source": research_source} if research_source else {}),
                        **({"team_trial": repeat} if repeat else {}),
                        "ok": outcome.get("ok"),
                        "error": outcome.get("error"),
                        **({"error_code": outcome["error_code"]} if outcome.get("error_code") else {}),
                        **({"permission_denied": True} if permission_denied else {}),
                        **({"outcome_unknown": True} if outcome.get("effect_unknown") else {}),
                        "result": _trim_result(outcome.get("result")),
                        "latency_ms": tool_latency_ms,
                        **link,
                    },
                )
                seq_box["seq"] = self._event(
                    run_id,
                    seq_box["seq"],
                    "tool_call",
                    agent_id=agent.id,
                    payload={"round": round_index, "tool": tool, "ok": outcome.get("ok"), "scope": scope, **link},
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
                if tool in {"fs_write", "publish", "assemble_private", "marp_render", "view_render"} and wrote:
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
                            "write_id": wrote.get("write_id"),
                            "sha256": wrote.get("sha256"),
                            "source_write_id": wrote.get("source_write_id"),
                            "tool": tool,
                            **link,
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
                    self._trace_artifact_stage(
                        trace,
                        plugin=plugin,
                        agent_id=agent.id,
                        round_index=round_index,
                        path=str(wrote.get("path") or ""),
                        revision=bool(wrote.get("revision")),
                        phase=phase,
                    )
            return {
                "tried": {"action": "tool", "tool": tool, "args": _trim_args(args)},
                "ok": bool(outcome.get("ok")),
                "error": outcome.get("error"),
                **({"error_code": outcome["error_code"]} if outcome.get("error_code") else {}),
                "result": outcome.get("result"),
                **({"team_trial": outcome["team_trial"]} if "team_trial" in outcome else {}),
                **({"yield_turn": True} if waits else {}),
                "_effect_receipt": {
                    "outcome_unknown": outcome.get("effect_unknown"),
                    "work_item": work_item,
                },
            }

        if kind == "meet":
            neighbors = neighbors_for_agent(config, round_index, agent.id)
            # Only an omitted audience is an open invitation. Never broaden an explicit request.
            requested = action.get("with", action.get("attendees", neighbors))
            reachable = set(neighbors)
            if (
                not isinstance(requested, list) or not requested
                or ("with" in action and "attendees" in action)
                or any(not isinstance(peer, str) or peer not in reachable for peer in requested)
            ):
                return {
                    "tried": {"action": "meet", "with": requested},
                    "ok": False, "delivered_to": [], "public_message": "",
                    "error": "Meeting requires a nonempty list of reachable teammates. No invitations sent.",
                }
            attendees = list(dict.fromkeys(requested))
            text = truncate(str(action.get("text") or "Can we meet?").strip(), config.max_message_chars)
            message_id = await self._deliver(
                run_id=run_id,
                config=config,
                agent=agent,
                round_index=round_index,
                recipients=attendees,
                text=text,
                channel=channel,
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
                "_effect_receipt": {"message_id": message_id},
                "delivered_to": attendees,
                "public_message": "" if "with" in action else text,
            }

        message_text = str(action.get("text") or "").strip()
        if kind == "say" and (not message_text or message_text in {"…", "..."}):
            return {"tried": {"action": "say"}, "ok": False, "error": "Provide message text or pass.",
                    "delivered_to": [], "public_message": ""}
        text = truncate(message_text or str(action.get("path") or "File transfer"), config.max_message_chars)
        target = str(action.get("to") or "").strip()
        if kind == "say" and target == "team" and config.topology == "broadcast_board":
            target = ""
        directed = bool(target) and kind in {"say", "handoff"}
        unrestricted = config.topology in {"fully_connected", "broadcast_board"}
        neighbors = [] if directed and unrestricted else neighbors_for_agent(config, round_index, agent.id)
        recipients = neighbors
        path = str(action.get("path") or "").strip()
        moved: dict[str, Any] = {}
        handoff_id = link.get("action_id") if kind == "handoff" else None
        if kind == "say" and target:
            reachable = target in neighbors or unrestricted
            if target == agent.id or target not in space.private or not reachable:
                return {
                    "tried": {"action": "say", "to": target, "text": text},
                    "ok": False,
                    "error": f"{target} is not reachable",
                    "delivered_to": [],
                    "public_message": "",
                }
            recipients = [target]
        change = None
        if kind == "say" and ("change_path" in action or "decision" in action):
            try:
                if not space.changes or not target or phase != "main" or repair_job:
                    raise ValueError("Versioned requests require tracking and a named peer in the main phase.")
                if len(" ".join(message_text.split())) > min(640, config.max_message_chars):
                    raise ValueError(f"Shorten the change message to {min(640, config.max_message_chars)} characters.")
                if config.context_policy.response_round and round_index >= config.work_rounds and "change_path" in action:
                    raise ValueError("New change requests closed before this round. Report the unresolved issue via say.")
                change = space.changes.prepare(space.shared, agent.id, target, action, link.get("uses", ()))
            except (ValueError, OSError) as exc:
                return {"tried": {"action": "say", "to": target}, "ok": False, "error": str(exc),
                        "delivered_to": [], "public_message": ""}
        if kind == "handoff":
            if not target or target == agent.id or target not in space.private:
                return {
                    "tried": {"action": "handoff", "to": None, "path": path or None, "text": text},
                    "ok": False,
                    "error": "handoff needs a named, registered teammate",
                }
            recipients = [target] if target in neighbors or unrestricted else []
            if not recipients:
                return {
                    "tried": {"action": "handoff", "to": target, "path": path or None, "text": text},
                    "ok": False,
                    "error": f"{target} is not reachable",
                }
            text = truncate(f"HANDOFF to {target}: {text}", config.max_message_chars)
            if path:
                async with locks["space"]:
                    try:
                        moved = space.handoff_file(
                            agent.id, target, path, round_index=round_index, handoff_id=handoff_id
                        )
                    except (FileNotFoundError, ValueError, OSError, KeyError) as exc:
                        return {
                            "tried": {"action": "handoff", "to": target, "path": path, "text": text},
                            "ok": False,
                            "error_code": "missing_handoff_file" if isinstance(exc, FileNotFoundError) else "handoff_rejected",
                            "error": (f"File {path} is missing. Hand off an existing project file. "
                                      "If allowed, create it with fs_write in private scope and wait for success first."
                                      if isinstance(exc, FileNotFoundError) else str(exc)),
                        }
                path = moved["path"]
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
        message_id = await self._deliver(
            run_id=run_id,
            config=config,
            agent=agent,
            round_index=round_index,
            recipients=recipients,
            text=text,
            channel=channel,
            messages=messages,
            trace=trace,
            seq_box=seq_box,
            locks=locks,
            tokens=tokens,
            latency_ms=latency_ms,
            cost=cost,
            change=change,
        )
        if change:
            space.changes.delivered(message_id, agent.id, target, text, change)
        elif space.changes and kind == "say" and target and not repair_job and phase == "main":
            space.changes.remember(message_id, agent.id, target, text)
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
                        "handoff_id": handoff_id,
                        "message_id": message_id,
                        "source_scope": moved.get("source_scope"),
                        "source_path": moved.get("source_path"),
                        "source_write_id": moved.get("source_write_id"),
                        "recipient_write_id": moved.get("write_id"),
                        "sha256": moved.get("sha256"),
                        **link,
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
        public = "" if directed else text
        return {
            "tried": {"action": kind, "to": target or None, "path": path or None, "text": text},
            "handoff_id": handoff_id,
            "_effect_receipt": {"message_id": message_id, "wrote": moved},
            "ok": bool(recipients),
            "delivered_to": recipients,
            "public_message": public,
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
        channel: CollaborationPort,
        messages: list[SwarmMessage],
        trace: TraceLog,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
        tokens: int,
        latency_ms: float,
        cost: float,
        change: dict | None = None,
    ) -> str:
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
        recipients = await channel.publish(message)
        message.recipients = recipients
        messages.append(message)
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
                    "message_id": message.id,
                    **({"change": change} if change else {}),
                    "tagged": getattr(channel, "tag_messages", False),
                    "sender": agent.id,
                    "recipients": recipients,
                    "text": text,
                },
            )
        return message.id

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
        budget_lock: asyncio.Lock,
        seq_box_start: int,
        trace: TraceLog,
        run_round: int,
        should_stop: Callable[[], bool],
    ) -> dict[str, Any]:
        seq = seq_box_start
        accepted_attempt: dict[str, Any] = {}
        mentor_turn = f"mentor.{critique_round}"
        if config.provider == "mock" or provider_name == "mock":
            text = mock_critique(critique_round=critique_round, deck=deck, blog=blog)
            tokens = 0
            cost = 0.0
        else:
            if provider is None:
                raise ProviderError(f"{provider_name} mentor is unavailable")

            def _trace_mentor(payload: dict[str, Any]) -> None:
                row = {**payload, "turn_id": mentor_turn}
                trace.add("model_attempt", row)
                if row.get("state") == "settled" and not row.get("error") and not row.get("bound_violated"):
                    accepted_attempt["attempt_id"] = row.get("attempt_id")

            result = await complete_admitted(
                provider,
                fit_messages(mentor_messages(deck=deck, blog=blog, critique_round=critique_round)),
                model=model,
                max_tokens=max(config.max_tokens, 400),
                attempts=config.retry_attempts,
                budget=budget,
                lock=budget_lock,
                provider_name=provider_name,
                use_luna_responses=config.luna_responses,
                should_stop=should_stop,
                attempt_trace=_trace_mentor,
                attempt_context={
                    "round": run_round, "agent_id": "mentor", "phase": "mentor",
                    "call": "critique", "critique_round": critique_round, "turn_id": mentor_turn,
                },
            )
            text = result.text.strip() if result is not None else ""
            tokens = (result.input_tokens + result.output_tokens) if result is not None else 0
            cost = token_cost(provider_name, result.input_tokens, result.output_tokens, model) if result else 0.0
            if not text:
                reason = "mentor_empty_reply" if result is not None else "mentor_not_admitted"
                payload = {
                    "round": run_round,
                    "after_round": run_round,
                    "phase": "mentor",
                    "critique_round": critique_round,
                    "reason": reason,
                    "skipped": ["mentor_revision"],
                    "provider": provider_name,
                    "model": model,
                    "turn_id": mentor_turn,
                    "attempt_id": accepted_attempt.get("attempt_id"),
                    "tokens": tokens,
                    "cost_usd": cost,
                }
                trace.add("downstream_skipped", payload)
                seq = self._event(run_id, seq, "downstream_skipped", agent_id="mentor", payload=payload)
                return {"text": None, "seq": seq}
        trace.add(
            "mentor_critique",
            {
                "round": run_round,
                "critique_round": critique_round,
                "agent_id": "mentor",
                "text": text,
                "provider": provider_name,
                "model": model,
                "turn_id": f"mentor.{critique_round}",
                "attempt_id": accepted_attempt.get("attempt_id") if provider_name != "mock" else None,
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
                "turn_id": f"mentor.{critique_round}",
                "attempt_id": accepted_attempt.get("attempt_id") if provider_name != "mock" else None,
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
        brief = read_shared_brief_safe(space)
        return {
            "agent_id": agent.id,
            "heard": heard,
            "listing": harness.listing(),
            "shared_files": space.shared.list_files("."),
            "private_files": harness.private.list_files("."),
            "last_tool": harness.last_tool,
            "memory": list(agent.memory),
            "memory_file": harness.memory_file(),
            "neighbors": neighbors_for_agent(config, round_index, agent.id),
            "model": agent.model,
            "private_goal": agent.private_goal,
            "agent_ids": list(space.private),
            "shared_reads": brief.get("reads") or [],
            "claims": {item["key"]: item["agent_id"] for item in space.open_claims()},
            "shared_writers": {
                path: writer
                for path in space.shared.list_files(".")
                if (writer := _last_shared_writer(space, path))
            },
        }

    async def _open_shared_context(
        self,
        *,
        space: SwarmSpace,
        harness: AgentHarness,
        agent: AgentState,
        round_index: int,
        trace: TraceLog,
        seq_box: dict[str, int],
        locks: dict[str, asyncio.Lock],
    ) -> dict[str, Any]:
        from swarm_lab.harness.coordination import read_shared_brief

        async with locks["space"]:
            brief = read_shared_brief(space)
        return brief

    def _trace_artifact_stage(
        self,
        trace: TraceLog,
        *,
        plugin: TeamworkPlugin,
        agent_id: str,
        round_index: int,
        path: str,
        revision: bool,
        phase: str,
    ) -> None:
        from swarm_lab.harness.coordination import artifact_paths

        names = set(artifact_paths(plugin.observation.artifact_names))
        if path not in names:
            return
        kind = "revision" if revision else "draft"
        trace.add(
            kind,  # type: ignore[arg-type]
            {
                "round": round_index,
                "agent_id": agent_id,
                "path": path,
                "after_mentor": phase == "mentor_revision",
            },
        )

    def _shared_write_guard(
        self,
        space: SwarmSpace,
        harness: AgentHarness,
        agent_id: str,
        tool: str,
        args: dict[str, Any],
        scope: str,
    ) -> dict[str, Any] | None:
        """Read shared context before a shared write. Skip a teammate's unchanged file."""
        from swarm_lab.harness.coordination import (
            duplicate_teammate_write,
            incoming_shared_text,
            shared_text,
        )

        if tool in {"marp_render", "view_render"} and scope == "shared":
            rendered = "deck.html" if tool == "marp_render" else "view.html"
            existing = shared_text(space, rendered)
            source = str(args.get("path") or ("slides.md" if tool == "marp_render" else "lunchbox.html"))
            from swarm_lab.harness.tools import render_matches_source

            if existing is not None and render_matches_source(space.shared, tool, source, rendered):
                return {
                    "ok": True,
                    "tool": tool,
                    "result": {
                        "skipped": True,
                        "path": rendered,
                        "reason": f"{rendered} already matches the current {source}",
                        "read": existing[:400],
                    },
                }
            return None
        if tool not in {"publish", "fs_write"}:
            return None
        if tool == "fs_write" and scope != "shared":
            return None
        path = str(args.get("path") or "")
        if not path:
            return None
        incoming = incoming_shared_text(space, agent_id, tool, args)
        skipped = duplicate_teammate_write(space, agent_id, path, incoming)
        if skipped:
            return {"ok": True, "tool": tool, "result": skipped}
        from swarm_lab.harness.coordination import stale_shared_write

        stale = stale_shared_write(space, agent_id, path)
        if stale:
            return {"ok": False, "tool": tool, "error": stale, "error_code": "unread_write_version"}
        return None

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
        harness: AgentHarness | None = None,
        phase: str = "main",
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
        if harness is not None and harness.last_inspect:
            inspected = harness.last_inspect
            trace.add(
                "self_review",
                {
                    "round": round_index,
                    "agent_id": agent.id,
                    "path": inspected.get("path"),
                    "rendered_path": inspected.get("rendered_path"),
                    "judgment": reasoning,
                    "after_mentor": bool(inspected.get("after_mentor") or phase == "mentor_revision"),
                    "rendered_excerpt": inspected.get("rendered_excerpt"),
                },
            )
            harness.last_inspect = None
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
            harness = harnesses.get(agent.id)
            if harness is None:
                continue
            summary = consolidate_memory(
                agent,
                config.memory_limit,
                round_index=round_index,
                phase=phase,
            )
            try:
                harness.remember(summary["summary"], round_index)
            finally:
                harness.store.release()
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


def parse_turn(
    text: str, *, finish_reason: str | None = None, actions_only: bool = False
) -> dict[str, Any]:
    """Read a live reply as private reasoning plus every JSON action object.

    Text before the JSON stays private. Ordinary braces stay in speech.
    A cut-off or invalid action object is an error, not a public message.
    """
    if actions_only:
        return parse_actions(text)
    cleaned = (text or "").strip()
    objects, spans, broken = extract_action_objects(cleaned)
    reasoning = ""
    actions: list[dict[str, Any]] = []
    for payload in objects:
        if not reasoning:
            reasoning = _reasoning_from_payload(payload)
        if isinstance(payload.get("actions"), list):
            actions.extend(
                item for item in payload["actions"] if isinstance(item, dict) and item.get("action")
            )
        elif payload.get("action"):
            actions.append(dict(payload))
            if not reasoning:
                reasoning = _reasoning_from_payload(payload)
    prefix = cleaned[: spans[0][0]].strip() if spans else ""
    suffix = cleaned[spans[-1][1] :].strip() if spans else ""
    if prefix and not reasoning:
        reasoning = prefix
    if suffix and not reasoning:
        reasoning = suffix
    truncated = (finish_reason or "").lower() in {"length", "max_tokens"}
    if any(not isinstance(a["action"], str) or (a["action"] == "tool" and
           (not isinstance(a.get("tool"), str) or not isinstance(a.get("args", {}), dict))) for a in actions):
        return {"reasoning": reasoning, "speech": "", "actions": [], "broken": True,
                "error": "Use a string for action and tool names and an object for tool arguments."}
    if broken or (truncated and ('"action"' in cleaned or '"actions"' in cleaned) and not actions):
        return {
            "reasoning": reasoning,
            "speech": "",
            "actions": [],
            "broken": True,
            "error": "The action JSON was cut off or invalid. Send the action again.",
        }
    spoken = ""
    if not actions:
        spoken = JSON_FENCE.sub("", cleaned).strip()
        if spoken.lower().startswith("reasoning:"):
            first, _, rest = spoken.partition("\n")
            reasoning = reasoning or first.split(":", 1)[-1].strip()
            spoken = rest.strip()
        if spoken.lower() in {"", "ok", "pass", "silent"}:
            actions = [{"action": "pass"}]
            spoken = ""
        else:
            actions = [{"action": "say", "text": spoken or cleaned}]
    if not reasoning:
        spoken_text = spoken or (cleaned if not objects else "")
        if not spoken_text:
            spoken_text = next(
                (
                    str(action.get("text") or "").strip()
                    for action in actions
                    if action.get("action") == "say" and str(action.get("text") or "").strip()
                ),
                "",
            )
        if spoken_text and spoken_text.lower() not in {"ok", "pass", "silent"}:
            reasoning = spoken_text
    actions = [{k: v for k, v in action.items() if k not in _PRIVATE_FIELDS} for action in actions]
    return {"reasoning": reasoning, "speech": spoken, "actions": actions}


_PRIVATE_FIELDS = ("reasoning", "private_reasoning", "thought", "thinking", "rationale")


def _reasoning_from_payload(payload: dict[str, Any]) -> str:
    for key in _PRIVATE_FIELDS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def parse_action(text: str) -> dict[str, Any]:
    turn = parse_turn(text)
    actions = list(turn.get("actions") or [{"action": "pass"}])
    action = dict(actions[0])
    action["reasoning"] = turn.get("reasoning") or ""
    if turn.get("speech"):
        action["speech"] = turn["speech"]
    return action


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
        convention_winner=(observation.get("decision") or {}).get("winner"),
        message_volume=message_volume,
        free_riding=round(len(free_riders) / n, 4),
        task_success=(observation.get("deliverable") or {}).get("state") == "present" and bool(
            (observation.get("decision") or {}).get("accepted", True)
            and (observation.get("acceptance") or {}).get("accepted", True)
            and observation.get("roundup_evidence_ok", True)
            and observation.get("contribution_report", {}).get("met", True)
            and ("objective_result" not in observation or observation["objective_result"].get("passed") is True)
        ),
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
