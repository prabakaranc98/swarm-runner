"use client";

import { useRouter } from "next/navigation";
import { ConfigForm } from "@/components/lab/config-form";
import { LabHeader } from "@/components/lab/lab-header";
import { RunList } from "@/components/lab/run-list";
import { ErrorState } from "@/components/lab/states";
import type { ExperimentCatalog, LabStatus, RunRecord } from "@/lib/lab-types";

export function LabHome({
  status,
  catalog,
  runs,
  error,
}: {
  status: LabStatus | null;
  catalog: ExperimentCatalog | null;
  runs: RunRecord[];
  error: string | null;
}) {
  const router = useRouter();

  return (
    <div className="flex flex-1 flex-col">
      <LabHeader
        mockMode={status?.mock_mode}
        engineOk={error ? false : status ? true : undefined}
      />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-8 px-4 py-6 sm:px-6">
        <section className="max-w-3xl">
          <h1 className="font-heading text-2xl font-medium tracking-tight sm:text-3xl">
            Configure a swarm, then watch what emerges
          </h1>
          <p className="mt-2 text-sm leading-6 text-muted-foreground sm:text-base">
            Starter social studies, a reusable swarm runner for work, social,
            market, mechanism, and open-ended goals, plus a ten-agent capstone
            that ends in a deck and a team blog. Mock mode works with no API keys.
          </p>
        </section>

        {error ? (
          <ErrorState
            title="Engine offline"
            detail={error}
            onRetry={() => router.refresh()}
          />
        ) : null}
        {!error && catalog && status ? (
          <ConfigForm catalog={catalog} status={status} />
        ) : null}

        <section className="flex flex-col gap-3">
          <div>
            <h2 className="font-heading text-lg font-medium">Recent runs</h2>
            <p className="text-sm text-muted-foreground">
              Open a run to watch it live or replay it. Compare two finished runs
              side by side.
            </p>
          </div>
          {!error ? <RunList runs={runs} /> : null}
        </section>
      </main>
    </div>
  );
}
