from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from swarm_lab.config import Settings, get_settings
from swarm_lab.experiments.plugin import annotate_observation, artifact_status, required_artifact_report
from swarm_lab.harness.analysis import analyze_run, local_analysis
from swarm_lab.harness.analysis_evidence import TEAMWORK_EVIDENCE_VERSION
from swarm_lab.harness.artifact_provenance import blog_artifacts
from swarm_lab.harness.budget import estimate_cost
from swarm_lab.harness.context_documents import ContextDocument
from swarm_lab.harness.engine import SwarmEngine
from swarm_lab.harness.effects import effect_rows, effect_summary
from swarm_lab.harness.observe import observe_teamwork, score_blog
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.study_scheduler import StudyAlreadyOwned, StudyRecoveryError, load_study_checkpoint, lock_study
from swarm_lab.harness.types import AgentState, RunAnalysis, RunConfig, RunRecord
from swarm_lab.harness.workspace import SwarmSpace, Workspace
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.registry import ProviderRegistry


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _current_analysis(record: RunRecord) -> RunAnalysis | None:
    from swarm_lab.experiments.registry import is_teamwork_experiment

    stored = record.analysis
    if stored is not None and (
        stored.evidence_version == TEAMWORK_EVIDENCE_VERSION
        or not is_teamwork_experiment(record.config.experiment)
    ):
        return stored
    return None


