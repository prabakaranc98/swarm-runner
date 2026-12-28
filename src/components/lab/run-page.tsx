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
    <div className="flex flex-1 flex-col">
      <LabHeader
        mockMode={status?.mock_mode}
        engineOk={status ? true : false}
      />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col px-4 py-6 sm:px-6">
        <RunBoard runId={runId} />
      </main>
    </div>
  );
}
