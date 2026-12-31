export type ProviderName = "mock" | "openai" | "mistral" | "anthropic";

export type TopologyName =
  | "random_pairs"
  | "ring"
  | "small_world"
  | "fully_connected"
  | "broadcast_board";

export type IncentiveKind = "individual" | "shared" | "competing";

// Study identifiers and form metadata come from the engine catalog.
export type ExperimentId = string;
export type SchedulingMode = "rounds" | "independent";
export type SpeakPolicy = "all" | "round_robin" | "random_subset";

export type PromptCondition = "implicit" | "explicit";
export type LabPurpose = "work" | "experiment";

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
  scheduling?: SchedulingMode;
  concurrency?: number;
  committed_fraction?: number;
  stop_on_consensus?: boolean;
  cheap_model_note?: string;
};

export type ExperimentSpec = {
  review_files?: string[];
  review_when_staged?: boolean;
  contribution_pattern?: string;
  supports_trial_sharing?: boolean;
  supports_final_check?: boolean;
  supports_evidence_board?: boolean;
  supports_token_pacing?: boolean;
  live_only?: boolean;
  supports_change_requests?: boolean;
  id: ExperimentId;
  name: string;
  summary: string;
  watch: string[];
  defaults: {
    topology: TopologyName;
    incentive: IncentiveKind;
    committed_fraction?: number;
    stop_on_consensus?: boolean;
    prompt_condition?: PromptCondition;
  };
  scheduling_modes?: SchedulingMode[];
  runner?: "social" | "teamwork";
  kind?: string;
  default_n_agents?: number;
  tools?: { name: string; scope: string; effect: string; description: string; default_enabled: boolean; version: string }[];
  skills?: { name: string; version: string; description: string }[];
  prompt_conditions?: PromptCondition[];
  parameters: Record<string, string>;
  presets: ExperimentPreset[];
  scale_presets: number[];
  cheap_models: Record<ProviderName, string>;
};

export type ExperimentCatalog = {
  ready: boolean;
  scale_presets: number[];
  teamwork_population_max?: number;
  cheap_models: Record<ProviderName, string>;
  strict_capstone_models?: Partial<Record<ProviderName, string>>;
  review_presets?: Record<string, unknown>;
  experiments: ExperimentSpec[];
};

export type ProgressRow = {
  id: string; status: RunStatus; study: string; provider: ProviderName; scheduling: SchedulingMode;
  planned: number; step: number | null; messages: number; tools: number; writes: number;
  updated: string | null; event: string | null;
};

export type OutputConstraint = {
  path: string;
  unit: "words" | "characters" | "lines";
  minimum: number;
  maximum: number;
};

export type ContextPolicy = {
  pace_tokens?: boolean;
  calls_per_turn?: number;
  final_barrier?: boolean;
  focus_work?: boolean;
  fresh_board?: boolean;
  evidence_board?: boolean;
  runtime_guide?: boolean;
  track_changes?: boolean;
  response_round?: boolean;
  peer_critique?: boolean;
  final_check?: boolean;
  retain_updates?: boolean;
  project_board?: boolean;
  share_trials?: boolean;
  recall_pages?: boolean;
  message_chars?: number;
  evidence_chars?: number;
  excerpt_chars?: number;
  replay_updates?: number;
  memory_entries?: number;
};

export type RunConfig = {
  max_tokens: number;
  agent_max_tokens?: Record<string,number>;
  staged_review?: boolean;
  min_contributors?: number;
  repair_rounds?: number;
  dispute_panel_size?: number;
  panel_source?: string | null;
  context_policy?: ContextPolicy;
  output_constraints?: OutputConstraint[];
  file_leads?: Record<string,string>;
  final_writer?: string | null;
  agent_models?: Record<string,string>;
  tool_permissions?: Record<string,string[]>;
  shared_brief?: string;
  trial_skills?: Record<string, string>;
  agent_goals?: Record<string,string>;
  agent_behavior?: Record<string,string>;
  secondary_incentives?: Record<string,string>;
  experiment: ExperimentId | "generic";
  preset: number | null;
  n_agents: number;
  topology: TopologyName;
  incentive: IncentiveKind;
  provider: ProviderName;
  model: string | null;
  seed: number;
  rounds: number;
  scheduling?: SchedulingMode;
  concurrency?: number;
  committed_fraction: number;
  stop_on_consensus: boolean;
  budget_usd: number;
  budget_tokens: number;
  max_message_chars: number;
  prompt_condition?: PromptCondition;
  purpose?: LabPurpose;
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
  cost_by_model?: Record<string, number>;
  strict_tokens?: boolean;
  tokens_unknown?: number;
  unknown_attempts?: number;
  cost_unknown?: number;
  bound_violated?: boolean;
};

