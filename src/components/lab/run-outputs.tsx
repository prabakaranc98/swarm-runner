"use client";

import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import { Download, FileText, LayoutGrid, Code2, Eye } from "lucide-react";
import { fetchOutputs, type OutputFile, type OutputSet } from "@/lib/lab-api";
import type { RunRecord, TeamworkObservation } from "@/lib/lab-types";
import { TeamPreview } from "./teamwork-panel";
import { HtmlPreview } from "./studio-view";

const labels: Record<string, string> = {
  approved: "Approved", changes: "Changes requested", "needs review": "Awaiting review",
  missing: "Missing", changed: "Revised since review", "recheck dependencies": "Recheck needed",
  saved: "Saved", unavailable: "Unavailable",
};

function FileState({state}: {state: string}) {
  const color = state === "approved" ? "text-teal-800 dark:text-teal-300"
    : state === "missing" || state === "unavailable" ? "text-red-700 dark:text-red-300"
    : state === "saved" ? "text-muted-foreground" : "text-amber-800 dark:text-amber-300";
  return <span className={"text-xs font-medium " + color}>{labels[state] ?? state}</span>;
}

function saveFile(file: OutputFile) {
  if (file.text == null) return;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([file.text], { type: "application/octet-stream" }));
  link.download = file.path.split("/").at(-1)!;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function DocumentView({file, onSelect}: {file: OutputFile; onSelect: (path: string) => void}) {
  const [source, setSource] = useState(false);
  const html = /\.html?$/i.test(file.path);
  const md = /\.(md|markdown)$/i.test(file.path);
  const available = file.text != null;
  return <div className="grid min-w-0 content-start gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="min-w-0">
        <h3 className="font-semibold wrap-anywhere">{file.path}</h3>
        <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-muted-foreground">
          <FileState state={file.state} />
          {available && <span>{file.author} · v{file.version} · {file.size?.toLocaleString()} bytes</span>}
        </div>
      </div>
      {available && <div className="flex flex-wrap gap-2 text-xs font-medium">
        {(md || html) && <button type="button" className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 hover:bg-muted"
          onClick={()=>setSource(!source)}>{source ? <Eye size={15}/> : <Code2 size={15}/>} {source ? "Preview" : "Source"}</button>}
        <button type="button" className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 hover:bg-muted"
          onClick={()=>saveFile(file)}><Download size={15}/> Download file</button>
      </div>}
    </div>
    {file.criterion && <details className="rounded-lg bg-muted/60 px-3 py-2 text-sm" open={!available}>
      <summary className="cursor-pointer font-medium">Review criteria{file.reviews?.length ? " and feedback (" + file.reviews.length + ")" : ""}</summary>
      <p className="mt-2">{file.criterion}</p>
      {file.reviews?.map(r=><p className="mt-2 wrap-anywhere" key={r.reviewer}>
        <strong>{r.reviewer} · {r.verdict === "approve" ? "Approved" : "Requested changes"}</strong> {r.evidence}
      </p>)}
    </details>}
    {!available ? <p className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">
      {file.state === "missing" ? "No submission was recorded for this file."
        : "The workspace copy could not be verified or exceeds the preview limit. It is excluded from the download."}
    </p> : !source && html ? <HtmlPreview name={file.path} text={file.text!} onSelect={onSelect}/>
    : !source && md ? <article className="max-h-[72vh] overflow-auto rounded-xl border bg-background px-5 py-5 text-[15px] leading-7 wrap-anywhere sm:px-9 sm:py-8">
      <div className="mx-auto max-w-[68ch] space-y-4 [&_h1]:text-2xl [&_h1]:font-semibold [&_h1]:tracking-tight [&_h2]:mt-6 [&_h2]:text-lg [&_h2]:font-semibold [&_h3]:font-semibold [&_ul]:list-disc [&_ol]:list-decimal [&_ul]:pl-5 [&_ol]:pl-5 [&_blockquote]:border-l-2 [&_blockquote]:pl-4 [&_pre]:overflow-auto [&_pre]:bg-muted [&_pre]:p-2 [&_a]:underline">
        <Markdown skipHtml components={{img: ({alt})=> <span>{alt}</span>,
          a: ({href, children})=>href && /^https?:\/\//i.test(href)
            ? <a href={href} rel="noopener noreferrer" target="_blank">{children}</a> : <span>{children}</span>}}>
          {file.text}
        </Markdown>
      </div>
    </article>
    : <pre className="max-h-[72vh] overflow-auto rounded-xl border bg-muted/40 p-4 text-xs leading-5 whitespace-pre-wrap wrap-anywhere">{file.text}</pre>}
  </div>;
}

