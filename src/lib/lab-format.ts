import type {
  ExperimentId,
  IncentiveKind,
  ProviderName,
  RunRecord,
  RunStatus,
  TopologyName,
} from "@/lib/lab-types";

export const EXPERIMENT_LABELS: Record<ExperimentId | "generic", string> = {
  generic: "Generic coordination",
  naming_game: "Naming game",
  majority: "Majority / consensus",
  public_goods: "Public goods",
  competing_incentives: "Competing incentives",
  capstone_roundup: "AI 2026–2027 capstone",
  lunchbox_design: "School lunchbox design",
  startup_studio: "Build a startup",
  calendar_studio: "Global calendar launch",
  dispatch_search: "Scheduling policy search",
  product_3d: "3D product design",
  fuel_economy: "Forecast fuel economy",
  storyboard: "Pixel storyboard",
  newsletter: "Newsletter studio",
  curriculum_2027: "AI curriculum for 2027",
  mobile_planner: "Mobile planner",
  open_collective: "Open collective goal",
  social_meetup: "Social meetup",
  market_exchange: "Market exchange",
  mechanism_vote: "Mechanism design vote",
};

export const TOPOLOGY_LABELS: Record<TopologyName, string> = {
  random_pairs: "Random pairs",
  ring: "Ring",
  small_world: "Small world",
  fully_connected: "Fully connected",
  broadcast_board: "Broadcast board",
};

export const INCENTIVE_LABELS: Record<IncentiveKind, string> = {
  individual: "Individual",
  shared: "Shared",
  competing: "Competing",
};

export const PROVIDER_LABELS: Record<ProviderName, string> = {
  mock: "Scripted, no model",
  openai: "OpenAI",
  mistral: "Mistral",
  anthropic: "Anthropic",
};

export function experimentLabel(id: string): string {
  return EXPERIMENT_LABELS[id as ExperimentId | "generic"] ?? id;
}

export function statusLabel(status: RunStatus): string {
  return status.replaceAll("_", " ");
}

export function formatUsd(value: number): string {
  if (value === 0) {
    return "$0.00";
  }
  if (value < 0.01) {
    return `$${value.toFixed(4)}`;
  }
  return `$${value.toFixed(2)}`;
}

export function formatWhen(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

export function shortRunId(id: string): string {
  return id.slice(0, 8);
}

export function runProviderLabel(run: RunRecord): string {
  const { config, budget } = run;
  if (config.provider === "mock") return PROVIDER_LABELS.mock;
  const reported = Object.keys(budget?.cost_by_model ?? {});
  const assigned = Object.values(config.agent_models ?? {});
  if (assigned.length < config.n_agents && config.model) assigned.push(config.model);
  const models = reported.length ? reported : assigned;
  const providers = new Set(models.map(model => model.startsWith("claude-") ? "anthropic" : model.startsWith("mistral") ? "mistral" : "openai"));
  if (!reported.length && assigned.length < config.n_agents) providers.add(config.provider);
  return (["openai", "mistral", "anthropic"] as const).filter(key => providers.has(key))
    .map(key => PROVIDER_LABELS[key]).join(" + ") || PROVIDER_LABELS[config.provider];
}

export function runSummary(run: RunRecord): string {
  const experiment = experimentLabel(run.config.experiment);
  return `${experiment} · N=${run.config.n_agents} · ${runProviderLabel(run)}`;
}

const STANCE_COLORS = [
  "#0f6e6b",
  "#c2410c",
  "#1d4ed8",
  "#a21caf",
  "#3f6212",
  "#b45309",
  "#0e7490",
  "#be123c",
  "#4338ca",
  "#4d7c0f",
  "#9a3412",
  "#155e75",
];

export function stanceColor(stance: string): string {
  let hash = 0;
  for (let index = 0; index < stance.length; index += 1) {
    hash = (hash * 31 + stance.charCodeAt(index)) >>> 0;
  }
  return STANCE_COLORS[hash % STANCE_COLORS.length];
}

export function isLiveStatus(status: RunStatus): boolean {
  return status === "queued" || status === "running" || status === "stopping";
}