class RunManager:
    def __init__(
        self,
        db_path: str | Path,
        registry: ProviderRegistry,
    ) -> None:
        self.store = RunStore(db_path)
        self.registry = registry
        settings = get_settings()
        configured = Path(settings.swarm_workspace_path)
        workspace_root = str(configured if configured.is_absolute() else Path(db_path).resolve().parent / "workspaces")
        if Path(db_path).resolve().parent != Path(settings.swarm_db_path).resolve().parent:
            workspace_root = str(Path(db_path).resolve().parent / "workspaces")
        self.engine = SwarmEngine(self.store, registry, workspace_root=workspace_root)
        self.workspace_root = Path(workspace_root)
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop_flags: dict[str, asyncio.Event] = {}

    def close(self) -> None:
        self.store.close()

    def _default_model(self, config: RunConfig) -> str:
        if config.model:
            return config.model
        if config.provider == "mock":
            return "mock-scripted"
        if config.provider == "anthropic":
            return "claude-sonnet-5-6"
        if config.provider == "openai":
            return self.registry.settings.openai_model
        return self.registry.settings.mistral_model

    async def start(self, config: RunConfig | object) -> RunRecord:
        from swarm_lab.experiments.resolve import as_run_request, resolve_run_config

        request = as_run_request(config)
        config = resolve_run_config(request)
        if config.panel_source:
            from swarm_lab.harness.panel_replay import validate_source
            validate_source(self.store, config)
        if config.provider != "mock":
            self.registry.get(config.provider)
            from swarm_lab.harness.teamwork import validate_strict_backends

            validate_strict_backends(config, self.registry)
        model = self._default_model(config)
        run_id = uuid.uuid4().hex
        record = RunRecord(
            id=run_id,
            status="queued",
            config=config,
            created_at=utc_now(),
            estimate=estimate_cost(config, model),
        )
        self.store.create_run(record, documents=request.context_documents)
        self._launch(record)
        return self.store.get_run(run_id) or record

    async def resume(self, run_id: str) -> RunRecord:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status != "running" or record.config.scheduling != "independent" or run_id in self._tasks:
            raise StudyRecoveryError("Only an abandoned independent run can resume")
        root = self.workspace_root / run_id
        ownership = lock_study(root)
        try:
            record = self.store.get_run(run_id)
            if record is None or record.status != "running":
                raise StudyRecoveryError("Run status changed before recovery")
            checkpoint = self._validated_checkpoint(record, root)
            if record.config.provider != "mock":
                self.registry.get(record.config.provider)
                from swarm_lab.harness.teamwork import validate_strict_backends

                validate_strict_backends(record.config, self.registry)
            self._launch(record, checkpoint=checkpoint, ownership=ownership)
        except BaseException:
            ownership.close()
            raise
        return record

    def _launch(
        self, record: RunRecord, *, checkpoint: dict | None = None, ownership: BinaryIO | None = None,
    ) -> None:
        run_id = record.id
        stop_flag = asyncio.Event()
        self._stop_flags[run_id] = stop_flag
        task = asyncio.create_task(self._execute(run_id, record.config, stop_flag, checkpoint, ownership))
        if ownership is not None:
            task.add_done_callback(lambda _task: ownership.close())
        self._tasks[run_id] = task

    async def _execute(
        self,
        run_id: str,
        config: RunConfig,
        stop_flag: asyncio.Event,
        checkpoint: dict | None,
        ownership: BinaryIO | None,
    ) -> None:
        from swarm_lab.experiments.registry import is_teamwork_experiment
        held = None
        try:
            if ownership is None and is_teamwork_experiment(config.experiment):
                held = lock_study(self.workspace_root / run_id)
            if checkpoint is None:
                if not self.store.mark_running(run_id, utc_now()):
                    if not self.store.stop_requested(run_id):
                        return
                    stop_flag.set()
            monitor = asyncio.create_task(self._watch_stop(run_id, stop_flag))
            try:
                await self.engine.run(
                    run_id, config, should_stop=stop_flag.is_set, resume_checkpoint=checkpoint, ownership=ownership or held,
                    stop_event=stop_flag,
                )
            finally:
                monitor.cancel()
                await asyncio.gather(monitor, return_exceptions=True)
            if config.purpose != "work":
                await self._analyze_quietly(run_id)
        except StudyAlreadyOwned:
            # Another process has the lock. Never overwrite that owner's status.
            return
        except ProviderError as exc:
            current = self.store.get_run(run_id)
            if current and current.status != "failed":
                self.store.update_run(
                    run_id,
                    status="failed",
                    finished_at=utc_now(),
                    stop_reason="provider_error",
                    error=str(exc),
                )
            await self._analyze_quietly(run_id)
        except Exception as exc:  # noqa: BLE001
            current = self.store.get_run(run_id)
            if current and current.status != "failed":
                self.store.update_run(
                    run_id,
                    status="failed",
                    finished_at=utc_now(),
                    stop_reason="error",
                    error=str(exc),
                )
            await self._analyze_quietly(run_id)
        finally:
            if held is not None:
                held.close()
            self._tasks.pop(run_id, None)
            self._stop_flags.pop(run_id, None)

    async def _watch_stop(self, run_id: str, flag: asyncio.Event) -> None:
        """Wake even an idle scheduler when another dashboard process requests a stop."""
        while not flag.is_set():
            if self.store.stop_requested(run_id):
                flag.set()
                return
            await asyncio.sleep(0.25)

    def get(self, run_id: str) -> RunRecord | None:
        return self.store.get_run(run_id)

    async def wait(self, run_id: str) -> RunRecord:
        """Join a run owned by this manager, including its final persistence."""
        task = self._tasks.get(run_id)
        if task is not None:
            await asyncio.shield(task)
        record = self.get(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status in {"queued", "running", "stopping"}:
            raise RuntimeError("Run is active in another worker or needs recovery")
        return record

    def list(self, *, limit: int = 50) -> list[RunRecord]:
        return self.store.list_runs(limit=limit)

    async def stop(self, run_id: str) -> RunRecord:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status in {"completed", "stopped", "failed", "budget_exhausted"}:
            return record
        flag = self._stop_flags.get(run_id)
        if flag is not None:
            flag.set()
        elif record.status == "running" and self._recovery(record) is not None:
            raise StudyRecoveryError("This worker has already exited. Inspect recovery before changing the run.")
        self.store.request_stop(run_id)
        task = self._tasks.get(run_id)
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=8)
            except TimeoutError:
                pass
        updated = self.store.get_run(run_id)
        return updated or record

    def estimate(self, payload: object) -> dict:
        from swarm_lab.experiments.resolve import resolve_run_config

        config = resolve_run_config(payload)
        if config.panel_source:
            from swarm_lab.harness.panel_replay import validate_source
            validate_source(self.store, config)
        model = self._default_model(config)
        estimate = estimate_cost(config, model)
        live = config.provider != "mock"
        provider_ready = True
        reason = None
        if live:
            try:
                self.registry.get(config.provider)
                from swarm_lab.harness.teamwork import validate_strict_backends

                validate_strict_backends(config, self.registry)
            except ProviderError as exc:
                provider_ready = False
                reason = str(exc)
        from collections import Counter
        from swarm_lab.experiments.registry import is_teamwork_experiment
        from swarm_lab.harness.models import assign_agent_models
        assigned = {model: config.n_agents}
        if live and is_teamwork_experiment(config.experiment):
            assigned = dict(Counter(assign_agent_models(config, [f"a{i:03d}" for i in range(config.n_agents)]).values()))
        return {
            "config": config.model_dump(),
            "model_counts": assigned,
            "recent_usage": self.store.comparable_usage(config) if live else None,
            "estimate": estimate.model_dump(),
            "live": live,
            "provider_ready": provider_ready,
            "reason": reason,
        }

    def save_notes(self, run_id: str, notes: str) -> RunRecord:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        cleaned = notes.strip()
        if len(cleaned) > 2000:
            raise ValueError("notes must be 2000 characters or fewer")
        self.store.update_run(run_id, notes=cleaned)
        updated = self.store.get_run(run_id)
        if updated is None:
            raise KeyError(run_id)
        return updated

    async def analyze(self, run_id: str, *, force: bool = False) -> RunAnalysis:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        if record.status in {"queued", "running", "stopping"}:
            raise ValueError("analysis is available after the run finishes")
        if not force:
            return _current_analysis(record) or local_analysis(self.store, record)
        return await analyze_run(self.store, self.registry, run_id)

    async def _analyze_quietly(self, run_id: str) -> None:
        try:
            record = self.store.get_run(run_id)
            if record and record.analysis is None:
                self.store.save_analysis(run_id, local_analysis(self.store, record))
        except Exception:  # noqa: BLE001 - analysis must not hide the run result
            return

    def runtime(self, run_id: str) -> dict:
        from swarm_lab.harness.telemetry import runtime_telemetry

        record = self.get(run_id)
        if record is None:
            raise KeyError(run_id)
        return {"run_id": run_id, "status": record.status, "recovery": self._recovery(record),
                "effects": effect_summary(self._recorded_effects(run_id)),
                "runtime": runtime_telemetry(self.store.list_traces(run_id, kind="agent_turn"))}

    def _recorded_effects(self, run_id: str) -> list[dict]:
        return effect_rows([
            *self.store.list_traces(run_id, kind="model_attempt"),
            *self.store.list_traces(run_id, kind="effect"),
        ])

    def effects(self, run_id: str, *, limit: int, offset: int, unresolved: bool) -> dict:
        if self.get(run_id) is None:
            raise KeyError(run_id)
        rows = self._recorded_effects(run_id)
        matching = [row for row in rows if row["state"] in {"open", "unknown"}] if unresolved else rows
        return {
            "run_id": run_id, "summary": effect_summary(rows), "total_matching": len(matching),
            "effects": matching[offset:offset + limit], "limit": limit, "offset": offset,
        }

    def _recovery(self, record: RunRecord) -> dict | None:
        if (record.status in {"running", "stopping"} and record.config.scheduling == "rounds"
                and record.id not in self._tasks):
            try:
                with lock_study(self.workspace_root / record.id, create=False):
                    return {"available": False, "detail": "Round worker exited. Saved submissions remain available. "
                            "This schedule cannot resume between actions. Audit the interrupted run before retrying."}
            except (StudyAlreadyOwned, FileNotFoundError):
                return None
        if (record.status != "running" or record.config.scheduling != "independent" or record.id in self._tasks):
            return None
        root = self.workspace_root / record.id
        try:
            with lock_study(root, create=False):
                checkpoint = self._validated_checkpoint(record, root)
        except StudyAlreadyOwned:
            return None
        except FileNotFoundError:
            return {"available": False, "detail": "This run has no durable study checkpoint."}
        except StudyRecoveryError as exc:
            return {"available": False, "detail": str(exc)}
        if "turn_cursor" in checkpoint:
            return {"available": True, "detail": "A saved action cursor is available. Resume to continue this turn."}
        if progress := checkpoint.get("phase_progress"):
            next_phase = progress["next_phase"]
            stage = {
                "main_summary": "the main work summary",
                "blog": "the remaining blog work",
                "mentor": "the next critique cycle",
                "finalization": "finalization",
            }[next_phase]
            return {
                "available": True, "detail": f"The finished work is saved. Resume to continue with {stage}.",
                "next_phase": next_phase,
            }
        return {"available": True, "detail": "A committed checkpoint is available. Resume to continue the study."}

    def _validated_checkpoint(self, record: RunRecord, root: Path) -> dict:
        checkpoint = load_study_checkpoint(root, record.id)
        try:
            documents = self.store.context_documents(record.id)
        except ValueError as exc:
            raise StudyRecoveryError("The saved run context could not be read") from exc
        _validate_recovery_capabilities(record.config, checkpoint, documents)
        return checkpoint

    def trace(
        self,
        run_id: str,
        *,
        kind: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        round_index: int | None = None,
        through_round: int | None = None,
        actor: str | None = None,
        include_reasoning: bool = True,
    ) -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        filters = {"round_index": round_index, "through_round": through_round, "actor": actor, "include_reasoning": include_reasoning}
        traces = self.store.list_traces(run_id, kind=kind, limit=limit, offset=offset, **filters)
        return {
            "run_id": run_id,
            "counts": self.store.trace_counts(run_id, **filters),
            "trace": [entry.model_dump() for entry in traces],
            "kind": kind,
            "limit": limit,
            "offset": offset,
        }

    def replay(self, run_id: str, *, view: str = "full") -> dict:
        from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
        from swarm_lab.harness.study_progress import study_progress

        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        dashboard = view == "dashboard"
        summary = view in {"summary", "dashboard"}
        traces = [] if summary else self.store.list_traces(run_id)
        events = [] if summary else [event.model_dump() for event in self.store.list_events(run_id)]
        snapshot_summaries = self.store.snapshot_summaries(run_id) if dashboard else []
        latest_round = snapshot_summaries[-1]["round"] if snapshot_summaries else None
        agents = self.store.latest_snapshot(run_id, round_index=latest_round)
        message_summaries = self.store.message_summaries(run_id) if dashboard else []
        dashboard_message_count = sum(row["messages"] for row in message_summaries) if dashboard else None
        teamwork = self._teamwork_view(run_id, agents=agents, dashboard_message_count=dashboard_message_count)
        recovery = self._recovery(record)
        phases = []
        if is_teamwork_experiment(record.config.experiment):
            progress_events = self.store.study_progress_events(run_id)
            if progress_events or record.status in {"queued", "running", "stopping"}:
                phases = study_progress(
                    record.config, get_teamwork_plugin(record.config.experiment), progress_events,
                    status=record.status, interrupted=recovery is not None,
                )
        if dashboard and teamwork is not None:
            teamwork = _dashboard_observation(teamwork)
        return {
            "run": {**record.model_dump(exclude={"analysis"} if dashboard else None),
                    "teamwork": is_teamwork_experiment(record.config.experiment)},
            "recovery": recovery,
            "phases": phases,
            "agents": [agent.model_dump() for agent in agents],
            "snapshots": [] if dashboard else self.store.snapshots(run_id),
            **({"snapshot_summaries": snapshot_summaries} if dashboard else {}),
            "events": events,
            "messages": [] if dashboard else [message.model_dump() for message in self.store.list_messages(run_id)],
            **({"message_summaries": message_summaries} if dashboard else {}),
            "metrics": record.metrics.model_dump() if record.metrics else None,
            "trace": [entry.model_dump() for entry in traces],
            "trace_counts": self.store.trace_counts(run_id),
            "analysis": self._replay_analysis(record),
            "teamwork": teamwork,
            **({} if dashboard else {
                "analysis_stored": record.analysis.model_dump() if record.analysis else None,
                "capstone": teamwork,
            }),
            "view": "dashboard" if dashboard else "summary" if summary else "full",
        }

    def snapshot(self, run_id: str, *, round_index: int) -> dict:
        if self.store.get_run(run_id) is None:
            raise KeyError(run_id)
        return {"run_id": run_id, "snapshot": self.store.snapshot_at(run_id, round_index=round_index)}

    def messages(
        self, run_id: str, *, round_index: int | None, sender: str | None, recipient: str | None,
        limit: int, offset: int, newest_first: bool,
    ) -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        rows = self.store.list_messages(
            run_id, round_index=round_index, sender=sender, recipient=recipient,
            limit=limit, offset=offset, delivery_order=True, newest_first=newest_first,
        )
        from swarm_lab.experiments.registry import is_teamwork_experiment
        audit = rows and is_teamwork_experiment(record.config.experiment)
        flags = self.store.message_flags(run_id) if audit else {}
        exposure = self.store.message_exposure(run_id, record.config.n_agents, [r.id for r in rows]) if audit else {}
        return {"run_id": run_id, "messages": [
            {**row.model_dump(), **({"exposure": exposure[row.id]} if row.id in exposure else {}),
             **({"flags": flags[row.id]} if row.id in flags else {})} for row in rows]}

    def message_routes(self, run_id: str, *, round_index: int | None, sender: str | None, limit: int) -> dict:
        if self.store.get_run(run_id) is None:
            raise KeyError(run_id)
        return {"run_id": run_id, **self.store.message_routes(run_id, round_index=round_index, sender=sender, limit=limit)}

    def teamwork(self, run_id: str) -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        payload = self._teamwork_view(run_id)
        return {"run_id": run_id, "teamwork": payload, "capstone": payload}

    def _replay_analysis(self, record: RunRecord) -> dict | None:
        """Show the same local evidence as GET /analysis without rewriting stored history."""
        if cached := _current_analysis(record):
            return cached.model_dump()
        if record.status in {"queued", "running", "stopping"}:
            return record.analysis.model_dump() if record.analysis else None
        return local_analysis(self.store, record).model_dump()

    def _teamwork_view(
        self, run_id: str, *, refresh: bool = True, agents: list[AgentState] | None = None,
        dashboard_message_count: int | None = None,
    ) -> dict | None:
        """Keep the finalized run observation and attach a read-only current workspace view."""
        from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment

        stored = self.store.get_teamwork(run_id)
        record = self.store.get_run(run_id)
        if record is None or not is_teamwork_experiment(record.config.experiment):
            return stored
        if not refresh:
            return stored
        archive = (stored or {}).get("dashboard_evidence")
        if (
            dashboard_message_count is not None
            and record.status in {"completed", "stopped", "failed", "budget_exhausted"}
            and archive and archive.get("version") == 1
            and archive.get("messages") == dashboard_message_count
            and archive.get("next_trace_seq") == self.store.next_trace_seq(run_id)
            and (files := archive.get("files"))
        ):
            workspace = Workspace(self.workspace_root / run_id / "shared", initialize=False)
            if workspace.file_stamps(tuple(files)) == files:
                return {**stored, "identity_changed": False}
        if agents is None:
            agents = self.store.latest_snapshot(run_id)
        if not agents:
            if not stored:
                return stored
            payload = dict(stored)
            payload["quality_role"] = "diagnostic"
            payload["evidence_view"] = "finalized"
            payload["finalized"] = dict(stored)
            payload["current"] = None
            payload["identity_changed"] = False
            return payload
        plugin = get_teamwork_plugin(record.config.experiment)
        space = SwarmSpace(self.workspace_root / run_id, [agent.id for agent in agents], initialize=False)
        traces = self.store.list_traces(run_id)
        messages = self.store.list_messages(run_id)
        select = getattr(plugin, "canonical_artifact", None)
        canonical = select(space) if callable(select) else None
        fresh = observe_teamwork(
            spec=plugin.observation,
            workspace=space.shared,
            traces=traces,
            messages=messages,
            agents=agents,
            space=space,
            materialize=False,
            artifact_markdown=(canonical or {}).get("text") if isinstance(canonical, dict) else None,
        )
        annotate_observation(plugin, space, fresh, traces)
        if plugin.observation.artifact_names:
            fresh["deliverable"] = artifact_status(required_artifact_report(plugin, space))
        fresh["quality_role"] = "diagnostic"
        fresh["evidence_view"] = "current"
        if stored:
            payload = dict(stored)
            payload["finalized"] = dict(stored)
            payload["current"] = fresh
            payload["identity_changed"] = _identity_changed(stored, fresh)
            payload["quality_role"] = "diagnostic"
            payload["evidence_view"] = "finalized"
        else:
            payload = dict(fresh)
            payload["finalized"] = None
            payload["current"] = fresh
            payload["identity_changed"] = False
        follow_up = getattr(plugin, "follow_up", None)
        if follow_up is not None:
            current_blog = blog_artifacts(space, follow_up.artifact_names, traces)
            fresh.update(current_blog)
            fresh["blog_quality"] = score_blog(
                fresh.get("blog_markdown"),
                [agent.id for agent in agents],
            )
            payload["current"] = fresh
            if not stored:
                payload.update(current_blog)
                payload["blog_quality"] = fresh["blog_quality"]
            payload["follow_up"] = payload.get("follow_up") or {
                "id": follow_up.id,
                "goal": follow_up.goal,
                "rounds": follow_up.rounds,
            }
        payload["runtime"] = fresh["runtime"]
        for key in (
            "mentor_rounds",
            "dispositions",
            "memory",
            "agent_models",
            "model_note",
            "model_follow",
            "purpose",
            "prompt_condition",
            "system_prompts",
            "analysis_levels",
            "mentor_enabled",
            "lead_id",
            "secondary_incentives",
            "comparison",
            "common_goal",
            "experiment",
            "harness",
            "tool_kit",
            "execution",
            "environments",
        ):
            if stored and key in stored and key not in fresh:
                payload[key] = stored[key]
        from swarm_lab.harness.kit import PARALLEL_EXECUTION

        execution = payload.get("execution")
        if not execution:
            execution = self.store.first_event_payload(run_id, "run_started").get("execution")
        payload["execution"] = {
            **(execution or PARALLEL_EXECUTION),
            "scheduling": record.config.scheduling,
        }
        if not payload.get("environments") or not payload.get("tool_kit"):
            from swarm_lab.harness.agent_harness import describe_environment
            from swarm_lab.harness.capabilities import resolve_capabilities

            capabilities = resolve_capabilities(
                plugin, record.config, (agent.id for agent in agents), documents=self.store.context_documents(run_id),
            )
            payload["tool_kit"] = list(payload.get("tool_kit") or capabilities.kit.names())
            if not payload.get("environments"):
                payload["environments"] = {
                    agent.id: describe_environment(
                        agent.id, space.agent(agent.id), capabilities.permissions[agent.id], capabilities.skills[agent.id],
                    )
                    for agent in agents
                }
        return payload

    def capstone(self, run_id: str) -> dict:
        return self.teamwork(run_id)


