from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from swarm_lab.harness.context import ContextPolicy
from swarm_lab.harness.output_constraints import OutputConstraint
from swarm_lab.schemas import ProviderName

TopologyName = Literal[
    "random_pairs",
    "ring",
    "small_world",
    "fully_connected",
    "broadcast_board",
]
IncentiveKind = Literal["individual", "shared", "competing"]
ExperimentName = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")]
PromptCondition = Literal["implicit", "explicit"]
LabPurpose = Literal["work", "experiment"]
SchedulingMode = Literal["rounds", "independent"]
TurnLead = Annotated[int, Field(strict=True, ge=1, le=200)]
ScalePreset = Literal[3, 8, 20, 50, 100]
SCALE_PRESETS: tuple[int, ...] = (3, 8, 20, 50, 100)
SpeakPolicy = Literal["all", "round_robin", "random_subset"]
RunStatus = Literal[
    "queued",
    "running",
    "stopping",
    "stopped",
    "completed",
    "failed",
    "budget_exhausted",
]
EventKind = Literal[
    "agent_turn",
    "run_started",
    "run_resumed",
    "round_started",
    "prompt",
    "reply",
    "action",
    "message",
    "delivery",
    "agent_update",
    "round_ended",
    "budget",
    "run_stopped",
    "run_finished",
    "run_failed",
    "tool_call",
    "file_write",
    "meeting",
    "private_work",
    "shared_context",
    "follow_up_started",
    "downstream_skipped",
    "mentor_critique",
    "reasoning",
    "memory_summary",
    "work_time",
    "draft",
    "self_review",
    "revision",
]
TraceKind = Literal[
    "review_import",
    "agent_turn",
    "communication",
    "model_attempt",
    "effect",
    "handoff",
    "interaction",
    "tool_call",
    "file_write",
    "meeting",
    "private_work",
    "shared_context",
    "mentor_critique",
    "downstream_skipped",
    "reasoning",
    "memory",
    "work_time",
    "draft",
    "self_review",
    "revision",
]
AnalysisSource = Literal["llm", "mock", "local"]

CAPSTONE_TOKEN_CAP = 8_000_000
CAPSTONE_DEFAULT_BUDGET_TOKENS = 2_000_000
MAX_SOCIAL_AGENTS = 100
MAX_TEAMWORK_AGENTS = 1_000
ReplyLimit = Annotated[int, Field(ge=8, le=16_384)]

DEFAULT_VOCABULARY = ("amber", "cobalt", "dax", "ember", "flint")


class RunConfig(BaseModel):
    experiment: ExperimentName = "generic"
    preset: ScalePreset | None = None
    n_agents: int = Field(default=8, ge=1, le=MAX_TEAMWORK_AGENTS)
    topology: TopologyName = "ring"
    incentive: IncentiveKind = "shared"
    provider: ProviderName = "mock"
    model: str | None = None
    seed: int = 1
    rounds: int = Field(default=6, ge=1, le=200)
    max_message_chars: int = Field(default=280, ge=16, le=2000)
    history_limit: int = Field(default=8, ge=1, le=40)
    memory_limit: int = Field(default=12, ge=1, le=80)
    concurrency: int = Field(default=8, ge=1, le=32)
    scheduling: SchedulingMode = "rounds"
    max_turn_lead: TurnLead | None = None
    share_search_results: bool = Field(default=True, strict=True)
    budget_tokens: int = Field(default=200_000, ge=1)
    budget_usd: float = Field(default=2.0, ge=0)
    speak_policy: SpeakPolicy = "all"
    speak_fraction: float = Field(default=0.5, gt=0, le=1)
    stop_on_consensus: bool = False
    vocabulary: list[str] = Field(default_factory=lambda: list(DEFAULT_VOCABULARY))
    roles: list[str] | None = None
    max_tokens: ReplyLimit = 180
    agent_max_tokens: dict[str, ReplyLimit] = Field(default_factory=dict, max_length=MAX_TEAMWORK_AGENTS)
    retry_attempts: int = Field(default=4, ge=1, le=8)
    committed_fraction: float = Field(default=0.0, ge=0.0, le=0.49)
    target: str | None = None
    prompt_condition: PromptCondition = "implicit"
    purpose: LabPurpose = "experiment"
    agent_models: dict[str, str] | None = None
    model_mix: str | None = None
    luna_responses: bool = False
    mentor_enabled: bool = True
    lead_id: str | None = None
    secondary_incentives: dict[str, str] | None = None
    trial_skills: dict[str, str] | None = None
    starting_weights: tuple[int, int] | None = None
    shared_brief: str | None = Field(default=None, max_length=1200)
    agent_goals: dict[str, str] | None = None
    agent_behavior: dict[str, str] | None = None
    context_policy: ContextPolicy = Field(default_factory=ContextPolicy)
    output_constraints: list[OutputConstraint] = Field(default_factory=list, max_length=64)
    file_leads: dict[str, str] = Field(default_factory=dict, max_length=64)
    final_writer: str | None = Field(default=None, min_length=1, max_length=80)
    min_contributors: int | None = Field(default=None, ge=1, strict=True)
    staged_review: bool = False
    panel_source: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    dispute_panel_size: int = Field(default=0, ge=0, le=1000, strict=True)
    repair_rounds: int = Field(default=0, ge=0, le=198)
    require_roundup_evidence: bool = False
    blog_rounds: int | None = Field(default=None, ge=1, le=8)
    mentor_critique_rounds: int | None = Field(default=None, ge=1, le=4)
    mentor_revision_rounds: int | None = Field(default=None, ge=1, le=4)
    tool_permissions: dict[str, list[str]] | None = None
    agent_skills: dict[str, list[str]] | None = None

    @property
    def work_rounds(self) -> int:
        return self.rounds - int(self.context_policy.final_check)

    def reply_limit(self, actor: str) -> int:
        return self.agent_max_tokens.get(actor, self.max_tokens)


