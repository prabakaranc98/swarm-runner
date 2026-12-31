from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from swarm_lab import __version__
from swarm_lab.config import get_settings
from swarm_lab.experiments.catalog import experiment_catalog, get_experiment
from swarm_lab.experiments.resolve import StartRunRequest
from swarm_lab.harness.manager import get_run_manager
from swarm_lab.harness.study_scheduler import StudyRecoveryError
from swarm_lab.harness.types import MAX_SOCIAL_AGENTS, MAX_TEAMWORK_AGENTS, SCALE_PRESETS
from swarm_lab.providers import ProviderError, ProviderRegistry
from swarm_lab.schemas import (
    CompletionRequest,
    CompletionResult,
    HealthResponse,
    LabStatus,
    NotesRequest,
)

settings = get_settings()
registry = ProviderRegistry(settings)

app = FastAPI(
    title="Agent Swarm Study Lab",
    version=__version__,
    description="Custom swarm engine with an instrumented harness.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.lab_ui_origin,
        "http://localhost:4317",
        "http://127.0.0.1:4317",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _refuse_cross_site(request: Request) -> None:
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in {"same-origin", "none"}:
        raise HTTPException(status_code=403, detail="Cross-site request refused")


def _manager():
    return get_run_manager(settings, registry)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="swarm-lab-engine", version=__version__)


@app.get("/status", response_model=LabStatus)
async def status() -> LabStatus:
    return LabStatus(
        status="ok",
        mock_mode=registry.mock_mode(),
        default_provider=registry.default_provider(),
        providers=registry.statuses(),
        harness_ready=True,
        experiments_ready=True,
    )


@app.post("/complete", response_model=CompletionResult)
async def complete(payload: CompletionRequest, request: Request) -> CompletionResult:
    _refuse_cross_site(request)
    try:
        provider = registry.get(payload.provider)
        return await provider.complete(
            payload.messages,
            model=payload.model,
            max_tokens=payload.max_tokens,
        )
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/harness")
async def harness_info() -> dict:
    return {
        "ready": True,
        "topologies": [
            "random_pairs",
            "ring",
            "small_world",
            "fully_connected",
            "broadcast_board",
        ],
        "incentives": ["individual", "shared", "competing"],
        "speak_policies": ["all", "round_robin", "random_subset"],
        "n_agents": {"min": 1, "max": MAX_TEAMWORK_AGENTS},
        "social_population": {"min": 3, "max": MAX_SOCIAL_AGENTS},
        "providers": ["mock", "openai", "mistral", "anthropic"],
        "experiments": [row["id"] for row in experiment_catalog()["experiments"]],
        "scheduling_modes": ["rounds", "independent"],
        "scale_presets": list(SCALE_PRESETS),
        "experiments_ready": True,
    }


@app.get("/experiments")
async def list_experiments() -> dict:
    catalog = experiment_catalog()
    settings = get_settings()
    if settings.openai_luna_responses_account_verified and settings.openai_api_key:
        catalog["strict_capstone_models"]["openai"] = "gpt-6-luna"
    return catalog