def _validate_recovery_capabilities(
    config: RunConfig, checkpoint: dict, documents: Sequence[ContextDocument] = (),
) -> None:
    saved = checkpoint.get("config")
    if isinstance(saved, dict):
        # Older checkpoints predate these optional fields. Preserve every recorded value.
        saved.setdefault("require_roundup_evidence", False)
        saved.setdefault("output_constraints", [])
        saved.setdefault("file_leads", {})
        saved.setdefault("final_writer", None)
        saved.setdefault("max_turn_lead", None)
        saved.setdefault("share_search_results", True)
        saved.setdefault("min_contributors", None)
        saved.setdefault("agent_max_tokens", {})
        saved.setdefault("staged_review", False)
        saved.setdefault("repair_rounds", 0)
        saved.setdefault("dispute_panel_size", 0)
        saved.setdefault("panel_source", None)
        from swarm_lab.harness.context import ContextPolicy
        saved.setdefault("context_policy", ContextPolicy().model_dump()).setdefault("pace_tokens", False)
        saved["context_policy"].setdefault("focus_work", False)
        saved["context_policy"].setdefault("fresh_board", False)
        saved["context_policy"].setdefault("track_changes", False)
        for option in ("response_round", "project_board", "share_trials", "peer_critique", "final_check", "retain_updates"):
            saved["context_policy"].setdefault(option, False)
        saved["context_policy"].setdefault("explicit_decisions", False)
        saved["context_policy"].setdefault("require_final_approval", False)
        saved["context_policy"].setdefault("review_reference", None)
        saved["context_policy"].setdefault("retain_results", {})
        saved["context_policy"].setdefault("recall_pages", False)
        saved["context_policy"].setdefault("trial_snapshot", None)
        saved["context_policy"].setdefault("final_barrier", False)
        saved["context_policy"].setdefault("calls_per_turn", None)
        for key in ("shared_brief", "starting_weights", "trial_skills"):
            saved.setdefault(key, None)
    if saved != config.model_dump(mode="json"):
        raise StudyRecoveryError("The checkpoint belongs to a different run configuration")
    if not (expected := checkpoint.get("capability_fingerprint")):
        return
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.capabilities import resolve_capabilities

    try:
        capabilities = resolve_capabilities(
            get_teamwork_plugin(config.experiment), config, (agent["id"] for agent in checkpoint["agents"]),
            documents=documents,
        )
    except (KeyError, ValueError) as exc:
        raise StudyRecoveryError("An installed capability from the saved run is unavailable") from exc
    if capabilities.fingerprint() != expected:
        raise StudyRecoveryError("The saved run's tool grants, skills, or context differ from the installed capabilities")


