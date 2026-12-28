import { Suspense } from "react";
import { LabHome } from "@/components/lab/lab-home";
import { LabHeader } from "@/components/lab/lab-header";
import { LoadingState } from "@/components/lab/states";
import { fetchExperiments, fetchLabStatus, fetchRuns } from "@/lib/lab-api";
import type { ExperimentCatalog, LabStatus, RunRecord } from "@/lib/lab-types";

export default function LabPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 flex-col">
          <LabHeader />
          <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6">
            <LoadingState label="Loading experiments and engine status…" />
          </div>
        </div>
      }
    >
      <LabHomeLoader />
    </Suspense>
  );
}

async function LabHomeLoader() {
  let status: LabStatus | null = null;
  let catalog: ExperimentCatalog | null = null;
  let runs: RunRecord[] = [];
  let error: string | null = null;

  try {
    const [nextStatus, nextCatalog, nextRuns] = await Promise.all([
      fetchLabStatus(),
      fetchExperiments(),
      fetchRuns(),
    ]);
    status = nextStatus;
    catalog = nextCatalog;
    runs = nextRuns.runs;
  } catch (err) {
    error =
      err instanceof Error
        ? err.message
        : "The lab could not load engine data.";
  }

  return <LabHome status={status} catalog={catalog} runs={runs} error={error} />;
}
