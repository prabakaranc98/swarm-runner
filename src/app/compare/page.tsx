import { Suspense } from "react";
import { CompareLab } from "@/components/lab/compare-lab";
import { LabHeader } from "@/components/lab/lab-header";
import { LoadingState } from "@/components/lab/states";
import { fetchLabStatus, fetchRuns } from "@/lib/lab-api";
import type { LabStatus, RunRecord } from "@/lib/lab-types";

export default function ComparePage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 flex-col">
          <LabHeader />
          <div className="mx-auto w-full max-w-7xl px-4 py-6">
            <LoadingState label="Loading compare…" />
          </div>
        </div>
      }
    >
      <CompareLoader />
    </Suspense>
  );
}

async function CompareLoader() {
  let status: LabStatus | null = null;
  let runs: RunRecord[] = [];
  let error: string | null = null;

  try {
    const [nextStatus, nextRuns] = await Promise.all([
      fetchLabStatus(),
      fetchRuns(),
    ]);
    status = nextStatus;
    runs = nextRuns.runs;
  } catch (err) {
    error = err instanceof Error ? err.message : "Could not load runs.";
  }

  return <CompareLab status={status} runs={runs} error={error} />;
}
