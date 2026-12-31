"use client";

import { useEffect, useState } from "react";

type Turn = { round:number; phase:string; start:number; end?:number; queue_ms:number };
type Invocation = { agent?: string; model?: string; round?: number; limit?: number; start: string };
type Audit = {
  id:string; slots:number; schedule:string; peak_turns:number; peak_calls:number; seconds:number;
  occupancy:number | null; median_queue_ms:number | null; max_queue_ms:number;
  queue_includes_barrier?:boolean; turns_open:number; unmatched_transports:number; same_agent_overlaps:number;
  open_calls?:Invocation[]; longest_call?:Invocation & {seconds:number};
  seconds_by_active_calls:Record<string,number>;
  timeline:Record<string,Turn[]>; models:Record<string,Record<string,number>>;
};
const waitTime = (ms:number) => ms<1000 ? ms.toFixed(2)+" ms" : (ms/1000).toFixed(2)+" s";

export function Parallel({id,live,select}:{id:string;live:boolean;select:(agent:string)=>void}) {
  const [open,setOpen] = useState(false);
  const [audit,setAudit] = useState<Audit>();
  const [sampleTime,setSampleTime] = useState(0);
  const [error,setError] = useState(false);
  useEffect(()=>{
    if (!open) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const res = await fetch("/engine/runs/"+id+"/parallel",{signal:controller.signal,cache:"no-store"});
        if (!res.ok) throw Error();
        const a:Audit = await res.json();
        if (!controller.signal.aborted) { setSampleTime(Date.now()); setAudit(a); setError(false); }
      } catch { if (!controller.signal.aborted) setError(true); }
      if (live && !controller.signal.aborted) timer = setTimeout(refresh,5000);
    }
    void refresh();
    return ()=>{ controller.abort(); clearTimeout(timer); };
  },[open,live,id]);
  const data = audit?.id===id ? audit : undefined;
  const duration = Math.max(0.001,data?.seconds ?? 0);
  function describe(call:Invocation) {
    return <>{call.agent && <button className="font-mono underline" onClick={()=>select(call.agent!)}>{call.agent}</button>}
      {call.round != null && " · round "+call.round} · {call.model || "unknown model"}
      {call.limit != null && " · output limit "+call.limit.toLocaleString()}</>;
  }
  return <details className="mb-3 rounded-lg border p-3 text-xs tabular-nums" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary className="cursor-pointer font-semibold">Parallel execution · turns, model calls and queue time</summary>
    {error && <p role="status">Could not refresh the timeline.</p>}
    {open && !data && !error && <p>Reading scheduler events…</p>}
    {open && data && (data.peak_turns===0 ? <p className="mt-2">No individual turn intervals recorded.</p> : <>
      <p className="mt-3 font-semibold">{data.schedule} · peak {data.peak_turns}/{data.slots} slots · {data.peak_calls} simultaneous model calls · {data.occupancy==null?"–":(data.occupancy*100).toFixed(1)+"%"} slot use</p>
      {data.queue_includes_barrier && <p>Queue times include waiting for peers before the final turn.</p>}
      <p className="my-2">Median queue {waitTime(data.median_queue_ms??0)} · longest queue {waitTime(data.max_queue_ms)} · {data.same_agent_overlaps} overlapping turns for the same agent</p>
      {data.longest_call && <p className="mb-2 break-words">Longest closed call · {data.longest_call.seconds.toFixed(1)} s · {describe(data.longest_call)}</p>}
      {!!data.open_calls?.length && <div className="mb-2 max-h-36 overflow-auto rounded bg-muted p-2">
        <strong>{live ? "Awaiting model responses" : "Calls without closing events"}</strong>
        {data.open_calls.map((call,i)=><p className="break-words" key={i}>{describe(call)}
          {live && " · "+Math.max(0,Math.round((sampleTime-Date.parse(call.start))/1000))+" s at last refresh"}</p>)}
      </div>}
      <p className="mb-2">{data.schedule==="rounds"?"Each round waits for its last agent.":"Each agent advances on its own clock."} Bars show turns. Gaps can include queue time and waiting for peers. Select a bar to inspect that agent below.</p>
      <div className="max-h-72 overflow-auto">
        <div className="min-w-[360px]">
          <div className="ml-14 flex justify-between text-muted-foreground"><span>0s</span><span>{(duration/2).toFixed(1)}s</span><span>{data.seconds.toFixed(1)}s</span></div>
          {Object.keys(data.timeline).sort().map(agent=>
            <div key={agent} className="flex h-7 items-center">
              <button type="button" className="w-14 text-left font-mono underline" onClick={()=>select(agent)}>{agent}</button>
              <div className="relative h-5 flex-1 rounded bg-muted">
                {data.timeline[agent].map((t,i)=>{
                  const label = [agent,Object.keys(data.models[agent]??{}).join(", "),t.phase+" "+t.round,
                    t.start+"s – "+(t.end==null?"open":t.end+"s"),"queued "+waitTime(t.queue_ms)].join(" · ");
                  return <button key={i} type="button" title={label} aria-label={label} onClick={()=>select(agent)}
                    className={"absolute inset-y-0 min-w-px rounded-sm border-r border-background hover:bg-blue-500 "+(t.end==null?"bg-amber-500":i%2?"bg-sky-700":"bg-teal-700")}
                    style={{left:100*t.start/duration+"%",width:100*((t.end??duration)-t.start)/duration+"%"}}/>;
                })}
              </div>
            </div>)}
        </div>
      </div>
      <p className="mt-2">Time by simultaneous client calls · {Object.entries(data.seconds_by_active_calls).map(([n,s])=>n+" calls for "+s+"s").join(" · ")}</p>
      <p className="mt-1 text-muted-foreground">Through the latest recorded event. Alternating colors separate turns. Amber marks an open turn. {data.turns_open} open turns · {data.unmatched_transports} calls without a closing event. Client calls measure requests in flight, not provider hardware use.</p>
    </>)}
  </details>;
}
