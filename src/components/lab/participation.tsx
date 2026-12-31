"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Parallel } from "./parallel";
import type { RunRecord } from "@/lib/lab-types";

type Delivery = import("@/lib/lab-types").MessageExposure & {
  verified_handoffs: number; handoffs_accepted: number;
  handoffs_in: number; acknowledged:number; handoffs_read: number; handoffs_cited:number;
};
type Person = Partial<Delivery> & {
  id: string; models: Record<string,number>; tools: Record<string,number>;
  calls: number; tokens: number; messages: number; shared: number; private: number;
  failed: number; invalid: number; empty: number;
};
type Item = {
  target?:string; verdict?:string; seq: number; ts: string; who: string; step: number; kind: string; tool?: string; ok: number | null;
  code: number | null; path?: string; author?: string; scope?: string; source?: string; hits: number | null;
  credits: number | null; excerpt: string; stdout?: string; recipients: number | null; refs: number | null;
};
type Panel = {state:"dismissed"|"upheld"|"incomplete"; members:string[]; votes:{
  reviewer:string; verdict:string; seq:number; quote:string; evidence:string; read_ref:string;
}[]};
type Gate = {accepted:boolean; required_reviewers?:number; require_revision?:boolean; revised_after_feedback:boolean; reviewers:string[]; structure?:string;
  research?:{queries:number;counted_queries?:number;matched_queries?:number;required_queries?:number;required_hosts?:number;retrieved_urls:number;memo_urls:number;matched:number;matched_hosts:string[]};
  checks:{dependencies?:{path:string;version:number;require_read:boolean}[];panel?:Panel|null;author?:string;path:string;criterion:string;version:number;state:string;reviews:{reviewer:string;verdict:string;evidence:string}[]}[]};
type Roundup = {checks: {label:string;met:boolean;detail:string}[]; notes:{path:string;author:string;version:number;links:number;matched:number}[]};
type Finding = {layer:string;code:string;count:number;level:string;
  examples:{clock:string;seq:number;agent?:string;round?:number;model?:string;turn_id?:string}[]};
type Revision = {version:number; state:string; objectors:string[]};
type RepairCycle = {round:number; status:string; files:{
  path:string; before:Revision; after:Revision|null; blocked:string|null;
  turns:{agent:string;role:string;stage:string;outcome:string|null;reserve?:boolean;checked?:boolean;
    submitted?:boolean; turn_reads?:number; write_attempts?:number; passed?:boolean; previous_writer?:string;
    progress?:"read"|"blocked"|"decide";decision_prompts?:number}[];
  writes:{agent:string;seq:number}[];
  checks:{agent:string;seq:number;version:number;verdict:string}[];
}[]};
type PhaseUsage = {round:number|null;stage:string;calls:number;input:number;output:number;rejected:number};
type PromptAudit = {
  plans?:{agent:string; saved:number; linked:number; recalled:number; stale:number; refreshed:number; retired:number; rejected:number; omitted:number}[];
  by_model:{model:string; replies:number; system_chars:number; all_chars:number; invalid:number; truncated:number; empty_truncated:number; concurrent_conflicts:number}[];
  recovered:{agent:string;handoff:number;opened:number;write:number}[];
  conflicts:{agent:string; peer:string; turn:string; dispatch:number; write:number; rejected:number; tool:string}[];
  memory:{agent:string; summaries:number; memory_read:number; memory_write:number; replacements:number; inbox_read:number; notes_shown:number|null}[];
};
type AgentOutput = { peak?: number; length_stops?: number; invalid_at_limit?: number };
type Page = { diagnostics?:{prompt_audit?:PromptAudit; output_by_agent?:Record<string, AgentOutput>; usage_by_stage?:PhaseUsage[]; repair_cycles?:RepairCycle[]; findings:Finding[]; metrics:Record<string, number|null>}; roundup?:Roundup; communication:Delivery & { messages:number; single_recipient:number }; gate?:Gate; agents: Person[]; items: Item[]; more: boolean };
const describe = (values: Record<string,number>) => Object.entries(values).map(([k,v]) => k + " × " + v).join(" · ");