@app.get("/experiments/{experiment_id}")
async def experiment_detail(experiment_id: str) -> dict:
    try:
        return get_experiment(experiment_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Experiment not found") from exc


@app.post("/runs")
async def start_run(payload: StartRunRequest, request: Request) -> dict:
    _refuse_cross_site(request)
    try:
        record = await _manager().start(payload)
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return record.model_dump()


@app.post("/runs/estimate")
async def estimate_run(payload: StartRunRequest, request: Request) -> dict:
    _refuse_cross_site(request)
    try:
        return _manager().estimate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/runs")
async def list_runs(limit: int = 50, compact: bool = False) -> dict:
    records = _manager().list(limit=max(1, min(limit, 200)))
    from swarm_lab.experiments.registry import is_teamwork_experiment
    return {"runs": [{**record.model_dump(exclude={"analysis"} if compact else None),
                      "teamwork": is_teamwork_experiment(record.config.experiment)} for record in records]}


@app.get("/activity")
async def activity() -> dict:
    return {"active": _manager().store.active_progress()}


@app.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict:
    record = _manager().get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return record.model_dump()


@app.post("/runs/{run_id}/stop")
async def stop_run(run_id: str, request: Request) -> dict:
    _refuse_cross_site(request)
    try:
        record = await _manager().stop(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc
    except StudyRecoveryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return record.model_dump()


@app.post("/runs/{run_id}/resume")
async def resume_run(run_id: str, request: Request) -> dict:
    _refuse_cross_site(request)
    try:
        record = await _manager().resume(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc
    except StudyRecoveryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return record.model_dump()


@app.get("/runs/{run_id}/parallel")
def parallel(run_id: str):
    import sqlite3
    from contextlib import closing
    from swarm_lab.harness.parallel import measure

    uri = _manager().store.path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as reader:
        result = measure(reader, run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return result


@app.get("/runs/{run_id}/outputs")
def run_outputs(run_id: str, archive: str | None = None):
    from fastapi.responses import Response
    from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
    from swarm_lab.harness.outputs import collect_outputs, output_zip

    manager = _manager()
    record = manager.get(run_id)
    if record is None or not is_teamwork_experiment(record.config.experiment):
        raise HTTPException(status_code=404, detail="Team run not found")
    plugin = get_teamwork_plugin(record.config.experiment)
    saved = manager.store.get_teamwork(run_id) if record.finished_at else None
    try:
        result = collect_outputs(manager.workspace_root, record.id, plugin, saved)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Shared submissions unavailable") from exc
    if archive is None:
        if record.config.min_contributors:
            if record.finished_at:
                # Terminal status belongs to the frozen observation even after a local file edit.
                result["contributions"] = (saved or {}).get("contribution_report")
            else:
                from swarm_lab.harness.contributions import ContributionBoard, writers
                from swarm_lab.harness.kit import kit_for, permissions_for
                from swarm_lab.harness.workspace import Workspace
                kit = kit_for(plugin)
                roster = plugin.build_agents(record.config)
                perms = {agent.id: permissions_for(record.config, agent.id, kit) for agent in roster}
                shared = Workspace(manager.workspace_root / record.id / "shared", initialize=False)
                result["contributions"] = ContributionBoard(
                    shared, plugin.contribution_rule, writers(record.config, roster, perms), record.config.min_contributors,
                ).report()
        if record.finished_at:
            result["evaluation"] = manager.store.output_review(run_id, result["snapshot"])
            if saved and saved.get("common_goal"):
                from contextlib import closing
                import sqlite3
                from swarm_lab.harness.goal_audit import goal_audit
                with closing(sqlite3.connect(manager.store.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    result["coordination"] = goal_audit(db, run_id, record.config.model_dump(), saved["common_goal"])
        return result
    if archive != result["snapshot"]:
        raise HTTPException(status_code=409, detail="Outputs changed. Refresh before downloading.")
    return Response(output_zip(result["files"]), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="outputs-{record.id[:8]}.zip"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    })


@app.get("/runs/{run_id}/participation")
def participation(run_id: str, actor: str | None = None, before: int | None = Query(None, ge=1, le=2**63-1)):
    manager = _manager()
    record = manager.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    result = manager.store.participation(run_id, record.config.n_agents, actor, before)
    from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
    study = record.config.experiment
    plugin = get_teamwork_plugin(study) if is_teamwork_experiment(study) else None
    from swarm_lab.harness.review_policy import active_criteria
    if active_criteria(plugin, staged=record.config.staged_review, panel=record.config.panel_source):
        from swarm_lab.harness.acceptance import evaluate
        from swarm_lab.harness.review_policy import policy_for
        from swarm_lab.harness.workspace import SwarmSpace

        # Completed results belong to the recorded policy. Never retroactively rescore old votes.
        saved = manager.store.get_teamwork(run_id) if record.finished_at else None
        if (saved or {}).get("acceptance"):
            result["gate"] = saved["acceptance"]
        else:
            space = SwarmSpace(manager.workspace_root / run_id, [p["id"] for p in result["agents"]], initialize=False)
            result["gate"] = evaluate(plugin.criteria, space, manager.store.review_receipts(run_id),
                                      plugin.required_artifact_report(space), constraints=record.config.output_constraints,
                                      panel_size=record.config.dispute_panel_size, policy=policy_for(plugin))
    if record.config.experiment == "capstone_roundup":
        from swarm_lab.experiments.capstone.evidence import coverage, note_checks
        from swarm_lab.experiments.registry import get_teamwork_plugin
        from swarm_lab.harness.workspace import SwarmSpace

        space = SwarmSpace(manager.workspace_root / run_id, [p["id"] for p in result["agents"]], initialize=False)
        selected = get_teamwork_plugin(record.config.experiment).canonical_artifact(space)
        receipts = manager.store.roundup_receipts(run_id)
        result["roundup"] = {
            "checks": coverage(selected.get("text") or "", selected, receipts),
            "notes": [row for row, _ in note_checks(space, space.shared.ledger(), receipts)],
        }
    return result


@app.get("/runs/{run_id}/events")
async def run_events(run_id: str, after: int = 0) -> dict:
    if _manager().get(run_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")
    events = _manager().store.list_events(run_id, after=after)
    return {"events": [event.model_dump() for event in events]}


@app.get("/runs/{run_id}/replay")
async def replay_run(run_id: str, view: str = "full") -> dict:
    try:
        return _manager().replay(run_id, view=view)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/snapshot")
async def run_snapshot(run_id: str, round_index: int = Query(alias="round", ge=0, le=2**63 - 1)) -> dict:
    try:
        return _manager().snapshot(run_id, round_index=round_index)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/messages")
def run_messages(
    run_id: str,
    round_index: int | None = Query(default=None, alias="round", ge=0, le=2**63 - 1),
    sender: str | None = None, recipient: str | None = None,
    limit: int = Query(default=100, ge=1, le=100), offset: int = Query(default=0, ge=0, le=2**63 - 1),
    newest_first: bool = False,
) -> dict:
    try:
        return _manager().messages(
            run_id, round_index=round_index, sender=sender, recipient=recipient,
            limit=limit, offset=offset, newest_first=newest_first,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/message-routes")
async def run_message_routes(
    run_id: str,
    round_index: int | None = Query(default=None, alias="round", ge=0, le=2**63 - 1),
    sender: str | None = None, limit: int = Query(default=64, ge=1, le=64),
) -> dict:
    try:
        return _manager().message_routes(run_id, round_index=round_index, sender=sender, limit=limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/teamwork")
async def run_teamwork(run_id: str) -> dict:
    try:
        return _manager().teamwork(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/capstone")
async def run_capstone(run_id: str) -> dict:
    try:
        return _manager().teamwork(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/runtime")
async def run_runtime(run_id: str) -> dict:
    try:
        return _manager().runtime(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/effects")
async def run_effects(run_id: str, limit: int = 100, offset: int = 0, unresolved: bool = False) -> dict:
    try:
        return _manager().effects(run_id, limit=max(1, min(limit, 500)), offset=max(0, offset), unresolved=unresolved)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/trace")
async def run_trace(
    run_id: str, kind: str | None = None, limit: int | None = None, offset: int = 0,
    round_index: int | None = Query(default=None, alias="round", ge=0, le=2**63 - 1),
    through_round: int | None = Query(default=None, ge=0, le=2**63 - 1),
    actor: str | None = None, include_reasoning: bool = True,
) -> dict:
    if round_index is not None and through_round is not None:
        raise HTTPException(status_code=422, detail="Choose either round or through_round.")
    try:
        return _manager().trace(
            run_id, kind=kind, limit=limit, offset=offset, round_index=round_index,
            through_round=through_round, actor=actor, include_reasoning=include_reasoning,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@app.get("/runs/{run_id}/analysis")
async def run_analysis(run_id: str) -> dict:
    record = _manager().get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if record.status in {"queued", "running", "stopping"}:
        return {"run_id": run_id, "status": record.status, "analysis": None}
    try:
        analysis = await _manager().analyze(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"run_id": run_id, "status": record.status, "analysis": analysis.model_dump()}


@app.post("/runs/{run_id}/analyze")
async def analyze_existing_run(run_id: str, request: Request) -> dict:
    _refuse_cross_site(request)
    if _manager().get(run_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        analysis = await _manager().analyze(run_id, force=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"run_id": run_id, "analysis": analysis.model_dump()}


@app.post("/runs/{run_id}/notes")
async def save_run_notes(run_id: str, payload: NotesRequest, request: Request) -> dict:
    _refuse_cross_site(request)
    try:
        record = _manager().save_notes(run_id, payload.notes)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return record.model_dump()


@app.get("/campaigns")
def sdk_campaigns(request: Request) -> list:
    """Read only local reports explicitly enabled in campaign-index.json."""
    _refuse_cross_site(request)
    from pathlib import Path
    from swarm_lab.harness.campaign import campaigns
    return campaigns(Path.cwd() / ".swarm-lab")