class AgentState(BaseModel):
    id: str
    role: str
    private_goal: str
    incentive: IncentiveKind
    stance: str
    payoff: float = 0.0
    messages_sent: int = 0
    memory: list[str] = Field(default_factory=list)
    model: str | None = None
    provider: str | None = None
    secondary_incentive: str | None = None


class SwarmMessage(BaseModel):
    id: str
    run_id: str
    round: int
    sender: str
    recipients: list[str]
    text: str
    stance: str | None = None
    tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0


class SwarmEvent(BaseModel):
    seq: int
    run_id: str
    ts: str
    kind: EventKind
    agent_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class TraceEntry(BaseModel):
    seq: int
    run_id: str
    ts: str
    kind: TraceKind
    payload: dict[str, Any] = Field(default_factory=dict)


class AnalysisTraceRef(BaseModel):
    seq: int
    kind: TraceKind
    outcome: str


class AnalysisFact(BaseModel):
    label: str
    detail: str
    counts: dict[str, int] = Field(default_factory=dict)
    refs: list[AnalysisTraceRef] = Field(default_factory=list)
    trace_paths: list[list[AnalysisTraceRef]] | None = None
    provenance: dict[str, Any] | None = None


class RunAnalysis(BaseModel):
    source: AnalysisSource
    provider: ProviderName
    model: str
    generated_at: str
    summary: str
    communication: str
    handoffs: str
    interactions: str
    agent_performance: str
    findings: list[str] = Field(default_factory=list)
    score: float = Field(ge=0.0, le=1.0)
    # When evidence is present, the legacy numeric score is a compatibility
    # placeholder, not a measured zero or a quality judgment.
    evidence: list[AnalysisFact] | None = None
    evidence_version: int | None = None
    unverified: list[str] = Field(default_factory=list)
    trace_counts: dict[str, int] = Field(default_factory=dict)
    fallback_reason: str | None = None
    organization: str | None = None
    leadership: str | None = None
    free_riding_notes: str | None = None
    presentation: str | None = None
    subgoals: list[dict[str, Any]] = Field(default_factory=list)
    quality: dict[str, Any] | None = None
    work_split: list[dict[str, Any]] = Field(default_factory=list)
    revisions: list[dict[str, Any]] = Field(default_factory=list)
    figured_out: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    dispositions: dict[str, Any] | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    charged_to_run_budget: bool = False
    accounting_note: str = (
        "Post-run analysis is billed separately and is not charged to the run token budget."
    )


class RunMetrics(BaseModel):
    consensus_time: int | None = None
    convention_winner: str | None = None
    message_volume: int = 0
    free_riding: float = 0.0
    task_success: bool = False
    polarization: float = 0.0
    cost_usd: float = 0.0
    tokens: int = 0
    rounds_completed: int = 0
    unique_stances: int = 0
    mean_payoff: float = 0.0


class BudgetSnapshot(BaseModel):
    tokens_used: int = 0
    cost_usd: float = 0.0
    budget_tokens: int
    budget_usd: float
    exhausted: bool = False
    reason: str | None = None
    cost_by_model: dict[str, float] = Field(default_factory=dict)
    tokens_reserved: int = 0
    cost_reserved: float = 0.0
    strict_tokens: bool = False
    tokens_unknown: int = 0
    cost_unknown: float = 0.0
    unknown_attempts: int = 0
    bound_violated: bool = False


class CostEstimate(BaseModel):
    estimated_calls: int
    estimated_tokens: int
    estimated_usd: float
    provider: ProviderName
    model: str


class RunRecord(BaseModel):
    id: str
    status: RunStatus
    config: RunConfig
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    stop_reason: str | None = None
    metrics: RunMetrics | None = None
    budget: BudgetSnapshot | None = None
    estimate: CostEstimate | None = None
    error: str | None = None
    notes: str = ""
    analysis: RunAnalysis | None = None
