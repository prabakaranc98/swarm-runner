from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["system", "user", "assistant"]
ProviderName = Literal["mock", "openai", "mistral", "anthropic"]


class ChatMessage(BaseModel):
    role: Role
    content: str


class CompletionRequest(BaseModel):
    provider: ProviderName = "mock"
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    max_tokens: int = Field(default=256, ge=1, le=4096)


class CompletionResult(BaseModel):
    text: str
    provider: ProviderName
    model: str
    input_tokens: int
    output_tokens: int
    reported_cost_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    latency_ms: float
    finish_reason: str | None = None


class ProviderStatus(BaseModel):
    name: ProviderName
    available: bool
    default_model: str
    reason: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class LabStatus(BaseModel):
    status: Literal["ok"]
    mock_mode: bool
    default_provider: ProviderName
    providers: list[ProviderStatus]
    harness_ready: bool = True
    experiments_ready: bool = True


class NotesRequest(BaseModel):
    notes: str = Field(default="", max_length=2000)