export type RunRecord = {
  teamwork?: boolean;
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

export type TraceKind =
  | "agent_turn"
  | "communication"
  | "model_attempt"
  | "effect"
  | "handoff"
  | "interaction"
  | "tool_call"
  | "file_write"
  | "meeting"
  | "private_work"
  | "shared_context"
  | "mentor_critique"
  | "downstream_skipped"
  | "reasoning"
  | "memory"
  | "work_time"
  | "draft"
  | "self_review"
  | "revision";

export type TraceEntry = {
  seq: number;
  run_id: string;
  ts: string;
  kind: TraceKind;
  payload: Record<string, unknown>;
};

export function containsLegacyReasoning(text: string): boolean {
  // The old teamwork engine copied reasoning into notes, then embedded notes in summaries.
  return /\bround \d+: intended /.test(text);
}

export type RunAnalysis = {
  source: "llm" | "mock" | "local";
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
  evidence?: {
    label: string;
    detail: string;
    counts: Record<string, number>;
    refs: { seq: number; kind: TraceKind; outcome: string }[];
    trace_paths?: { seq: number; kind: TraceKind; outcome: string }[][] | null;
    provenance?: BlogProvenance | null;
  }[] | null;
  unverified?: string[];
  trace_counts: Record<string, number>;
  fallback_reason: string | null;
  accounting_note?: string;
  organization?: string | null;
  leadership?: string | null;
  free_riding_notes?: string | null;
  presentation?: string | null;
  subgoals?: SubgoalEvent[];
  quality?: DeckQuality | null;
  work_split?: WorkSplitRow[];
  revisions?: RevisionEvent[];
  figured_out?: string[];
  unresolved?: string[];
  dispositions?: DispositionObservation | null;
};

export type DispositionScore = {
  label: string;
  score: number;
  notes: string;
};

export type AgentDisposition = {
  agent_id: string;
  initial: {
    taste: DispositionScore;
    judgment: DispositionScore;
    agency: DispositionScore;
    source: string;
    prompt_excerpt: string;
  };
  timeline: {
    round: number;
    cause: string;
    trigger: string;
    from_agent?: string | null;
    taste: DispositionScore;
    judgment: DispositionScore;
    agency: DispositionScore;
    note: string;
  }[];
  final: {
    taste: DispositionScore;
    judgment: DispositionScore;
    agency: DispositionScore;
  };
  shifted: boolean;
};

export type DispositionObservation = {
  agents: AgentDisposition[];
  shifted: string[];
  stayed_fixed: string[];
  shifts: {
    agent_id: string;
    round: number;
    cause: string;
    trigger: string;
    from_agent?: string | null;
    note: string;
  }[];
  summary: string;
};

export type SubgoalEvent = {
  subgoal: string;
  first_round: number | null;
  started_by: string | null;
  evidence: string | null;
  missing?: boolean;
};

export type WorkSplitRow = {
  agent_id: string;
  inferred_role: string;
  messages: number;
  files_written: number;
  activity: number;
  lead: boolean;
  free_ride: boolean;
};

export type RevisionEvent = {
  path: string;
  agent_id: string;
  round: number;
  write_index: number;
};

export type DeckQuality = {
  produced: boolean;
  structure: number;
  coverage?: Record<string, number>;
  coverage_2026?: number;
  coverage_2027?: number;
  clarity: number;
  substance?: number;
  source_quality?: number;
  design?: number;
  diagram?: number;
  hierarchy?: number;
  color?: number;
  curated?: number;
  reviewed: boolean;
  revised: boolean;
  score: number;
  notes: string;
  slide_count?: number;
};

export type BlogStatus = "agent_authored" | "missing" | "unverified";

type PackoutDimensions = [number, number, number];

export type PackoutFit = {
  state: "missing" | "invalid";
  issues: string[];
} | {
  state: "evaluated";
  passed: boolean;
  issues: string[];
  source_lines: [number, number];
  envelope_mm: PackoutDimensions;
  tray_mm: PackoutDimensions;
  clearance_mm: number;
  bays: { id: string; origin_mm: [number, number]; clear_mm: PackoutDimensions }[];
  items: {
    name: string;
    bay: string;
    size_mm: PackoutDimensions;
    placed_mm: PackoutDimensions;
    remaining_mm: PackoutDimensions;
    rotated: boolean;
    fits: boolean;
  }[];
};

export type BlogProvenance = {
  path: string;
  agent_id: string;
  round: number;
  write_id: string;
  sha256: string;
  turn_id: string;
  action_id: string;
  provider: ProviderName;
  source_author_id?: string | null;
  source_action_id?: string | null;
};

export type ProductModel = {
  name: string; color: string; closure: "hinge" | "lift" | "slide";
  envelope_mm: PackoutDimensions; tray_mm: PackoutDimensions;
  bays: { id: string; origin_mm: [number, number]; clear_mm: PackoutDimensions }[];
  use: string; tradeoff: string;
};

export type RegressionScore = {
  n:number; objective:number; coverage:number; bias:number; mae:number;
  interval_score:number; yearly_mae:Record<string,number>;
};

export type TeamworkObservation = {
  acceptance?: { accepted: boolean };
  regression_models?:{agent:string;features:string[];ridge:number;radius:number;reason:string;validation:RegressionScore}[];
  regression_test?:RegressionScore & {agent:string;reference:RegressionScore};
  objective_result?: { name:string; passed:boolean; value:number; baseline:number; direction:"lower"|"higher" };
  roundup_evidence_ok?: boolean;
  pixel_panels?: {path:string;author:string;image:string;caption:string}[];
  lunchbox_concepts?: ProductModel[];
  skill_proposals?: {agent: string; version: string; observation: string; instructions: string}[];
  studio_files?: Record<string,string>;
  policies?: { agent: string; a: number; b: number; lesson: string; validation: number; version: string }[];
  policy_trial?: { agent: string; weights: number[]; baseline_cost: number; candidate_cost: number; instances: number; split: string };
  behavior?: {
    senders: number; largest_sender_count: number; writers: number; shared_reads: number;
    shared_writes: number; linked_writes: number; peer_reads: number; failed_tools: number; expired_claims: number;
    last_write: { agent: string; step: number; path: string; seq: number } | null;
  };
  decision?: {
    cast: number; eligible: number; ignored: number; threshold: number;
    counts: Record<string, number>; state: string; winner: string | null; accepted: boolean;
  };
  experiment?: string;
  common_goal?: string;
  packout_fit?: PackoutFit;
  prompt_condition?: PromptCondition;
  subgoals: SubgoalEvent[];
  work_split: WorkSplitRow[];
  revisions: RevisionEvent[];
  quality: DeckQuality;
  figured_out: string[];
  unresolved: string[];
  leaders: string[];
  free_riders: string[];
  deck_markdown: string | null;
  deck_html?: string | null;
  deck_produced: boolean;
  deliverable?: {
    state: "missing" | "invalid" | "present";
    path: string | null;
    detail: string | null;
  };
  artifact_structure?: {
    ok: boolean;
    reason: string | null;
    detail: string;
    path: string | null;
    slide_bodies: number;
  };
  artifact_rendered?: boolean;
  artifact_current?: boolean;
  presentation?: {
    title: string;
    style: string;
    csp: string;
    slides: { title: string; html: string }[];
  };
  artifact_authored?: boolean;
  quality_is_structural?: boolean;
  quality_role?: "diagnostic";
  context_documents?: { id: string; title: string; sha256: string; agents: string[] | null }[];
  evidence_view?: "finalized" | "current";
  identity_changed?: boolean;
  artifact_identity?: {
    path: string | null;
    version: number;
    sha256: string | null;
    write_id: string | null;
    bytes_match_ledger: boolean;
  };
  artifact_revision?: boolean;
  finalized?: TeamworkObservation | null;
  current?: TeamworkObservation | null;
  view_html?: string | null;
  design_note?: string | null;
  artifact_kind?: string;
  artifact_validation?: { ok: boolean; detail?: string | null };
  artifact_checks?: { label: string; met: boolean; detail: string }[];
  files: string[];
  writers: { path: string; last_writer: string; writes: Record<string, number>; revisions: number }[];
  slide_count: number;
  dispositions?: DispositionObservation;
  system_prompts?: Record<string, string>;
  coordination?: {
    shared_reads?: number;
    skipped_duplicate_writes?: number;
    duplicate_writes?: number;
    handoffs?: number;
    drafts?: number;
    self_reviews?: number;
    revisions?: number;
    score?: number;
  };
  meetings?: { caller?: string; attendees?: string[]; text?: string; round?: number }[];
  private_work?: { agent_id?: string; path?: string; round?: number }[];
  shared_context?: { agent_id?: string; path?: string; round?: number }[];
  blog_markdown?: string | null;
  blog_produced?: boolean;
  blog_status?: BlogStatus;
  blog_provenance?: BlogProvenance | null;
  trace_recap_markdown?: string | null;
  trace_recap_path?: string | null;
  follow_up?: { id: string; goal: string; rounds: number };
  purpose?: LabPurpose;
  agent_models?: Record<string, string>;
  model_note?: string;
  model_follow?: {
    sol_agents?: string[];
    followed?: boolean;
    sol_follow_rate?: number;
    other_follow_rate?: number;
    notes?: string;
  };
  memory?: {
    current?: Record<string, string[]>;
    summaries?: { agent_id?: string; round?: number; summary?: string }[];
  };
  memory_files?: { agent_id: string; path: string; content: string }[];
  runtime?: {
    recorded: boolean;
    stages?: Record<string, number>;
    outcomes?: Record<string, number>;
    agents_started?: number;
    peak_active_turns?: number;
    active_turns?: number;
    median_queue_ms?: number | null;
    median_turn_ms?: number | null;
    note?: string;
  };
  tool_kit?: string[];
  execution?: {
    mode?: string;
    scheduling?: SchedulingMode;
    agents_run?: string;
    main_turns_planned?: number;
    main_slots_omitted?: number;
    environment?: string[];
    interaction?: string[];
  };
  environments?: Record<
    string,
    {
      agent_id?: string;
      parts?: string[];
      workspace?: string;
      database?: string;
      memory?: string;
      permissions?: string[];
      skills?: { name: string; version: string }[];
      database_initialized?: boolean;
    }
  >;
  storage?: {
    shared_artifacts?: string[];
    references?: string[];
    agents?: { agent_id: string; database: string | null; memory: string | null; notes: string[] }[];
  };
  mentor_rounds?: MentorRound[];
  mentor_enabled?: boolean;
  lead_id?: string | null;
  secondary_incentives?: Record<string, string>;
  comparison?: {
    quality?: number;
    design?: number;
    substance?: number;
    messages?: number;
    meetings?: number;
    mentor_enabled?: boolean;
    model_mix?: string | null;
    lead_id?: string | null;
    purpose?: LabPurpose;
  };
  analysis_levels?: {
    agent?: unknown;
    interaction?: unknown;
    team?: unknown;
    critique?: MentorRound[];
  };
  work_board?: {
    peer_completions?: number;
    counts: Partial<Record<"open" | "claimed" | "done", number>>;
    total: number;
    items: {
      id: number;
      title: string;
      creator: string;
      suggested_peer: string | null;
      state: "open" | "claimed" | "done";
      owner: string | null;
      artifact: { path: string; version: number; write_id: string } | null;
    }[];
  };
  work_graph?: {
    nodes: { id: string; kind: string; label: string }[];
    edges: { from: string; to: string; kind: string; count: number }[];
  };
  communication_over_time?: {
    agents?: string[];
    rounds: {
      round: number;
      messages: number;
      meetings: number;
      handoffs: number;
      speakers?: string[];
      edges?: { from: string; to: string; count: number }[];
    }[];
  };
  agent_work_time?: {
    source: string;
    agents: {
      agent_id: string;
      duration_ms: number;
      rounds: { round: number; duration_ms: number }[];
    }[];
  };
  tool_use?: {
    primitives: string[];
    used: string[];
    unused: string[];
    agents: {
      agent_id: string;
      used: string[];
      unused: string[];
      calls: { round: number; tool: string; ok: boolean; did: string }[];
    }[];
  };
};

export function getArtifactChecks(observation: TeamworkObservation | null) {
  return observation?.artifact_checks ?? (observation?.identity_changed ? undefined : observation?.current?.artifact_checks);
}

export function getTeamBlog(observation: TeamworkObservation):
  | { status: "agent_authored"; markdown: string; provenance: BlogProvenance }
  | { status: "missing" | "unverified" } {
  const { blog_status, blog_produced, blog_markdown, blog_provenance } = observation;
  if (
    blog_status === "agent_authored" &&
    blog_produced &&
    blog_markdown?.trim() &&
    blog_provenance?.agent_id &&
    blog_provenance.path
  ) {
    return { status: "agent_authored", markdown: blog_markdown, provenance: blog_provenance };
  }
  // Legacy replay payloads can contain a recap under the old blog fields.
  return {
    status: blog_status === "agent_authored" ||
      blog_status === "unverified" ||
      blog_produced ||
      blog_markdown?.trim()
      ? "unverified"
      : "missing",
  };
}

export type MentorRound = {
  critique_round: number;
  critique: string;
  mentor_provider?: string;
  mentor_model?: string | null;
  mentor_source?: string;
  before?: { quality_score?: number };
  after?: { quality_score?: number };
  changes?: {
    ideas?: string[];
    design?: string[];
    quality?: { before?: number; after?: number; delta?: number };
    deck_changed?: boolean;
    blog_changed?: boolean;
  };
  responders?: string[];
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
  model?: string | null;
  provider?: string | null;
  secondary_incentive?: string | null;
};

export type MessageExposure = {
  change?: { path:string; version:number; owner:string; decision:string|null; state:string;
    reminder_prompts?: number; deferred_prompts?: number;
    exposure?: "no_later_prompt" | "not_shown" | "no_reply" | "excerpt_only" | "shown_with_reply" };
  write_count?: number;
  writes?: { path:string; version:number; author:string; trace:number; turn:string;
    write_id:string; latest:boolean; changed:boolean|null; approvals:number; objections:number }[];
  addressed: number;
  prompt_matches: number;
  no_later_prompt: number;
  tagged_deliveries: number;
  single_tagged?: number;
  single_full?: number;
  single_no_later_prompt?: number;
  repeat_board_inputs?: number;
  prompt_ids: number;
  excerpt_only: number;
  inbox_shown: number;
  replied: number;
  cited_deliveries: number;
};

export type SwarmMessage = {
  exposure?: MessageExposure;
  flags?: string[];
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

export type SnapshotSummary = {
  round: number;
  unique_stances: number;
};

export type MessageSummary = { round: number; messages: number; deliveries: number };

export type MessageRoute = { from: string; to: string; count: number };

export type StudyPhase = {
  id: string;
  kind: "main" | "follow_up" | "mentor_revision";
  label: string;
  first_round: number;
  planned: number;
  completed: number;
  last_round: number | null;
  state: "complete" | "active" | "pending" | "skipped" | "interrupted" | "ended_early";
  critique_received: boolean;
  skip_reason: string | null;
};

export type ReplayPayload = {
  run: RunRecord;
  recovery?: { available: boolean; detail: string } | null;
  agents: AgentState[];
  snapshots: AgentSnapshot[];
  snapshot_summaries?: SnapshotSummary[];
  events: unknown[];
  phases?: StudyPhase[];
  messages: SwarmMessage[];
  message_summaries?: MessageSummary[];
  metrics: RunMetrics | null;
  trace: TraceEntry[];
  trace_counts?: Record<string, number>;
  view?: "full" | "summary" | "dashboard";
  analysis: RunAnalysis | null;
  teamwork?: TeamworkObservation | null;
  capstone?: TeamworkObservation | null;
};

export type EstimateResponse = {
  model_counts?: Record<string,number>;
  recent_usage?: {count:number; min:number; max:number; exhausted:number} | null;
  config: RunConfig;
  estimate: CostEstimate;
  live: boolean;
  provider_ready: boolean;
  reason: string | null;
};

export type RunContextDocument = {
  id: string;
  title: string;
  content: string;
  agents?: string[];
};

export type StartRunPayload = {
  staged_review?: boolean;
  min_contributors?: number;
  repair_rounds?: number;
  dispute_panel_size?: number;
  panel_source?: string | null;
  context_policy?: ContextPolicy;
  output_constraints?: OutputConstraint[];
  file_leads?: Record<string,string>;
  final_writer?: string | null;
  require_roundup_evidence?: boolean;
  budget_usd?: number;
  starting_weights?: [number, number];
  budget_tokens?: number;
  max_tokens?: number;
  agent_max_tokens?: Record<string,number>;
  shared_brief?: string;
  trial_skills?: Record<string, string>;
  luna_responses?: boolean;
  experiment: ExperimentId;
  preset?: number;
  n_agents: number;
  topology: TopologyName;
  incentive: IncentiveKind;
  provider: ProviderName;
  model?: string | null;
  seed: number;
  rounds: number;
  scheduling?: SchedulingMode;
  speak_policy?: SpeakPolicy;
  concurrency?: number;
  committed_fraction?: number;
  prompt_condition?: PromptCondition;
  purpose?: LabPurpose;
  model_mix?: string | null;
  mentor_enabled?: boolean;
  lead_id?: string | null;
  secondary_incentives?: Record<string, string>;
  agent_goals?: Record<string, string>;
  agent_behavior?: Record<string, string>;
  agent_models?: Record<string, string>;
  tool_permissions?: Record<string, string[]>;
  agent_skills?: Record<string, string[]>;
  context_documents?: RunContextDocument[];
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
