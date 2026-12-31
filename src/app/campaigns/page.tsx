"use client";

import { useEffect, useState } from "react";
import { CompareExploration, Collaboration, type Evidence } from "./exploration";
import { LabHeader } from "@/components/lab/lab-header";

type Row = {
  name: string; id?: string; model: string; tick: number; rounds: number; agents: number;
  status: string; stop?: string; goal?: boolean; peak: number; calls: number; messages:number;
  cost: number; pending:number; reserved:number; seconds:number;
  study?:string; share_trials?:boolean; trial_snapshot?:string; exploration?:Evidence;
  timeline:Record<string,{round:number;start:number;end?:number}[]>;
  actions:{seq:number;actor:string;tick:number;label:string}[];
  occupancy?:number; scheduling?:string; final_barrier?:boolean; calls_per_turn?:number;
  settlement?:{attestations:number;reciprocal:number;recorded:number;unverified_entries:number;rejected:number};
  by_agent: Record<string,number>; tools: Record<string,number>; failures: Record<string,number>;
  objective?: {value:number; baseline:number; name:string}; separate_review:boolean;
  review?: {items:{path:string;reviewer?:string;verdict:string;reason?:string}[]};
  coordination:{addressed:number;tagged?:number;shown:number;late:number;cited:number;handoffs:number;
    by_round?:Record<string,{addressed:number;shown:number;late:number}>;
    tasks:{id:number;current?:boolean;state:string;owner?:string;title?:string;revision:number;suggested_peer?:string;path?:string}[];
    broadcasts:{sender:string;text:string;tick:number;full:number;addressed:number;cited:number}[]};
  files:{path:string;author:string;text:string}[];
};
type Group = {name: string; rows: Row[]};
const usd = (n:number) => "$"+n.toFixed(3);
const labels = (counts: Record<string,number>) => Object.entries(counts).map(([k,v])=>k+" × "+v).join(" · ") || "None";

function Replay({row:r}:{row:Row}) {
  const [actor,select] = useState("");
  const [step,round] = useState(0);
  const seconds = Math.max(.001,r.seconds);
  const events = (r.actions ?? []).filter(a=>(!actor || actor===a.actor) && (!step || a.tick===step));
  return <section className="rounded-md border bg-background p-3">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="font-semibold">Parallel turns</h3>
      <span className="text-xs text-muted-foreground">{Math.round((r.occupancy ?? 0)*100)}% turn slot use · {r.seconds.toFixed(1)}s observed</span>
    </div>
    <p className="mb-3 text-xs text-muted-foreground">Bars span scheduled turns, including tool and model time. Select an agent to filter the action log.</p>
    {Object.keys(r.by_agent).map(id=>
      <button key={id} type="button" aria-pressed={actor===id} onClick={()=>select(actor===id?"":id)}
        className="grid min-h-8 w-full cursor-pointer grid-cols-[4rem_1fr] items-center rounded text-left hover:bg-muted aria-pressed:bg-muted aria-pressed:font-bold">
        <span className="font-mono text-xs">{actor===id?"✓ ":""}{id}</span>
        <span className="relative h-5 overflow-hidden rounded-sm bg-muted/50">
          {(r.timeline?.[id] ?? []).map((t,i)=>
            <span key={i} className={"absolute inset-y-0 rounded-sm text-center text-xs text-white "+(t.end==null?"bg-amber-700":t.round%2?"bg-indigo-700":"bg-teal-700")}
              title={"Round "+t.round+" · "+t.start+"s to "+(t.end==null?"last observation":t.end+"s")}
              style={{left:(100*t.start/seconds)+"%",width:(100*((t.end??seconds)-t.start)/seconds)+"%"}}>
              {((t.end??seconds)-t.start)/seconds>.11 ? "R"+t.round : ""}
            </span>)}
        </span>
      </button>)}
    <div className="flex flex-wrap items-center gap-2 py-3">
      <select aria-label="Filter action log by round" className="rounded border bg-background p-1" value={step} onChange={e=>round(+e.target.value)}>
        <option value={0}>All rounds</option>
        {Array.from({length:r.rounds},(_,i)=><option key={i} value={i+1}>Round {i+1}</option>)}
      </select>
      <span className="text-xs text-muted-foreground">{actor || "Whole team"} · {events.length} events · Tools, messages and shared writes</span>
    </div>
    <ol className="max-h-48 overflow-y-auto border-t font-mono text-xs">
      {events.map(a=><li key={a.seq} className="grid grid-cols-[3rem_2rem_3rem_1fr] gap-1 py-1">
        <span className="text-muted-foreground">#{a.seq}</span><span>R{a.tick}</span><b>{a.actor}</b>
        <span className={a.label.endsWith(" failed")?"text-amber-700":a.label.startsWith("Published ")?"font-bold text-teal-700":""}>{a.label}</span>
      </li>)}
    </ol>
    {r.actions?.length===500 && <p>Log limited to the first 500 actions.</p>}
  </section>;
}

