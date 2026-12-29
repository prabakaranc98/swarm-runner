from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

from swarm_lab.config import Settings, get_settings
from swarm_lab.harness.analysis import analyze_run, local_analysis
from swarm_lab.harness.artifact_provenance import blog_artifacts
from swarm_lab.harness.budget import estimate_cost
from swarm_lab.harness.engine import SwarmEngine
from swarm_lab.harness.observe import observe_teamwork, score_blog
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunAnalysis, RunConfig, RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.registry import ProviderRegistry


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
        if config.provider == "openai":
            return self.registry.settings.openai_model
        return self.registry.settings.mistral_model

    async def start(self, config: RunConfig | object) -> RunRecord:
        from swarm_lab.experiments.resolve import resolve_run_config

        config = resolve_run_config(config)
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
        self.store.create_run(record)
        stop_flag = asyncio.Event()
        self._stop_flags[run_id] = stop_flag
        task = asyncio.create_task(self._execute(run_id, config, stop_flag))
        self._tasks[run_id] = task
        return self.store.get_run(run_id) or record

    async def _execute(
        self,
        run_id: str,
        config: RunConfig,
        stop_flag: asyncio.Event,
    ) -> None:
        self.store.update_run(run_id, status="running", started_at=utc_now())
        try:
            await self.engine.run(run_id, config, should_stop=stop_flag.is_set)
            if config.purpose != "work":
                await self._analyze_quietly(run_id)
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
            self._tasks.pop(run_id, None)
            self._stop_flags.pop(run_id, None)

    def get(self, run_id: str) -> RunRecord | None:
        return self.store.get_run(run_id)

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
        self.store.update_run(run_id, status="stopping")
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
        return {
            "config": config.model_dump(),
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
            from swarm_lab.experiments.registry import is_teamwork_experiment

            if record.analysis is not None and (
                record.analysis.evidence is not None or not is_teamwork_experiment(record.config.experiment)
            ):
                return record.analysis
            return local_analysis(self.store, record)
        return await analyze_run(self.store, self.registry, run_id)

    async def _analyze_quietly(self, run_id: str) -> None:
        try:
            record = self.store.get_run(run_id)
            if record and record.analysis is None:
                self.store.save_analysis(run_id, local_analysis(self.store, record))
        except Exception:  # noqa: BLE001 - analysis must not hide the run result
            return

    def trace(
        self,
        run_id: str,
        *,
        kind: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        traces = self.store.list_traces(run_id, kind=kind, limit=limit, offset=offset)
        return {
            "run_id": run_id,
            "counts": self.store.trace_counts(run_id),
            "trace": [entry.model_dump() for entry in traces],
            "kind": kind,
            "limit": limit,
            "offset": offset,
        }

    def replay(self, run_id: str, *, view: str = "full") -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        summary = view == "summary"
        traces = [] if summary else self.store.list_traces(run_id)
        events = [] if summary else [event.model_dump() for event in self.store.list_events(run_id)]
        teamwork = self._teamwork_view(run_id)
        return {
            "run": record.model_dump(),
            "agents": [agent.model_dump() for agent in self.store.latest_snapshot(run_id)],
            "snapshots": self.store.snapshots(run_id),
            "events": events,
            "messages": [message.model_dump() for message in self.store.list_messages(run_id)],
            "metrics": record.metrics.model_dump() if record.metrics else None,
            "trace": [entry.model_dump() for entry in traces],
            "trace_counts": self.store.trace_counts(run_id),
            "analysis": self._replay_analysis(record),
            "analysis_stored": record.analysis.model_dump() if record.analysis else None,
            "teamwork": teamwork,
            "capstone": teamwork,
            "view": "summary" if summary else "full",
        }

    def teamwork(self, run_id: str) -> dict:
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(run_id)
        payload = self._teamwork_view(run_id)
        return {"run_id": run_id, "teamwork": payload, "capstone": payload}

    def _replay_analysis(self, record: RunRecord) -> dict | None:
        """Show the same local evidence as GET /analysis without rewriting stored history."""
        from swarm_lab.experiments.registry import is_teamwork_experiment

        stored = record.analysis
        if stored is not None and (
            stored.evidence is not None or not is_teamwork_experiment(record.config.experiment)
        ):
            return stored.model_dump()
        if record.status in {"queued", "running", "stopping"}:
            return stored.model_dump() if stored else None
        return local_analysis(self.store, record).model_dump()

    def _teamwork_view(self, run_id: str, *, refresh: bool = True) -> dict | None:
        """Keep the finalized run observation and attach a read-only current workspace view."""
        from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment

        stored = self.store.get_teamwork(run_id)
        record = self.store.get_run(run_id)
        if record is None or not is_teamwork_experiment(record.config.experiment):
            return stored
        if not refresh:
            return stored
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
        space = SwarmSpace(self.workspace_root / run_id, [agent.id for agent in agents])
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
        annotate = getattr(plugin, "annotate_observation", None)
        if callable(annotate):
            annotate(space, fresh)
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
                fresh.get("work_split"),
                deck_produced=bool(fresh.get("deck_produced")),
                meetings=fresh.get("meetings") or [],
                message_count=len(messages),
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
        from swarm_lab.harness.kit import AGENT_ENVIRONMENT, PARALLEL_EXECUTION, kit_for, permissions_for

        kit = kit_for(plugin)
        payload["tool_kit"] = list(payload.get("tool_kit") or kit.names())
        payload["execution"] = payload.get("execution") or PARALLEL_EXECUTION
        if not payload.get("environments"):
            payload["environments"] = {
                agent.id: {
                    "agent_id": agent.id,
                    "parts": list(AGENT_ENVIRONMENT),
                    "workspace": str(space.agent(agent.id).root),
                    "database": str(space.agent(agent.id).root / "agent.sqlite"),
                    "memory": "memory/journal.md",
                    "permissions": sorted(permissions_for(record.config, agent.id, kit)),
                }
                for agent in agents
            }
        return payload

    def capstone(self, run_id: str) -> dict:
        return self.teamwork(run_id)


def _identity_changed(finalized: dict | None, current: dict | None) -> bool:
    left = (finalized or {}).get("artifact_identity") or {}
    right = (current or {}).get("artifact_identity") or {}
    if not left and not right:
        return False
    return (left.get("path"), left.get("sha256"), left.get("version")) != (
        right.get("path"),
        right.get("sha256"),
        right.get("version"),
    )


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