export function RunOutputs({run, live, observation}: {
  run: RunRecord; live: boolean; observation: TeamworkObservation | null;
}) {
  const [result, setResult] = useState<OutputSet | null>(null);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [chosen, setChosen] = useState<string | null>(null);
  useEffect(()=>{
    const controller = new AbortController();
    let timer: number | undefined;
    async function load() {
      try {
        const data = await fetchOutputs(run.id, controller.signal);
        if (controller.signal.aborted) return;
        setResult(data);
        setError(false);
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally {
        if (live && !controller.signal.aborted) timer = window.setTimeout(load, 5000);
      }
    }
    void load();
    return ()=>{ controller.abort(); window.clearTimeout(timer); };
  },[run.id,live,retry]);
  useEffect(()=>{
    if (window.location.hash === "#artifacts") document.getElementById("artifacts")?.scrollIntoView();
  },[]);
  const files = result?.files ?? [];
  const saved = files.filter(f=>f.text != null);
  const approved = files.filter(f=>f.state === "approved").length;
  const missing = files.filter(f=>f.state === "missing").length;
  const specialist = observation && (observation.presentation?.slides.length || observation.deck_html ||
    observation.view_html || observation.pixel_panels?.length || observation.lunchbox_concepts?.length ||
    observation.policies || observation.regression_models);
  const overview = observation !== null && (!!specialist || (!saved.length && !!observation.deck_markdown) ||
    (!saved.length && !!observation.studio_files && Object.keys(observation.studio_files).length > 0));
  const selected = chosen === "" && overview ? undefined : files.find(f=>f.path === chosen)
    ?? (overview ? undefined : saved[0] ?? files[0]);
  const status = live ? "In progress" : error ? "Check files" : !result ? "Loading"
    : result.accepted && run.status === "completed" ? "Peer accepted"
    : !saved.length && !overview ? "No submissions" : run.status === "completed" && !observation?.acceptance
      ? "Run complete" : "Drafts";
  const option = "flex min-w-0 flex-col gap-1 rounded-lg border border-transparent px-2 py-2 text-left text-sm wrap-anywhere hover:bg-muted aria-pressed:border-teal-700/30 aria-pressed:bg-teal-50 sm:px-3 sm:py-2.5 dark:aria-pressed:bg-teal-950";
  return <section id="artifacts" aria-label="Run outputs" className="min-w-0 scroll-mt-28 rounded-xl border bg-card shadow-sm">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-heading text-xl font-semibold tracking-tight">Outputs</h2>
          <span className="rounded-md bg-muted px-2 py-1 text-xs font-medium">{status}</span>
        </div>
        {result && <p className="mt-1 text-sm text-muted-foreground" role="status">
          {saved.length} downloadable {saved.length === 1 ? "file" : "files"}
          {approved > 0 && " · " + approved + " approved"}
          {missing > 0 && " · " + missing + " missing"}
          {result.omitted > 0 && " · " + result.omitted + " beyond the file limit"}
          {observation?.identity_changed && " · Workspace differs from the recorded run"}
        </p>}
      </div>
      {!!saved.length && result && <a download className="inline-flex items-center gap-2 rounded-lg bg-teal-800 px-3 py-2 text-sm font-medium text-white hover:bg-teal-900"
        href={"/engine/runs/"+encodeURIComponent(run.id)+"/outputs?archive="+result.snapshot}>
        <Download size={16}/> Download ZIP ({saved.length})
      </a>}
    </div>
    {error && <p role="alert" className="px-4 pt-3 text-sm">Couldn’t refresh shared files. <button type="button" className="underline" onClick={()=>setRetry(retry+1)}>Retry</button></p>}
    <div className="grid min-w-0 gap-4 p-3 sm:p-5">
      {(overview || files.length > 0) && <div role="group" aria-label="Choose an output" className="grid max-h-52 min-w-0 grid-cols-2 gap-1 overflow-y-auto pb-1 sm:flex sm:flex-wrap">
        {overview && <button type="button" aria-pressed={!selected} className={option} onClick={()=>setChosen("")}>
          <span className="flex items-center gap-2 font-medium"><LayoutGrid size={15}/> Run preview</span>
          <span className="text-xs text-muted-foreground">Recorded result</span>
        </button>}
        {files.map(f=><button type="button" key={f.path} aria-pressed={selected?.path===f.path}
          className={option} onClick={()=>setChosen(f.path)}>
          <span className="flex items-center gap-2 font-medium"><FileText className="shrink-0" size={15}/>{f.path}</span>
          <FileState state={f.state}/>
        </button>)}
      </div>}
      {selected ? <DocumentView key={selected.path} file={selected}
        onSelect={path=>{if(saved.some(f=>f.path===path)) setChosen(path);}}/>
      : overview && observation ? <TeamPreview observation={observation}/>
      : <p className="text-sm text-muted-foreground">{!result ? error ? "Preview unavailable." : "Loading shared files…"
        : live ? "Waiting for the first shared submission. This view refreshes automatically."
        : observation?.deliverable?.detail || "No shared output was recorded."}</p>}
    </div>
  </section>;
}
