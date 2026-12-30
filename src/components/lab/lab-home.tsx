"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Plus } from "lucide-react";
import { LabHeader } from "@/components/lab/lab-header";
import { RunList } from "@/components/lab/run-list";
import { ErrorState } from "@/components/lab/states";
import { fetchActivity, fetchRuns } from "@/lib/lab-api";
import type { ExperimentCatalog, LabStatus, ProgressRow, RunRecord } from "@/lib/lab-types";
import { experimentLabel, formatWhen, statusLabel } from "@/lib/lab-format";

const active = (run: RunRecord) => ["queued", "running", "stopping"].includes(run.status);

export function LabHome({ status, catalog, runs, error }: {
  status: LabStatus | null;
  catalog: ExperimentCatalog | null;
  runs: RunRecord[];
  error: string | null;
}) {
  const router = useRouter();
  const [updated, setUpdated] = useState<RunRecord[]>();
  const [stale, setStale] = useState(false);
  const [scope, setScope] = useState(status?.mock_mode ? "all" : "model");
  const [study, setStudy] = useState("");
  const [view, setView] = useState("Runs");
  const all = updated ?? runs;
  const [progress, setProgress] = useState<ProgressRow[]>();
  const live = all.filter(active);
  const filtered = all.filter(run => (scope === "all" || (run.config.provider === "mock") === (scope === "mock"))
    && (!study || run.config.experiment === study));

  useEffect(() => {
    if (error) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let previous = "";
    let ticks = 0;
    async function poll() {
      try {
        const { active } = await fetchActivity();
        if (cancelled) return;
        setProgress(active);
        const ids = active.map(row => row.id).join(",");
        if (previous !== ids || ++ticks % 6 === 0) {
          const response = await fetchRuns();
          if (cancelled) return;
          setUpdated(response.runs);
          previous = ids;
        }
        setStale(false);
      } catch {
        if (!cancelled) setStale(true);
      } finally {
        if (!cancelled) timer = setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [error]);

  return (
    <div className="flex flex-1 flex-col">
      <LabHeader mockMode={status?.mock_mode} engineOk={error ? false : Boolean(status)} />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-heading text-3xl font-semibold tracking-tight">Swarm experiments</h1>
            <p className="mt-2 text-sm text-muted-foreground">
              {filtered.length} matching runs · {progress?.length ?? live.length} active
              {all.length >= 200 && " · Showing the latest 200"}
            </p>
          </div>
          <Link className="flex items-center gap-2 rounded-lg bg-teal-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-teal-900" href="/configure"><Plus size={16}/>New run</Link>
        </div>
        {!error && <section className="rounded-xl border border-teal-800/20 bg-teal-50/50 p-4" aria-label="Run monitor">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-teal-950">Run monitor</h2>
            <span className="text-xs text-slate-600">{stale ? "Reconnecting…" : "Local engine · refreshes every 2 seconds"}</span>
          </div>
          {!progress && live.length > 0 && <RunList runs={live} />}
          {(progress?.length ?? live.length) === 0 && <p className="mt-2 text-sm">No active swarms. {all[0] && <Link href={`/runs/${all[0].id}`} className="underline underline-offset-2">Replay the latest run · {experimentLabel(all[0].config.experiment)}</Link>}</p>}
          {progress?.map(row => <Link key={row.id} href={`/runs/${row.id}`} className="mt-3 block rounded-lg bg-white p-3 text-sm hover:shadow-sm">
            <div className="flex flex-wrap justify-between gap-2"><b>{experimentLabel(row.study)} · {row.provider} · {row.status}</b>
              <span>Last event · {row.event?.replaceAll("_"," ") ?? "waiting"} · {formatWhen(row.updated)}</span></div>
            <progress className="my-2 block h-2 w-full accent-teal-700" max={row.planned} value={Math.min(row.step ?? 0, row.planned)} />
            Step {row.step ?? 0} of {row.planned} planned · {row.messages} messages · {row.tools} tool calls · {row.writes} shared writes · Open live view ↗
          </Link>)}
        </section>}
        <Link href="/evaluations" className="flex items-center justify-between gap-4 rounded-xl bg-slate-900 px-5 py-4 text-white">
          <div><p className="mb-1 text-xs font-semibold uppercase tracking-widest text-teal-300">Evaluation lab</p>
            <p className="font-medium">What did the agents deliver, and who contributed?</p>
            <p className="mt-1 text-sm text-slate-300">Inspect model runs, delivery checks and interaction patterns.</p></div>
          <ArrowUpRight className="shrink-0" aria-hidden />
        </Link>
        {error && <ErrorState title="Engine offline" detail={error} onRetry={() => router.refresh()} />}
        {stale && <p role="status">The run list is out of date. Retrying the engine connection…</p>}
        {!error && catalog && <>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-3 text-sm">
            <div className="flex gap-1 rounded-lg bg-muted p-1">{["Studies", "Runs"].map(name =>
              <button key={name} aria-pressed={view === name} onClick={() => setView(name)}
                className="rounded-md px-4 py-1.5 font-medium aria-pressed:bg-background aria-pressed:shadow-sm">{name}</button>)}</div>
            <div className="flex flex-wrap gap-2">
              <select className="max-w-full rounded-lg border p-2" aria-label="Study" value={study} onChange={e => setStudy(e.target.value)}>
                <option value="">All studies</option>
                {catalog.experiments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
              <select className="rounded-lg border p-2" aria-label="Provider" value={scope} onChange={e => setScope(e.target.value)}>
                <option value="all">All providers</option><option value="mock">Scripted</option><option value="model">Model runs</option>
              </select>
            </div>
          </div>
          {view === "Runs" ? <RunList runs={filtered} /> :
            <div className="divide-y">{catalog.experiments.filter(item => !study || item.id === study).map(item => {
              const history = filtered.filter(r => r.config.experiment === item.id);
              const latest = history[0];
              const pair = history.filter(r => !active(r) && r.metrics).slice(0, 2);
              return <article key={item.id} className="grid items-center gap-3 py-4 first:pt-0 md:grid-cols-[1fr_11rem_10rem]">
                <div><h2 className="font-semibold">{item.name} <span className="ml-2 text-xs font-normal text-muted-foreground">{history.length} runs</span></h2>
                  <p className="mt-1 max-w-2xl text-sm leading-5 text-muted-foreground">{item.summary}</p></div>
                {latest ? <Link href={`/runs/${latest.id}`} className="text-sm hover:underline">
                  <span className="block text-xs text-muted-foreground">Latest · {latest.config.provider === "mock" ? "scripted" : latest.config.provider} · {statusLabel(latest.status)}</span>
                  {active(latest) ? "Watch progress" : latest.metrics ? <span className={latest.metrics.task_success ? "text-teal-800" : "text-amber-800"}>{latest.metrics.task_success ? "Goal met" : "Goal unmet"}</span> : "Inspect run"} ↗
                </Link> : <span className="text-sm text-muted-foreground">No matching runs</span>}
                <div className="flex items-center gap-4 text-sm font-medium md:justify-end">
                  {pair.length === 2 && <Link className="hover:underline" href={`/compare?left=${pair[1].id}&right=${pair[0].id}`}>Compare</Link>}
                  <Link href={`/configure?study=${item.id}`} className="rounded-lg border px-3 py-1.5 hover:bg-muted">Set up</Link>
                </div>
              </article>;
            })}</div>}
        </>}
      </main>
    </div>
  );
}
