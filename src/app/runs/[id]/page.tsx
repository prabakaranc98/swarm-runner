import { Suspense } from "react";
import { RunPage } from "@/components/lab/run-page";
import { LabHeader } from "@/components/lab/lab-header";
import { LoadingState } from "@/components/lab/states";
import { fetchLabStatus } from "@/lib/lab-api";
import type { LabStatus } from "@/lib/lab-types";

export default function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 flex-col">
          <LabHeader />
          <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6">
            <LoadingState label="Loading run…" />
          </div>
        </div>
      }
    >
      <RunLoader params={params} />
    </Suspense>
  );
}

async function RunLoader({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let status: LabStatus | null = null;
  try {
    status = await fetchLabStatus();
  } catch {
    status = null;
  }
  return <RunPage runId={id} status={status} />;
}
