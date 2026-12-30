import type {
  AgentSnapshot,
  ProgressRow,
  EstimateResponse,
  ExperimentCatalog,
  LabStatus,
  MessageRoute,
  ReplayPayload,
  RunAnalysis,
  RunRecord,
  StartRunPayload,
  SwarmMessage,
} from "@/lib/lab-types";

export class LabApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "LabApiError";
    this.status = status;
  }
}

function engineBaseUrl(): string {
  if (typeof window === "undefined") {
    return process.env.ENGINE_URL ?? "http://127.0.0.1:8765";
  }
  return "/engine";
}

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      return body.detail;
    }
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: string }).msg)
            : String(item),
        )
        .join("; ");
    }
  } catch {
    // Fall through to status text.
  }
  return `Engine returned ${response.status} ${response.statusText}`.trim();
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${engineBaseUrl()}${path}`, {
      ...init,
      cache: "no-store",
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new LabApiError(
      "The FastAPI engine is not reachable. Start it on port 8765, then retry.",
      0,
    );
  }
  if (!response.ok) {
    throw new LabApiError(await parseError(response), response.status);
  }
  return (await response.json()) as T;
}

export function fetchLabStatus(): Promise<LabStatus> {
  return request<LabStatus>("/status");
}

export function fetchExperiments(): Promise<ExperimentCatalog> {
  return request<ExperimentCatalog>("/experiments");
}

export function fetchActivity(): Promise<{ active: ProgressRow[] }> {
  return request("/activity");
}

export function fetchRuns(): Promise<{ runs: RunRecord[] }> {
  return request<{ runs: RunRecord[] }>("/runs?limit=200&compact=true");
}

export function fetchRun(runId: string): Promise<RunRecord> {
  return request<RunRecord>(`/runs/${runId}`);
}

export function fetchReplay(runId: string, view: "full" | "summary" | "dashboard" = "dashboard"): Promise<ReplayPayload> {
  return request<ReplayPayload>(`/runs/${runId}/replay?view=${view}`);
}

export function fetchSnapshot(runId: string, round: number, signal?: AbortSignal): Promise<{ run_id: string; snapshot: AgentSnapshot | null }> {
  return request(`/runs/${encodeURIComponent(runId)}/snapshot?round=${round}`, { signal });
}

export function fetchMessages(
  runId: string,
  filters: { round?: number; sender?: string; recipient?: string; limit: number; offset?: number; newest_first?: boolean },
  signal?: AbortSignal,
): Promise<{ messages: SwarmMessage[] }> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value !== undefined) params.set(key, String(value));
  return request(`/runs/${encodeURIComponent(runId)}/messages?${params}`, { signal });
}

export function fetchMessageRoutes(
  runId: string,
  filters: { round?: number; sender?: string; limit: number },
  signal?: AbortSignal,
): Promise<{ route_count: number; routes: MessageRoute[] }> {
  const params = new URLSearchParams({ limit: String(filters.limit) });
  if (filters.round !== undefined) params.set("round", String(filters.round));
  if (filters.sender) params.set("sender", filters.sender);
  return request(`/runs/${encodeURIComponent(runId)}/message-routes?${params}`, { signal });
}

export function fetchTrace(
  runId: string,
  options: {
    kind?: string; limit?: number; offset?: number; round?: number; through_round?: number;
    actor?: string; include_reasoning?: boolean;
  } = {},
  signal?: AbortSignal,
): Promise<{ run_id: string; counts: Record<string, number>; trace: ReplayPayload["trace"] }> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) if (value !== undefined) params.set(key, String(value));
  const query = params.toString();
  return request(`/runs/${encodeURIComponent(runId)}/trace${query ? `?${query}` : ""}`, { signal });
}

export function estimateRun(payload: StartRunPayload): Promise<EstimateResponse> {
  return request<EstimateResponse>("/runs/estimate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function startRun(payload: StartRunPayload): Promise<RunRecord> {
  return request<RunRecord>("/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function stopRun(runId: string): Promise<RunRecord> {
  return request<RunRecord>(`/runs/${encodeURIComponent(runId)}/stop`, {
    method: "POST",
  });
}

export function resumeRun(runId: string): Promise<RunRecord> {
  return request<RunRecord>(`/runs/${encodeURIComponent(runId)}/resume`, { method: "POST" });
}

export function saveRunNotes(runId: string, notes: string): Promise<RunRecord> {
  return request<RunRecord>(`/runs/${encodeURIComponent(runId)}/notes`, {
    method: "POST",
    body: JSON.stringify({ notes }),
  });
}

export function fetchRunAnalysis(
  runId: string,
): Promise<{ run_id: string; status: string; analysis: RunAnalysis | null }> {
  return request(`/runs/${encodeURIComponent(runId)}/analysis`);
}

export function analyzeRun(
  runId: string,
): Promise<{ run_id: string; analysis: RunAnalysis }> {
  return request(`/runs/${encodeURIComponent(runId)}/analyze`, {
    method: "POST",
  });
}

export type OutputFile = {
  path: string;
  state: string;
  criterion?: string | null;
  text?: string;
  author?: string;
  size?: number;
  version?: number;
  reviews?: { reviewer: string; verdict: string; evidence: string }[];
};

type GoalExposure = { expected:number; exact:number };
export type OutputSet = {
  files: OutputFile[]; accepted: boolean; snapshot: string; omitted: number;
  contributions?: {
    eligible:number; submitted:number; minimum:number; met:boolean;
    items:{actor:string; path:string; state:string; write_id?:string}[];
  } | null;
  coordination?: {
    team_size:number; agents_with_answered_prompt:number | null; agents_with_plan_saved:number;
    first_answered_system_prompt: Record<string,GoalExposure> | null; speakers:number; shared_writers:number;
    before_first_shared_write: {messages:number; plan_updates:number} | null;
    turn_outcomes: Record<string,number>;
  };
  evaluation?: {
    model:string; version:string; verdict:string; summary:string; next_test:string;
    files:number; omitted:number; excerpts:string[]; cost_usd:number;
    findings: { dimension:string; rating:string; assessment:string; source:string; quote:string }[];
  } | null;
};

export function fetchOutputs(id: string, signal: AbortSignal) {
  return request<OutputSet>("/runs/" + encodeURIComponent(id) + "/outputs", {signal});
}
