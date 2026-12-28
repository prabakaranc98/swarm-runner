from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from swarm_lab import __version__
from swarm_lab.config import get_settings
from swarm_lab.providers import ProviderError, ProviderRegistry
from swarm_lab.schemas import (
    CompletionRequest,
    CompletionResult,
    HealthResponse,
    LabStatus,
)

settings = get_settings()
registry = ProviderRegistry(settings)

app = FastAPI(
    title="Agent Swarm Study Lab",
    version=__version__,
    description="Custom swarm engine. Harness internals land in a later slice.",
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
        harness_ready=False,
        experiments_ready=False,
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
