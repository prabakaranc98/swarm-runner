import type {
  EstimateResponse,
  ExperimentCatalog,
  LabStatus,
  ReplayPayload,
  RunAnalysis,
  RunRecord,
  StartRunPayload,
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

export function fetchRuns(): Promise<{ runs: RunRecord[] }> {
  return request<{ runs: RunRecord[] }>("/runs?limit=50");
}

export function fetchRun(runId: string): Promise<RunRecord> {
  return request<RunRecord>(`/runs/${runId}`);
}

export function fetchReplay(runId: string, view: "full" | "summary" = "summary"): Promise<ReplayPayload> {
  return request<ReplayPayload>(`/runs/${runId}/replay?view=${view}`);
}

export function fetchTrace(
  runId: string,
  options: { kind?: string; limit?: number; offset?: number } = {},
): Promise<{ run_id: string; counts: Record<string, number>; trace: ReplayPayload["trace"] }> {
  const params = new URLSearchParams();
  if (options.kind) {
    params.set("kind", options.kind);
  }
  if (options.limit) {
    params.set("limit", String(options.limit));
  }
  if (options.offset) {
    params.set("offset", String(options.offset));
  }
  const query = params.toString();
  return request(`/runs/${encodeURIComponent(runId)}/trace${query ? `?${query}` : ""}`);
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
