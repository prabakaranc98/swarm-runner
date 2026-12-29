export type ProviderName = "mock" | "openai" | "mistral";

export type TopologyName =
  | "random_pairs"
  | "ring"
  | "small_world"
  | "fully_connected"
  | "broadcast_board";

export type IncentiveKind = "individual" | "shared" | "competing";

export type ExperimentId =
  | "naming_game"
  | "majority"
  | "public_goods"
  | "competing_incentives";

export type RunStatus =
  | "queued"
  | "running"
  | "stopping"
  | "stopped"
  | "completed"
  | "failed"
  | "budget_exhausted";

export type ProviderStatus = {
  name: ProviderName;
  available: boolean;
  default_model: string;
  reason: string | null;
};

export type LabStatus = {
  status: "ok";
  mock_mode: boolean;
  default_provider: ProviderName;
  providers: ProviderStatus[];
  harness_ready: boolean;
  experiments_ready: boolean;
};

export type ExperimentPreset = {
  experiment: ExperimentId;
  preset: number;
  n_agents: number;
  provider: ProviderName;
  topology: TopologyName;
  incentive: IncentiveKind;
  rounds: number;
  committed_fraction?: number;
  stop_on_consensus?: boolean;
  cheap_model_note?: string;
};

export type ExperimentSpec = {
  id: ExperimentId;
  name: string;
  summary: string;
  watch: string[];
  defaults: {
    topology: TopologyName;
    incentive: IncentiveKind;
    committed_fraction?: number;
    stop_on_consensus?: boolean;
  };
  parameters: Record<string, string>;
  presets: ExperimentPreset[];
  scale_presets: number[];
  cheap_models: Record<ProviderName, string>;
};

export type ExperimentCatalog = {
  ready: boolean;
  scale_presets: number[];
  cheap_models: Record<ProviderName, string>;
  experiments: ExperimentSpec[];
};

export type RunConfig = {
  experiment: ExperimentId | "generic";
  preset: number | null;
  n_agents: number;
  topology: TopologyName;
  incentive: IncentiveKind;
  provider: ProviderName;
  model: string | null;
  seed: number;
  rounds: number;
  committed_fraction: number;
  stop_on_consensus: boolean;
  budget_usd: number;
  budget_tokens: number;
  max_message_chars: number;
};

export type CostEstimate = {
  estimated_calls: number;
  estimated_tokens: number;
  estimated_usd: number;
  provider: ProviderName;
  model: string;
};

export type RunMetrics = {
  consensus_time: number | null;
  convention_winner: string | null;
  message_volume: number;
  free_riding: number;
  task_success: boolean;
  polarization: number;
  cost_usd: number;
  tokens: number;
  rounds_completed: number;
  unique_stances: number;
  mean_payoff: number;
};

export type BudgetSnapshot = {
  tokens_used: number;
  cost_usd: number;
  budget_tokens: number;
  budget_usd: number;
  exhausted: boolean;
  reason: string | null;
};

export type RunRecord = {
  id: string;
  status: RunStatus;
  config: RunConfig;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  stop_reason: string | null;
  metrics: RunMetrics | null;
  budget: BudgetSnapshot | null;
  estimate: CostEstimate | null;
  error: string | null;
  notes: string;
  analysis: RunAnalysis | null;
};

export type TraceKind = "communication" | "handoff" | "interaction";

export type TraceEntry = {
  seq: number;
  run_id: string;
  ts: string;
  kind: TraceKind;
  payload: Record<string, unknown>;
};

export type RunAnalysis = {
  source: "llm" | "mock";
  provider: ProviderName;
  model: string;
  generated_at: string;
  summary: string;
  communication: string;
  handoffs: string;
  interactions: string;
  agent_performance: string;
  findings: string[];
  score: number;
  trace_counts: Record<string, number>;
  fallback_reason: string | null;
};

export type AgentState = {
  id: string;
  role: string;
  private_goal: string;
  incentive: IncentiveKind;
  stance: string;
  payoff: number;
  messages_sent: number;
  memory: string[];
};

export type SwarmMessage = {
  id: string;
  run_id: string;
  round: number;
  sender: string;
  recipients: string[];
  text: string;
  stance: string | null;
  tokens: number;
  latency_ms: number;
  cost_usd: number;
};

export type AgentSnapshot = {
  round: number;
  agents: AgentState[];
};

export type ReplayPayload = {
  run: RunRecord;
  agents: AgentState[];
  snapshots: AgentSnapshot[];
  events: unknown[];
  messages: SwarmMessage[];
  metrics: RunMetrics | null;
  trace: TraceEntry[];
  analysis: RunAnalysis | null;
};

export type EstimateResponse = {
  config: RunConfig;
  estimate: CostEstimate;
  live: boolean;
  provider_ready: boolean;
  reason: string | null;
};

export type StartRunPayload = {
  experiment: ExperimentId;
  preset: number;
  n_agents: number;
  topology: TopologyName;
  incentive: IncentiveKind;
  provider: ProviderName;
  model?: string | null;
  seed: number;
  rounds: number;
  committed_fraction?: number;
};

export const TERMINAL_STATUSES: RunStatus[] = [
  "stopped",
  "completed",
  "failed",
  "budget_exhausted",
];

export const SCALE_PRESETS = [3, 8, 20, 50, 100] as const;

export const TOPOLOGIES: { value: TopologyName; label: string }[] = [
  { value: "random_pairs", label: "Random pairs" },
  { value: "ring", label: "Ring" },
  { value: "small_world", label: "Small world" },
  { value: "fully_connected", label: "Fully connected" },
  { value: "broadcast_board", label: "Broadcast board" },
];

export const INCENTIVES: { value: IncentiveKind; label: string }[] = [
  { value: "individual", label: "Individual" },
  { value: "shared", label: "Shared" },
  { value: "competing", label: "Competing" },
];