function Case({row:r}:{row:Row}) {
  const result = r.status==="completed" && typeof r.goal==="boolean" ? (r.goal?"Checks passed":"Checks unmet") : r.status.replaceAll("_"," ");
  return <details className="min-w-0 border-t text-sm open:bg-muted/30">
    <summary className="grid cursor-pointer gap-1 p-4 hover:bg-muted/60 sm:grid-cols-[1.5fr_1.25fr_1fr_1fr_1fr] sm:items-center">
      <b className="break-all font-medium">+ {r.name}</b>
      <span className={result==="Checks passed"?"text-emerald-700":r.status==="running"?"text-blue-600":"text-amber-700"}>{result}</span>
      {r.id && <><span>Round {r.tick} / {r.rounds}</span><span>{r.calls} calls</span><span>{r.files.length} files · {usd(r.cost)}</span></>}
    </summary>
    {r.id && <div className="space-y-3 px-4 pb-4 [overflow-wrap:anywhere]">
      <p className="font-mono text-xs text-muted-foreground">{r.model} · {r.id}</p>
      <p>{r.stop?.replaceAll("_"," ") || r.status} · {r.agents} agents · {r.peak} simultaneous calls at peak · {r.messages} messages · {r.seconds.toFixed(1)} seconds</p>
      {r.scheduling && <p className="text-xs font-medium">{r.scheduling === "independent" ? "Independent turns" : "Synchronized rounds"}
        {r.final_barrier && " · Wait for peers before the final turn"}
        {r.calls_per_turn && " · Up to "+r.calls_per_turn+" replies per action turn"}</p>}
      {r.pending>0 && <p className="text-amber-700">{r.pending} calls without settled usage · {usd(r.reserved)} reserved</p>}
      {r.trial_snapshot && <p>Prior round · {r.trial_snapshot} · {r.exploration?.prompt_rows??0} measurement rows shown · {r.exploration?.peer_rows??0} from peers</p>}
      <Replay row={r}/>
      {r.exploration && <Collaboration data={r.exploration}/>}
      <p>Calls by agent · {labels(r.by_agent)}</p>
      <p>Tools · {labels(r.tools)}</p>
      <div className="grid gap-3 md:grid-cols-2">
        <section className="min-w-0 rounded-md border bg-background p-3">
          <b>Message board</b>
          <p className="mb-2 text-xs text-muted-foreground">{r.coordination.tagged===0 && r.coordination.addressed>0
            ? r.coordination.addressed+" addressed · Full delivery receipts unavailable"
            : r.coordination.shown+" / "+(r.coordination.tagged??r.coordination.addressed)+" tagged deliveries shown in full · "+r.coordination.cited+" cited in writes"}
            {" · "}{r.coordination.late} without a later prompt</p>
          {r.coordination.by_round && Object.keys(r.coordination.by_round).length>0 && <table className="mb-3 w-full text-right text-xs tabular-nums">
            <caption className="mb-1 text-left">Tagged deliveries by sender’s turn</caption>
            <thead><tr><th className="text-left">Turn</th><th>Sent</th><th>Shown in full</th><th>No later prompt</th></tr></thead>
            <tbody>{Object.entries(r.coordination.by_round).map(([turn,d])=>
              <tr key={turn} className="border-t"><th className="py-1 text-left">{turn}</th><td>{d.addressed}</td><td>{d.shown}</td>
              <td className={d.late?"font-bold text-amber-700":""}>{d.late}</td></tr>)}</tbody>
          </table>}
          <details><summary className="cursor-pointer">Team broadcasts ({r.coordination.broadcasts.length})</summary>
            <ol className="max-h-96 overflow-auto">{r.coordination.broadcasts.map((m,i)=>
              <li className="mt-2 border-t pt-2" key={i}><b>{m.sender} · Round {m.tick}</b> · shown to {m.full}/{m.addressed} · {m.cited} cited<p>{m.text}</p></li>)}</ol>
          </details>
        </section>
        <section className="min-w-0 rounded-md border bg-background p-3">
          <b>Task board</b>
          <p className="text-xs text-muted-foreground">{r.coordination.tasks.length} recorded items · {r.coordination.handoffs} file handoffs</p>
          {r.coordination.tasks.map(t=><p className="mt-2 border-t pt-2" key={t.id}><b>#{t.id} · {t.state} · v{t.revision}</b> {t.owner || (t.suggested_peer && "suggested for "+t.suggested_peer)}<br/>{t.title} {t.path}
            {t.current!=null && <span className={t.current?"text-teal-700":"text-amber-700"}>{t.current?" · Matches current file":" · File changed since completion"}</span>}</p>)}
        </section>
      </div>
      {Object.keys(r.failures).length>0 && <p>Tool failures and reply errors · {labels(r.failures)}</p>}
      {r.settlement && <p>Trade evidence · {r.settlement.attestations} valid attestations · {r.settlement.reciprocal} reciprocal pairs · {r.settlement.recorded} in the ledger · {r.settlement.unverified_entries} unsupported entries · {r.settlement.rejected} rejected attestations</p>}
      {r.objective && <p><b>{r.objective.name}</b> · {r.objective.value} vs baseline {r.objective.baseline}</p>}
      {r.review?.items.map(j=><p key={j.path}><b>{r.separate_review?"Separate review":"Final review"} · {j.path} · {j.reviewer} · {j.verdict}</b> {j.reason}</p>)}
      {r.files.map(f=><details className="rounded-md border bg-background" key={f.path}>
        <summary className="cursor-pointer p-3 font-medium">{f.path} · {f.author}</summary>
        <pre className="whitespace-pre-wrap break-words border-t p-4 font-sans text-sm leading-6">{f.text}</pre>
      </details>)}
    </div>}
  </details>;
}

