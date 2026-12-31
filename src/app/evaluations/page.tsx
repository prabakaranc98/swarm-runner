import Link from "next/link";
import { ForecastResults } from "@/components/lab/forecast-results";
import { ExperimentResults } from "@/components/lab/experiment-results";
import { Suspense } from "react";
import { LabHeader } from "@/components/lab/lab-header";
import { fetchRuns } from "@/lib/lab-api";
import { experimentLabel } from "@/lib/lab-format";

async function LiveResults() {
  const response = await fetchRuns().catch(()=>null);
  if (!response) return <p role="alert">The engine is unavailable. Reconnect to load live results.</p>;
  const rows = response.runs.filter(r=>r.config.provider!=="mock");
  const completed = rows.filter(r=>!!r.finished_at);
  const groups = Array.from(new Set(rows.map(r=>r.config.experiment)));
  const scored = completed.filter(r=>typeof r.metrics?.task_success === "boolean");
  return <>
    <div className="grid gap-4 rounded-xl bg-slate-900 p-5 text-white sm:grid-cols-4">
      {[["Real model runs",rows.length],["Finished",completed.length],
        ["Goal met / scored",scored.filter(r=>r.metrics?.task_success).length+" / "+scored.length],
        ["Settled model cost", "$"+completed.reduce((sum,r)=>sum+(r.budget?.cost_usd??0),0).toFixed(3)]].map(([label,n])=>
          <div key={label}><div className="text-sm text-slate-300">{label}</div><span className="text-2xl font-medium tabular-nums">{n}</span></div>)}
    </div>
    <p className="text-sm text-muted-foreground">Live providers in the latest 200 local runs. Costs use local rates and exclude external tool credits. Older runs checked structure alone. A completed run can still miss the goal. Open a run to inspect messages, checks and actual tool results.</p>
    {groups.length > 0 && <section aria-label="Outcomes by study" className="rounded-xl border p-4">
      <h2 className="font-semibold">Outcomes by study</h2>
      <p className="mt-1 text-sm text-muted-foreground">Select a study to inspect its runs. Counts cover finished runs across different settings and versions.</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {groups.map(group=>{
          const finished = completed.filter(r=>r.config.experiment===group);
          const graded = finished.filter(r=>typeof r.metrics?.task_success==="boolean");
          const passed = graded.filter(r=>r.metrics?.task_success).length;
          const misses = finished.filter(r=>r.metrics?.task_success===false);
          const reasons = new Map<string, number>();
          for (const row of misses) {
            const reason = row.stop_reason?.replaceAll("_", " ") || "unknown";
            reasons.set(reason, (reasons.get(reason) ?? 0) + 1);
          }
          const top = [...reasons].sort((a,b)=>b[1]-a[1])[0];
          return <a key={group} href={"#study-"+group} className="min-w-0 rounded-lg border p-3 text-sm hover:bg-muted focus-visible:outline-2">
            <strong className="block break-words">{experimentLabel(group)}</strong>
            <span className="block tabular-nums">{passed} met · {misses.length} unmet · {finished.length-graded.length} unscored</span>
            {top && <span className="block break-words text-xs text-muted-foreground">Most common stop on misses · {top[0]} ({top[1]})</span>}
          </a>;
        })}
      </div>
    </section>}
    <ForecastResults ids={new Set(rows.map(row=>row.id))}/>
    <ExperimentResults ids={new Set(rows.map(row=>row.id))}/>
    {groups.map(group=>{
      const runs=rows.filter(r=>r.config.experiment===group);
      return <section key={group} id={"study-"+group} className="min-w-0 scroll-mt-24 rounded-xl border p-4">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="font-semibold">{experimentLabel(group)}</h2>
          <Link className="text-sm underline" href={"/configure?study="+group}>New trial</Link></div>
        <ul className="mt-2 divide-y">{runs.map((r,i)=>{
          const cfg=r.config;
          const prior=cfg.panel_source ? rows.find(row => row.id === cfg.panel_source)
            : runs.slice(i+1).find(row=>!row.config.panel_source);
          const tools=Object.values(cfg.tool_permissions??{}).flat();
          const models=Object.keys(r.budget?.cost_by_model??{});
          const result = !r.finished_at ? r.status.replaceAll("_"," ") : r.stop_reason==="panel_resolved" ? "Panel resolved" : r.stop_reason==="panel_unresolved"
            ? "Panel unresolved" : r.stop_reason==="peer_accepted" ? "Peer accepted" : r.status==="completed"
            ? (r.metrics?.task_success == null ? "Unscored" : r.metrics.task_success ? (group==="dispatch_search" ? "Policy submitted" : "Study check passed") : "Goal unmet") : r.status.replaceAll("_"," ");
          return <li key={r.id} className="grid gap-3 py-4 text-sm lg:grid-cols-[1.3fr_1fr_1fr_auto]">
            <div className="min-w-0"><Link className="font-medium text-teal-800 underline" href={"/runs/"+r.id+"#work"}>{r.id.slice(0,8)} · {cfg.panel_source ? "Panel replay of " + cfg.panel_source.slice(0,8) : cfg.n_agents + " agents"}</Link>
              <div className="mt-1 break-words text-xs">{models.length ? models.join(" · ") : cfg.model}</div>
              <p className="mt-1 text-xs text-muted-foreground">{cfg.topology.replaceAll("_"," ")} · {cfg.scheduling} · {cfg.agent_goals?"assigned goals":"shared goal"}{cfg.dispute_panel_size ? " · panel of " + cfg.dispute_panel_size : ""}{cfg.staged_review?" · staged review":""}{cfg.repair_rounds ? " · correction rounds × " + cfg.repair_rounds : ""}{cfg.context_policy?.pace_tokens?" · paced turns":""}{tools.includes("firecrawl_search")?" · Firecrawl granted":""}</p></div>
            <div><strong className="capitalize">{result}</strong><p className="text-xs text-muted-foreground">{r.stop_reason?.replaceAll("_"," ")}</p></div>
            <div>{r.metrics?.message_volume??"—"} messages · {r.budget?.tokens_used.toLocaleString()??"—"} tokens
              <p className="text-xs text-muted-foreground">{r.budget ? "$"+r.budget.cost_usd.toFixed(4)+" estimated" : "Awaiting settlement"}</p></div>
            <div className="flex flex-wrap gap-3 text-xs lg:flex-col">
              <Link className="underline" href={"/runs/"+r.id}>Inspect run</Link>
              <Link className="underline" href={"/runs/"+r.id+"#messages"}>Messages</Link>
              {prior && <Link className="underline" href={"/compare?left="+prior.id+"&right="+r.id}>{cfg.panel_source ? "Compare with source" : "Compare with previous"}</Link>}
            </div>
          </li>;
        })}</ul>
      </section>;
    })}
  </>;
}

export default function Evaluations() {
  return <><LabHeader/><main className="mx-auto flex w-full max-w-7xl flex-col gap-5 px-4 py-8 sm:px-6">
    <h1 className="text-3xl font-semibold tracking-tight">Live evaluations</h1>
    <Suspense fallback={<p>Loading the run ledger…</p>}><LiveResults/></Suspense>
  </main></>;
}
