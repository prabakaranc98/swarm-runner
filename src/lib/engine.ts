export type ProviderName = "mock" | "openai" | "mistral";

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

export type EngineStatusResult =
  | { ok: true; data: LabStatus }
  | { ok: false; error: string };

function engineBaseUrl(): string {
  return process.env.ENGINE_URL ?? "http://127.0.0.1:8765";
}

export async function fetchLabStatus(): Promise<EngineStatusResult> {
  try {
    const response = await fetch(`${engineBaseUrl()}/status`, {
      cache: "no-store",
    });
    if (!response.ok) {
      return {
        ok: false,
        error: `Engine returned ${response.status} ${response.statusText}`.trim(),
      };
    }
    const data = (await response.json()) as LabStatus;
    return { ok: true, data };
  } catch {
    return {
      ok: false,
      error:
        "The FastAPI engine is not reachable. Start it on port 8765, then refresh.",
    };
  }
}
