"use client";

import { useState } from "react";

type Counts = Partial<Record<"new"|"repeat"|"new_family"|"own_repeat"|"peer_repeat"|"tests"|"writes"|"changes"|"approve"|"peer_reads"|"sent"|"cited_peer_reads",number>>;
export type Evidence = {
  rounds: (Counts & {tick:number})[];
  agents: Record<string,Counts>;
  family_label?:string;
  settings:number;
  receipts?:boolean;
  prompt_rows?:number;
  peer_rows?:number;
  families:number;
  distinct_submissions:number;
  omitted:number;
  proposals:{actor:string; reason:string; first?:string; step?:number; selected:boolean; testers:number}[];
  outputs:{path:string;author:string;peers:string[]}[];
};
type Run = {trial_snapshot?:string;id?:string; name:string; study?:string; share_trials?:boolean; exploration?:Evidence; objective?:{name:string;value:number}};

const parts = [["new","New setting","bg-teal-700"],["peer_repeat","First test by this agent after a peer","bg-indigo-700"],["own_repeat","Retest by same agent","bg-slate-400"],["repeat","Repeat from saved counter","bg-sky-700"]] as const;
function Bars({rows,max}:{rows:[string,Counts][];max:number}) {
  return <div className="space-y-2">
    {rows.map(([name,c])=><div key={name} className="grid grid-cols-[4rem_minmax(0,1fr)_3rem] items-center gap-2">
      <span>{name}</span>
      <div className="flex h-6 overflow-hidden rounded-sm bg-muted">
        {parts.map(([key,label,color])=><div className={color+" flex items-center justify-center text-xs text-white"} key={key}
          style={{width:100*(c[key]??0)/max+"%"}} title={label+" · "+(c[key]??0)}
          aria-label={label+" "+(c[key]??0)}>{(c[key]??0)/max>.105?<span className={key==="own_repeat"?"text-slate-950":""}>{c[key]}</span>:null}</div>)}
      </div>
      <span className="text-right tabular-nums">{c.tests??0}</span>
      <span className="col-span-3 text-xs text-muted-foreground">{c.new??0} new · {c.repeat!=null ? c.repeat+" repeats" : (c.peer_repeat??0)+" after peers · "+(c.own_repeat??0)+" own repeats"}</span>
    </div>)}
  </div>;
}

export function CompareExploration({runs}:{runs:Run[]}) {
  const [pick,choose]=useState("");
  const [axis,by]=useState("round");
  const studies=Array.from(new Set(runs.filter(r=>(r.exploration?.family_label || r.exploration?.receipts) && r.study).map(r=>r.study!)));
  if(!studies.length) return null;
  const active=studies.includes(pick)?pick:studies[0];
  const selected=runs.filter(r=>r.study===active && (r.exploration?.family_label || r.exploration?.receipts))
    .sort((a,b)=>Number(a.share_trials)-Number(b.share_trials));
  const max = selected.reduce((peak,r)=>{
    const e=r.exploration!;
    const rows=axis==="agent"?Object.values(e.agents):e.rounds;
    return rows.reduce((n,c)=>Math.max(n,c.tests??0),peak);
  },1);
  return <article className="space-y-4 rounded-xl border p-4 text-sm sm:p-6" id="exploration">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="font-heading text-xl font-semibold">Exploration and selection</h2>
      <div className="flex flex-wrap gap-2">
        <select aria-label="Exploration study" className="max-w-full rounded-md border bg-background p-2" value={active} onChange={e=>choose(e.target.value)}>
          {studies.map(s=><option key={s} value={s}>{s.replaceAll("_"," ")}</option>)}
        </select>
        <select aria-label="Group tests by" className="rounded-md border bg-background p-2" value={axis} onChange={e=>by(e.target.value)}>
          <option value="round">By round</option><option value="agent">By agent</option>
        </select>
      </div>
    </div>
    <div className="flex flex-wrap gap-3 text-xs">
      {parts.map(([k,t,color])=><span className="inline-flex items-center gap-1" key={k}><span className={"size-3 rounded-sm "+color}/>{t}</span>)}
    </div>
    <div className="grid gap-4 lg:grid-cols-2" aria-live="polite">
      {selected.map(r=>{
        const e=r.exploration!;
        const rows:[string,Counts][]=axis==="agent"?Object.entries(e.agents).sort(([a],[b])=>a.localeCompare(b)):e.rounds.map(row=>["R"+row.tick,row]);
        return <div key={r.id} className="min-w-0 space-y-4 rounded-lg border p-4">
          <div className="flex flex-wrap items-baseline justify-between gap-1">
            <b>{r.trial_snapshot ? "Prior round · "+r.trial_snapshot : "Early trial sharing "+(r.share_trials?"on":"off")}</b>
            <span className="text-xs text-muted-foreground">{r.name}</span>
          </div>
          <Bars rows={rows} max={max}/>
          <p className="text-xs text-muted-foreground">{e.receipts ? e.settings+" settings first seen in the retained window" : e.settings+" different settings · "+e.families+" "+e.family_label+" · "+e.distinct_submissions+" distinct settings in "+e.proposals.length+" current submissions"}</p>
          {r.trial_snapshot && <p>{e.prompt_rows??0} measurement rows shown · {e.peer_rows??0} from peers</p>}
          {r.objective && <p>{r.objective.name} <b className="tabular-nums">{r.objective.value}</b></p>}
          {e.omitted>0 && <p>{e.omitted} unreadable measurements omitted.</p>}
          {e.proposals.length>0 && <details><summary className="cursor-pointer font-medium">Compare submitted reasons</summary>
            {e.proposals.map(p=><div className="mt-3 border-t pt-3 [overflow-wrap:anywhere]" key={p.actor}>
              <b>{p.actor}{p.selected?" · Selected":""}</b>
              <p className="mb-1 text-xs text-muted-foreground">{p.first?"First recorded test by "+p.first+" in round "+p.step:"No matching test found before publication"} · {p.testers} testers across run</p>
              <p>{p.reason}</p>
            </div>)}
          </details>}
        </div>;
      })}
    </div>
    <p className="text-xs leading-5 text-muted-foreground">Bars share a scale across the displayed runs. Only successful study measurements count. Saved counters track repeats within the retained window. Rows shown include repeated prompts. Private scripts can explore more. Different settings can express the same approach. A match cannot establish who originated an idea or whether someone copied it.</p>
  </article>;
}

export function Collaboration({data:e}:{data:Evidence}) {
  return <details className="rounded-md border bg-background p-3">
    <summary className="cursor-pointer font-medium">Peer evidence and revision history</summary>
    <p className="py-2 text-xs text-muted-foreground">Counts cover indexed paths. A read can be one page. Reviews apply to the version checked at that moment.</p>
    {e.rounds.map(r=><p key={r.tick} className="border-t py-2">
      <b>R{r.tick}</b> · {r.sent??0} messages · {r.peer_reads??0} peer reads · {r.writes??0} writes · {r.changes??0} change requests from reviews · {r.approve??0} approvals
    </p>)}
    <div className="mt-3 font-medium">Peer file reads cited in current outputs</div>
    {e.outputs.map(o=><p key={o.path}>{o.path} · {o.author} · {o.peers.join(", ") || "No direct file citation"}</p>)}
    {!e.outputs.length && <p>No current indexed outputs.</p>}
    <p className="mt-2 text-xs text-muted-foreground">A write can also draw on messages, earlier drafts or uncited evidence.</p>
  </details>;
}