def _dashboard_observation(observation: dict) -> dict:
    """Send the interactive replay fields once. Full evidence stays on the replay API."""
    omitted = {"finalized", "current", "system_prompts", "analysis_levels", "memory", "agent_runtime", "dashboard_evidence"}
    result = {key: value for key, value in observation.items() if key not in omitted}
    if "deliverable" not in result:
        report = result.get("artifact_validation") or result.get("artifact_structure")
        if report and "ok" in report:
            result["deliverable"] = artifact_status(report)
    if result.get("artifact_kind") == "slides" and (source := result.get("artifact_markdown") or result.get("deck_markdown")):
        from swarm_lab.harness.presentation import present_deck

        result["presentation"] = present_deck(source)
        result.pop("deck_html", None)
    if environments := result.get("environments"):
        result["environments"] = {
            agent_id: {
                key: value for key, value in env.items()
                if key in {"parts", "permissions", "skills", "database_initialized"}
            }
            for agent_id, env in environments.items()
        }
    current = dict(observation.get("current") or {})
    for payload in (result, current):
        if communication := payload.get("communication_over_time"):
            payload["communication_over_time"] = {"rounds": [
                {key: row[key] for key in ("round", "messages", "meetings", "handoffs") if key in row}
                for row in communication["rounds"]
            ]}
    display_fields = (
        "runtime", "work_graph", "agent_work_time", "work_board", "communication_over_time", "behavior",
        "tool_use", "design_note", "artifact_checks",
    )
    changed = {key: current[key] for key in display_fields if key in current and current[key] != result.get(key)}
    if changed:
        result["current"] = changed
    return result


def _identity_changed(finalized: dict | None, current: dict | None) -> bool:
    earlier = finalized or {}
    latest = current or {}
    for field, keys in (
        ("artifact_identity", ("path", "sha256", "version")),
        ("design_note_identity", ("path", "sha256", "write_id")),
    ):
        if field == "design_note_identity" and field not in earlier:
            continue
        left = earlier.get(field) or {}
        right = latest.get(field) or {}
        if any(left.get(key) != right.get(key) for key in keys):
            return True
    return False


_manager: RunManager | None = None


def get_run_manager(
    settings: Settings | None = None,
    registry: ProviderRegistry | None = None,
) -> RunManager:
    global _manager
    if _manager is None:
        resolved = settings or get_settings()
        _manager = RunManager(resolved.swarm_db_path, registry or ProviderRegistry(resolved))
    return _manager


def reset_run_manager(
    db_path: str | Path,
    registry: ProviderRegistry,
) -> RunManager:
    global _manager
    if _manager is not None:
        _manager.close()
    _manager = RunManager(db_path, registry)
    return _manager