export default function Campaigns() {
  const [groups,setGroups] = useState<Group[]>([]);
  const [failure,setFailure] = useState(false);
  const [time,setTime] = useState("");
  useEffect(()=>{
    let active=true;
    let timer:ReturnType<typeof setTimeout>;
    async function update(){
      try {
        const res=await fetch("/engine/campaigns",{cache:"no-store"});
        if (!res.ok) throw Error();
        const data:Group[]=await res.json();
        if(active){setGroups(data);setFailure(false);setTime(new Date().toLocaleTimeString());}
      } catch {if(active) setFailure(true);}
      if(active) timer=setTimeout(update,10000);
    }
    void update();
    return ()=>{active=false;clearTimeout(timer);};
  },[]);
  const runs=groups.flatMap(g=>g.rows).filter(r=>r.id);
  return <><LabHeader/><main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
    <div><h1 className="font-heading text-3xl font-semibold">SDK campaigns</h1>
      <p className="mt-2 text-sm text-muted-foreground">Local experiments · Refreshes every 10 seconds {time && "· Last read "+time}</p></div>
    {failure && <p role="alert">Refresh failed. Results may be stale.</p>}
    {!time && !failure && <p>Reading local records…</p>}
    {time && !groups.length && <p>No campaigns indexed. Select the shared outputs to display with examples/index_campaigns.py.</p>}
    <div className="grid grid-cols-2 gap-4 rounded-xl bg-slate-900 p-5 text-white md:grid-cols-4">
      {[["Active",runs.filter(r=>r.status==="running").length],["Interrupted",runs.filter(r=>r.status==="interrupted").length],
        ["Shared files",runs.reduce((n,r)=>n+r.files.length,0)],["Settled estimate",usd(runs.reduce((n,r)=>n+r.cost,0))]].map(([k,v])=>
        <div key={k}><div className="text-sm text-slate-300">{k}</div><b className="text-2xl font-medium tabular-nums">{v}</b></div>)}
    </div>
    <p className="text-sm text-muted-foreground">Checks reflect each study’s criteria. Some verify only that a file was saved. Expand a run to inspect the output and evidence. A saved draft can survive a failed run. Separate reviews keep the original status. Costs include separate reviews and exclude unsettled calls.</p>
    <details className="rounded-xl border p-4 text-sm">
      <summary className="cursor-pointer font-medium">How agents become a team</summary>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        {[["1 · Individual agent","Private files, memory, tools and a bounded view of the goal."],
          ["2 · Coordination","Messages carry evidence. Tasks name owners. Shared files record what changed."],
          ["3 · Outcome","Study rules test the latest files. A separate reviewer can challenge the result."]].map(([title,body])=>
            <div key={title} className="rounded-md bg-muted p-3"><b>{title}</b><p className="mt-1">{body}</p></div>)}
      </div>
      <p className="mt-3 border-t pt-3">The runtime schedules each agent, enforces permissions, meters spend and records the trace. The team can still leave work unclaimed or duplicate it. Check the action log against the task owners and the saved files.</p>
    </details>
    <CompareExploration runs={runs}/>
    {[...groups].reverse().map(g=><section className="min-w-0 overflow-hidden rounded-xl border" key={g.name}>
      <h2 className="p-4 font-semibold">{g.name}</h2>
      {g.rows.map(r=><Case row={r} key={r.name}/>)}
    </section>)}
  </main></>;
}