export function Participation({run, live}: {run: RunRecord; live:boolean}) {
  const [actor, setActor] = useState("");
  const [before, setBefore] = useState<number>();
  const [data, setData] = useState<{key:string; page:Page}>();
  const [error, setError] = useState(false);
  const key = run.id + "/participation?actor=" + encodeURIComponent(actor) + (before ? "&before="+before : "");
  const page = data?.key === key ? data.page : undefined;
  const usage = page?.diagnostics?.metrics;
  const audit = page?.diagnostics?.prompt_audit;
  const person = page?.agents.find(a => a.id === actor);
  const output = page?.diagnostics?.output_by_agent?.[actor];
  useEffect(() => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const res = await fetch("/engine/runs/"+key, {signal:abort.signal,cache:"no-store"});
        if (!res.ok) throw Error();
        const page: Page = await res.json();
        if (!abort.signal.aborted) { setData({key,page}); setError(false); }
      } catch { if (!abort.signal.aborted) setError(true); }
      if (!abort.signal.aborted && live && !before) timer = setTimeout(refresh, 5000);
    }
    void refresh();
    return () => {abort.abort(); clearTimeout(timer);};
  }, [key,live,before]);
  function select(id:string) {setActor(id); setBefore(undefined);}
  return <section id="work" className="min-w-0 scroll-mt-20 rounded-xl border bg-card p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Who did what</h2>
      <button type="button" className="rounded-md border px-3 py-1 text-sm aria-pressed:bg-teal-800 aria-pressed:text-white"
        aria-pressed={!actor} onClick={()=>select("")}>Shared board</button>
    </div>
    <p className="my-2 text-xs text-muted-foreground">Select an agent for its tool history. Counts cover the run so far. Messages describe intentions. Successful writes record changes.</p>
    <Parallel id={run.id} live={live} select={select}/>
    {usage && !!usage.search_calls && <section className="mb-3 rounded-lg border p-3 text-xs">
      <h3 className="text-sm font-semibold">Research handoffs</h3>
      <p className="mt-1">{usage.search_calls} search attempts · {usage.search_errors} failed · {usage.searches_with_hits} returned web links · {usage.search_snapshots_read} of {usage.search_snapshots} tracked private snapshots reopened</p>
      <ol className="my-3 grid grid-cols-2 gap-2 md:grid-cols-4">
        {([["Files with links sent",usage.research_transfers],["Opened by recipient",usage.research_transfers_read],
          ["Link also in shared work",usage.research_transfers_overlap],["Transfer cited",usage.research_transfers_credited]] as const)
          .map(([label,count])=><li key={label} className="rounded-md bg-muted px-3 py-2">
            <span className="block text-xl font-semibold tabular-nums">{count ?? "—"}</span>{label}
          </li>)}
      </ol>
      <p className="mb-1">Files with links visible to recipients · {usage.research_transfers_shown} from {usage.research_senders_shown} distinct {usage.research_senders_shown === 1 ? "sender" : "senders"}</p>
      <p className="text-muted-foreground">Counts track files with links returned to the sender. Overlap requires a displayed link to appear in the recipient’s latest shared write. The writer may also have found it independently. Credit also requires a reference to the transfer or its read. Direct board reads and messages are separate. Check each claim against its source.</p>
    </section>}
    {usage && (usage.project_sections != null || usage.critique_assigned != null || usage.shared_trials != null) &&
      <section className="mb-3 space-y-2 rounded-lg border p-3 text-xs">
        <strong>Project coordination</strong>
        {usage.project_sections != null && <p>{usage.project_sections_shown} of {usage.project_sections} project updates fit in full across all prompts.</p>}
        {usage.shared_trials != null && <p>{usage.shared_trials} shared trials · {usage.shared_repeats} repeats · {usage.shared_peer_repeats} repeats where a different agent last tested the same parameters.</p>}
        {usage.critique_assigned != null && <>
          <p>{usage.critique_assigned} draft checks assigned · {usage.critique_shown} instructions shown · {usage.critique_opened} drafts opened by the assigned reviewer</p>
          <p>{usage.critique_changed} assigned drafts changed · {usage.critique_reopened} latest revisions opened by the reviewer</p>
          {!!usage.critique_changed && usage.critique_changed > (usage.critique_reopened ?? 0) && <p className="text-amber-800">Some final revisions still need independent review.</p>}
          <p className="text-muted-foreground">Opened means a page of that exact version appeared in a reviewer prompt. Review quality and acceptance require separate checks.</p>
        </>}
      </section>}
    {usage && !!usage.metered && <div className="mb-3 rounded-lg border p-3 text-xs">
      <strong>Context and tokens</strong> · {usage.metered} metered calls · {usage.input_tokens?.toLocaleString()} input · {usage.output_tokens?.toLocaleString()} output
      <p className="mt-1">{Math.round(usage.mean_input_tokens ?? 0).toLocaleString()} average input per call · {usage.peak_input_tokens?.toLocaleString()} peak</p>
      {!!usage.invalid_replies && <p className="mt-1">
        {usage.invalid_replies} rejected replies{usage.invalid_reply_tokens != null && " · " + usage.invalid_reply_tokens.toLocaleString() + " tokens including their inputs"}
      </p>}
      {!!usage.versioned_reads && <p className="mt-1">{usage.repeated_reads} of {usage.versioned_reads} versioned reads reopened the same page in the same round.</p>}
      {!!usage.recall_prompts && <p className="mt-1">
        Passage recall · {usage.recall_shown} of {usage.recall_selected} selected excerpts fit in prompts · {usage.recall_chars?.toLocaleString()} characters.
        {" "}{usage.checks_with_recall} peer checks followed a prompt with excerpts. {usage.tools_citing_recall} successful tool calls explicitly cited a recalled read.
      </p>}
      {!!usage.shorthand_actions && <p className="mt-1">{usage.shorthand_actions} shorthand tool requests normalized before validation.</p>}
      {!!page?.diagnostics?.usage_by_stage?.length && <details className="mt-2">
        <summary className="cursor-pointer font-medium">Token use by round and stage</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full whitespace-nowrap text-right tabular-nums">
            <thead><tr><th className="text-left">Stage</th><th>Calls</th><th>Input</th><th>Output</th><th>Avg input</th><th>Rejected</th></tr></thead>
            <tbody>{page.diagnostics.usage_by_stage.map(row =>
              <tr key={row.round + "/" + row.stage} className="border-t [&>td]:px-1 [&>td]:py-1">
                <td className="text-left">{row.round != null && "R" + row.round + " · "}{row.stage.replaceAll("_"," ")}</td>
                <td>{row.calls}</td><td>{row.input.toLocaleString()}</td><td>{row.output.toLocaleString()}</td>
                <td>{Math.round(row.input / row.calls).toLocaleString()}</td><td>{row.rejected}</td>
              </tr>)}</tbody>
          </table>
        </div>
        <p className="mt-1 text-muted-foreground">Metered calls only. Rejected replies must match a recorded attempt ID.</p>
      </details>}
      {!!usage.paced_turns && <p className="mt-1">{usage.paced_turns} turns yielded to preserve remaining tokens.</p>}
      {!!usage.measured_prompts && <p className="mt-1">{usage.raw_feedback_chars?.toLocaleString()} characters of raw feedback → {usage.projected_feedback_chars?.toLocaleString()} after filtering · {usage.stale_results_suppressed} stale results removed</p>}
    </div>}
    {audit && !!audit.by_model.length && <details className="mb-3 min-w-0 rounded-lg border p-3 text-xs">
      <summary className="cursor-pointer font-medium">Prompts and memory · {run.config.context_policy?.focus_work ? "Focused" : "Standard"} · {usage?.memory_write ?? 0} agent notes · {usage?.summaries ?? 0} automatic summaries</summary>
      {Object.keys(run.config.file_leads ?? {}).length > 0 && <p className="mt-2">Public drafting leads · {Object.entries(run.config.file_leads ?? {}).map(([file,id])=>file+" → "+id).join(" · ")}</p>}
      <p className="my-2 text-muted-foreground">Replies linked to a recorded prompt. System share measures characters across those prompts. Roles and workload vary by model.</p>
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap text-right tabular-nums">
          <thead><tr><th className="text-left">Model</th><th>Replies</th><th>System share</th><th>Rejected</th><th>Cut short</th><th>Empty cutoffs</th></tr></thead>
          <tbody>{audit.by_model.map(m=><tr className="border-t [&>td]:px-1 [&>td]:py-1" key={m.model}>
            <td className="text-left">{m.model}</td><td>{m.replies}</td><td>{m.all_chars ? Math.round(m.system_chars*100/m.all_chars)+"%" : "—"}</td><td>{m.invalid}</td><td>{m.truncated}</td><td>{m.empty_truncated}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {!!usage?.version_conflicts && <div className="mt-3">
        <p>{usage.version_conflicts} version conflicts · {usage.linked_conflicts} linked to a model call and file write · {usage.concurrent_conflicts} involved a peer changing the file after dispatch.</p>
        {audit.conflicts.map(c=><button key={c.rejected} className="mt-1 block text-left underline" onClick={()=>select(c.agent)}>
          {c.agent} called #{c.dispatch} → {c.peer} wrote #{c.write} → {c.tool} rejected #{c.rejected}
        </button>)}
      </div>}
      {!!usage?.writes_with_nested_refs && <div className="mt-2">
        <p>{usage.writes_with_nested_refs} shared writes put visible references inside tool arguments. These historical links are separate from recorded citations.</p>
        {audit.recovered?.map(row=><button key={row.write+"/"+row.opened} className="block text-left underline" onClick={()=>select(row.agent)}>
          Handoff #{row.handoff} → {row.agent} opened #{row.opened} → cited in write #{row.write}
        </button>)}
      </div>}
      {!!audit.plans?.length && <>
        <h4 className="mt-3 font-medium">Private plans · {usage?.plans_saved} saved · {usage?.plans_recalled} shown in a later round</h4>
        <p className="my-2 text-muted-foreground">Linked plans depend on shared files. When a file changes, the agent sees a warning in place of the plan. Refreshed counts updates after a new read. Shown and stale count distinct revisions.</p>
        <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-right tabular-nums">
          <thead><tr><th className="text-left">Agent</th><th>Saved</th><th>Linked</th><th>Shown later</th><th>Stale</th><th>Refreshed</th><th>Retired</th><th>Rejected</th><th>Omitted</th></tr></thead>
          <tbody>{audit.plans.map(p=><tr className="border-t [&>td]:px-1 [&>td]:py-1" key={p.agent}>
            <td className="text-left"><button className="underline" onClick={()=>select(p.agent)}>{p.agent}</button></td>
            <td>{p.saved}</td><td>{p.linked}</td><td>{p.recalled}</td><td>{p.stale}</td><td>{p.refreshed}</td><td>{p.retired}</td><td>{p.rejected}</td><td>{p.omitted}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
      {!!audit.memory.length && <>
        <p className="my-2 text-muted-foreground">Reads and notes count successful memory tools. Shown counts distinct explicit notes included in journal excerpts in later prompts. A dash means this run lacks that measurement.</p>
        <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-right tabular-nums">
          <thead><tr><th className="text-left">Agent</th><th>Notes</th><th>Revised</th><th>Shown</th><th>Reads</th><th>Summaries</th><th>Inbox reads</th></tr></thead>
          <tbody>{audit.memory.map(m=><tr className="border-t [&>td]:px-1 [&>td]:py-1" key={m.agent}>
            <td className="text-left"><button className="underline" onClick={()=>select(m.agent)}>{m.agent}</button></td><td>{m.memory_write}</td><td>{m.replacements}</td><td>{m.notes_shown ?? "—"}</td><td>{m.memory_read}</td><td>{m.summaries}</td><td>{m.inbox_read}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
    </details>}
    {!!page?.diagnostics?.findings.length && <details className="mb-3 rounded-lg border p-3 text-xs">
      <summary className="cursor-pointer font-medium">Trace audit · {page.diagnostics.findings.length} findings · {page.diagnostics.findings[0].code.replaceAll("_"," ")}</summary>
      <p className="my-2 text-muted-foreground">Counts can overlap. Message counts are per recipient. Warnings flag evidence to inspect. Event and trace numbers use separate sequences. Select an agent to see its work.</p>
      {page.diagnostics.findings.map(f => <div key={f.layer + f.code} className="flex flex-wrap items-center gap-2 border-t py-2">
        <strong className={f.level==="error" ? "text-red-700" : "text-amber-800"}>{f.level} · {f.layer}</strong>
        <span>{f.code.replaceAll("_"," ")} × {f.count}</span>
        {f.examples.map(e => <button type="button" key={e.clock + e.seq} className="rounded border px-2 py-1 enabled:underline"
          onClick={() => {if(e.agent)select(e.agent);}} disabled={!e.agent} title={[e.model,e.turn_id].filter(Boolean).join(" · ")}>
          {e.agent} {e.round ? "R"+e.round+" · " : ""}{e.clock} #{e.seq}
        </button>)}
      </div>)}
    </details>}
    {page?.communication && <details className="mb-3 rounded-lg border border-teal-800/20 bg-teal-50 p-3 text-xs text-teal-950">
      <summary className="cursor-pointer font-medium">
        {page.communication.messages} messages · {page.communication.single_recipient} to one recipient · {page.communication.prompt_matches}/{page.communication.addressed} deliveries matched in later prompts · {page.communication.handoffs_in} handoffs
      </summary>
      {page.communication.tagged_deliveries > 0 && <>
        {page.communication.single_tagged != null && <p className="mt-2">{page.communication.single_full}/{page.communication.single_tagged} one-recipient deliveries reached a prompt in full. {page.communication.single_no_later_prompt} had no later prompt. Across all messages the board showed a previously displayed update {page.communication.repeat_board_inputs} additional times.</p>}
        <p className="mt-2">{page.communication.prompt_ids}/{page.communication.tagged_deliveries} tagged deliveries reached a recipient prompt. {page.communication.excerpt_only} appeared only as excerpts. {page.communication.inbox_shown} appeared in full through the inbox.</p>
        <p className="mt-2">{page.communication.replied} were in prompts that received a model response. {page.communication.cited_deliveries} were explicitly cited in a shared write. Each message counts once per recipient. A response may concern another topic.</p>
      </>}
      {page.communication.addressed > (page.communication.tagged_deliveries ?? 0) &&
        <p className="mt-2">For older messages we estimate visibility by matching the sender and first 72 characters in a later prompt. Repetition and truncation affect this estimate.</p>}
      <p className="mt-2">{page.communication.no_later_prompt} deliveries had no later recipient prompt.</p>
      <p className="mt-2">{page.communication.acknowledged} handoff responses · {page.communication.handoffs_read} copies opened · {page.communication.verified_handoffs} versions verified · {page.communication.handoffs_accepted} verified acceptances · {page.communication.handoffs_cited} transfers cited in shared writes.</p>
    </details>}
    {page?.roundup && <div className="mb-3 rounded-lg border p-3 text-sm">
      <h3 className="font-semibold">Source audit · current draft</h3>
      {page.roundup.checks.map(c=><p key={c.label} className="mt-1 text-xs"><strong className={c.met?"text-teal-800":"text-amber-800"}>{c.met?"Found":"Needs review"} · {c.label}</strong> · {c.detail}</p>)}
      {page.roundup.notes.length>0 && <details className="mt-2 text-xs">
        <summary className="cursor-pointer">Research notes · links found in earlier tool results</summary>
        {page.roundup.notes.map(n=><p key={n.path} className="mt-1">{n.author} · {n.path} v{n.version} · {n.links?n.matched+"/"+n.links+" matched":"No links"}</p>)}
      </details>}
    </div>}
    {run.config.panel_source && <p className="mb-3 rounded-md border p-3 text-sm">
      <strong>Independent panel replay</strong> · Files and earlier reviews came from{" "}
      <Link className="underline" href={"/runs/"+run.config.panel_source+"#work"}>run {run.config.panel_source.slice(0,8)}</Link>.
      The source result is unchanged. Costs and activity here cover only this panel.
    </p>}
    {page?.gate?.checks.map(file => {
      const panel = file.panel;
      if (!panel) return null;
      const missing = panel.members.filter(who=>!panel.votes.some(v=>v.reviewer===who));
      return <section key={file.path} className="mb-3 space-y-2 rounded-lg border p-3 text-sm [overflow-wrap:anywhere]">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold">Panel decision · {file.path} v{file.version}</h3>
          <strong className={panel.state==="dismissed" ? "text-teal-800 dark:text-teal-300" : "text-amber-700 dark:text-amber-300"}>
            {panel.state==="dismissed" ? "Objections dismissed" : panel.state==="upheld" ? "Changes still required" : "Awaiting evidence"}
          </strong>
        </div>
        {file.reviews.filter(r=>r.verdict==="changes").map(r=>
          <p key={r.reviewer} className="text-xs"><strong>{r.reviewer} objected</strong> · {r.evidence}</p>)}
        <div className="grid gap-2 sm:grid-cols-2">
          {panel.votes.map(v=><details className="min-w-0 rounded-md bg-muted p-3 text-xs" key={v.reviewer}>
            <summary className="cursor-pointer font-semibold">{v.reviewer} · {v.verdict==="approve" ? "Approved" : "Requested changes"} · #{v.seq}</summary>
            <blockquote className="my-2 whitespace-pre-wrap border-l-2 border-teal-600 pl-2">{v.quote}</blockquote>
            <p>{v.evidence}</p>
            <button type="button" className="mt-2 underline" onClick={()=>select(v.reviewer)}>Inspect read {v.read_ref}</button>
          </details>)}
        </div>
        {missing.length>0 && <p className="text-xs">No recorded vote from {missing.join(", ")}</p>}
      </section>;
    })}
    {page?.diagnostics?.repair_cycles?.map(cycle =>
      <section key={cycle.round} className="mb-4 rounded-lg border p-3 text-sm">
        <h3 className="font-medium">{run.config.panel_source ? "Panel round" : "Repair round"} {cycle.round} · {cycle.status}</h3>
        <p className="mb-2 text-xs text-muted-foreground">Select an agent to inspect their work. Trace numbers identify saved edits and peer checks.</p>
        {cycle.files.map(file => <div key={file.path} className="space-y-1 border-t py-2 text-xs">
          <div className="flex flex-wrap items-baseline gap-2">
            <strong className="font-mono [overflow-wrap:anywhere]">{file.path}</strong>
            <span>v{file.before.version} {file.before.state}</span>
            {file.after && <span className={file.after.state === "approved" ? "font-medium" : "text-amber-700 dark:text-amber-300"}>
              → v{file.after.version} {file.after.state}
            </span>}
          </div>
          {file.before.objectors.length > 0 && <p>Changes requested by {file.before.objectors.join(", ")}</p>}
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {file.turns.map(t => <button type="button" className="underline" key={t.agent} onClick={()=>select(t.agent)}>
              {t.agent} · {t.reserve ? "reserve review" : t.role} · {t.role==="correct" && t.outcome==="acted"
                ? (t.submitted ? "saved" : t.passed ? "passed" : "finished without a write")
                : (t.outcome || t.stage).replaceAll("_"," ")}
            </button>)}
          </div>
          {file.turns.filter(t=>t.role==="correct" && t.submitted!=null).map(t=>
            <p key={t.agent} className="text-muted-foreground">
              {t.previous_writer && <>Draft reassigned from {t.previous_writer} to {t.agent} · </>}
              {t.turn_reads} reads this turn · {t.write_attempts} write attempts for this file
              {!t.submitted && (cycle.status==="in progress" && !t.outcome ? " · Awaiting submission" : " · No shared write recorded")}
            </p>)}
          {file.turns.filter(t=>t.role==="recheck" && t.checked===false).map(t=>
            <p key={t.agent} className="text-muted-foreground">
              {t.agent} · {cycle.status==="in progress" ? "Awaiting verdict" : "No verdict recorded"}
              {t.progress==="decide" && ` · All required pages shown · ${t.decision_prompts} decision prompts`}
              {t.progress==="read" && " · Required pages still missing from the last prompt"}
              {t.progress==="blocked" && " · Missing shared input"}
            </p>)}
          {file.writes.map(w => <p key={w.seq}>#{w.seq} · {w.agent} saved a revision</p>)}
          {file.checks.map(c => <p key={c.seq}>#{c.seq} · {c.agent} checked v{c.version} · {c.verdict === "approve" ? "approved" : "changes requested"}</p>)}
          {file.blocked && <p className="font-medium">{file.blocked}</p>}
        </div>)}
      </section>)}
    {page?.gate && <div className="mb-4 rounded-lg bg-muted p-3 text-sm">
      <div className="flex flex-wrap gap-2 font-medium"><span>{run.finished_at && "Recorded result · "}{page.gate.accepted?(run.config.panel_source?"Checklist passed on replay":"Peer accepted"):"Checklist incomplete"}</span>
        <span>· {page.gate.reviewers.length} of {page.gate.required_reviewers ?? 2} required reviewers · {page.gate.revised_after_feedback?"Revised after feedback":page.gate.require_revision===false?"Revision optional":"Revision still needed"}</span></div>
      {page.gate.research && <p className="mt-2 text-xs">
        {page.gate.research.counted_queries ?? page.gate.research.queries} of {page.gate.research.required_queries ?? 2} required searches counted · {page.gate.research.queries} distinct searches · {page.gate.research.retrieved_urls} URLs returned · {page.gate.research.matched}/{page.gate.research.memo_urls} memo links matched · {page.gate.research.matched_hosts.length} of {page.gate.research.required_hosts ?? 2} required source hosts. A matching URL still needs a fact check.
      </p>}
      {page.gate.structure && <p className="mt-1 text-xs">{page.gate.structure}</p>}
      <div className="mt-2 grid gap-2 sm:grid-cols-2">{page.gate.checks.map(c=>
        <details key={c.path} className="rounded-md border bg-background p-2 text-xs">
          <summary className="cursor-pointer font-semibold">{c.path} · v{c.version} {c.author && "· "+c.author} · {c.state}</summary>
          <p className="mt-2">{c.criterion}</p>
          {c.dependencies?.map(d=><p key={d.path} className="mt-1 text-muted-foreground">
            Review depends on {d.path} {d.version ? "v"+d.version : "(missing)"}{d.require_read && " · current version required"}
          </p>)}
          {c.reviews.map(r=><p key={r.reviewer} className="mt-2">{r.reviewer} · {r.verdict} · {r.evidence}</p>)}
        </details>)}</div></div>}
    {error && <p role="status" className="text-sm">Work history unavailable. The trace is still available below.</p>}
    <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.25fr)]">
      <div className="max-h-96 overflow-auto">
        <table className="w-full text-right text-xs tabular-nums">
          <thead className="sticky top-0 bg-muted"><tr>{["Agent","Replies","Sent","Shared writes","Private writes","Tool errors"].map(s=><th key={s} className="p-2">{s}</th>)}</tr></thead>
          <tbody>{page?.agents.map(a=><tr key={a.id} className={actor===a.id?"bg-teal-100 text-teal-950":"border-b"}>
            <td><button type="button" className="p-2 font-mono font-semibold underline" onClick={()=>select(a.id)}>{a.id}</button></td>
            {[a.calls,a.messages,a.shared,a.private,a.failed].map((v,i)=><td key={i} className="p-2">{v}</td>)}
          </tr>)}</tbody>
        </table>
      </div>
      <div className="min-w-0 text-xs">
        {person && <div className="mb-2 grid gap-1 rounded-md bg-muted p-2">
          <strong>{person.id} · {describe(person.models) || "Awaiting replies"}</strong>
          {run.config.agent_goals?.[actor] && <span>{run.config.agent_goals[actor]}</span>}
          <span>{person.prompt_matches??0}/{person.addressed??0} incoming deliveries matched {person.tagged_deliveries ? `· ${person.excerpt_only} excerpt only · ${person.cited_deliveries} cited in shared writes` : ""} · {person.handoffs_in??0} handoffs received · {person.acknowledged??0} acknowledged</span>
          <span>{person.tokens.toLocaleString()} tokens in replies · {person.invalid} invalid · {person.empty} empty</span>
          {output && <span>Peak output · {output.peak?.toLocaleString() ?? "unreported"} tokens · reply limit {(run.config.agent_max_tokens?.[actor] ?? run.config.max_tokens)?.toLocaleString()} · {output.length_stops ?? 0} provider length stops · {output.invalid_at_limit ?? 0} invalid at limit</span>}
          <span>{describe(person.tools) || "No tool attempts recorded"}</span>
        </div>}
        <div className="flex items-center justify-between gap-2"><b>{actor || "Board updates, files and messages"}</b>
          {before && <button className="underline" onClick={()=>setBefore(undefined)}>Latest</button>}
          {page?.more && <button className="underline" onClick={()=>setBefore(page.items.at(-1)?.seq)}>Older ↓</button>}</div>
        <div key={key} className="mt-2 max-h-80 overflow-y-auto">
          {!page && !error && "Loading history…"}
          {page?.items.length===0 && "No matching activity yet."}
          {page?.items.map(t=>{
            const failed=t.ok===0 || (t.code!=null && t.code!==0);
            return <details key={t.seq} className="border-t py-2 pr-2">
              <summary className="cursor-pointer break-words">
                <span className="font-semibold">{t.who}{t.target && " → "+t.target} · {t.tool || t.kind} {t.path} {t.verdict} </span>
                <span className={failed?"font-semibold text-red-700":"text-muted-foreground"}>
                  {failed?"Failed":t.ok===1?"OK":""} {t.scope} · step {t.step} · #{t.seq}
                  {t.recipients!=null && " · "+t.recipients+" recipients"}
                  {t.code!=null && " · exit "+t.code}
                  {t.hits!=null && " · "+t.hits+" hits"}
                </span>
                <p className="mt-1 line-clamp-2 leading-5">{t.excerpt || t.stdout || (t.author && "Read from "+t.author)}</p>
              </summary>
              <p className="mt-1 text-muted-foreground">{t.ts} {t.source} {t.credits!=null && t.credits+" credits"} {t.refs ? " · "+t.refs+" references":""}</p>
              <pre className="mt-1 whitespace-pre-wrap break-all font-mono">{[t.excerpt,t.stdout].filter(Boolean).join("\n")}</pre>
            </details>;
          })}
        </div>
        <p className="mt-2 text-muted-foreground">Newest first · excerpts from recorded actions · expand for details</p>
      </div>
    </div>
  </section>;
}
