import { Suspense } from "react";
import { LabHeader } from "@/components/lab/lab-header";
import { ConfigForm } from "@/components/lab/config-form";
import { fetchExperiments, fetchLabStatus } from "@/lib/lab-api";
import { LoadingState } from "@/components/lab/states";

type Query = Promise<{ study?: string; a?: string; b?: string; seed?: string }>;
export default function Configure({ searchParams }: { searchParams: Query }) {
  return <Suspense fallback={<LoadingState label="Loading studies…" />}><Form query={searchParams} /></Suspense>;
}

async function Form({ query }: { query: Query }) {
  const [catalog, status, {study,a,b,seed}] = await Promise.all([fetchExperiments(), fetchLabStatus(), query]);
  const selected = catalog.experiments.find(x => x.id === study)?.id ?? "naming_game";
  const weights: [number,number] | undefined = selected === "dispatch_search" && a && b &&
    [a,b].every(v => /^-?[0-8]$/.test(v)) ? [Number(a),Number(b)] : undefined;
  const trialSeed = weights && seed && /^\d{1,9}$/.test(seed) ? Number(seed) : 7;
  return <>
    <LabHeader engineOk mockMode={status.mock_mode} />
    <main className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6">
      <ConfigForm key={[selected, a, b, seed].join(":")} startingWeights={weights} initialSeed={trialSeed} catalog={catalog} status={status} initialStudy={selected} />
    </main>
  </>;
}
