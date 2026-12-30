"use client";

import { LabHeader } from "@/components/lab/lab-header";
import { RunBoard } from "@/components/lab/run-board";
import type { LabStatus } from "@/lib/lab-types";

export function RunPage({
  runId,
  status,
}: {
  runId: string;
  status: LabStatus | null;
}) {
  return (
    <div className="flex min-w-0 flex-1 flex-col bg-muted/35">
      <LabHeader
        mockMode={status?.mock_mode}
        engineOk={status ? true : false}
      />
      <main className="mx-auto flex w-full min-w-0 max-w-7xl flex-1 flex-col px-4 py-5 sm:px-6 sm:py-7">
        <RunBoard key={runId} runId={runId} />
      </main>
    </div>
  );
}
