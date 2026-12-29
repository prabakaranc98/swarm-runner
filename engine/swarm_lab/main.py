from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from swarm_lab import __version__
from swarm_lab.config import get_settings
from swarm_lab.experiments.catalog import experiment_catalog, get_experiment
from swarm_lab.experiments.resolve import StartRunRequest
from swarm_lab.harness.manager import get_run_manager
from swarm_lab.harness.types import SCALE_PRESETS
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
        "n_agents": {"min": 3, "max": 100},
        "providers": ["mock", "openai", "mistral"],
        "experiments": [
            "naming_game",
            "majority",
            "public_goods",
            "competing_incentives",
            "capstone_roundup",
            "lunchbox_design",
            "open_collective",
            "social_meetup",
            "market_exchange",
            "mechanism_vote",
        ],
        "scale_presets": list(SCALE_PRESETS),
        "experiments_ready": True,
    }


@app.get("/experiments")
async def list_experiments() -> dict:
    return experiment_catalog()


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
async def list_runs(limit: int = 50) -> dict:
    records = _manager().list(limit=max(1, min(limit, 200)))
    return {"runs": [record.model_dump() for record in records]}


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
    return record.model_dump()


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


@app.get("/runs/{run_id}/trace")
async def run_trace(run_id: str, kind: str | None = None, limit: int | None = None, offset: int = 0) -> dict:
    try:
        return _manager().trace(run_id, kind=kind, limit=limit, offset=offset)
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
