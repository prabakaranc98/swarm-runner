"use client";

import { useEffect, useRef, useState } from "react";

const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'";

export function StudioView({files}: {files: Record<string,string>}) {
  const [chosen, setChosen] = useState("");
  const names = Object.keys(files);
  const active = names.includes(chosen) ? chosen : names[0];
  if (!active) return <p className="text-sm">Waiting for the first shared studio file.</p>;
  const html = active.endsWith(".html");
  return <section className="grid min-w-0 gap-3">
    <div className="flex flex-wrap gap-2">{names.map(path => <button key={path} type="button"
      aria-pressed={active === path} onClick={() => setChosen(path)}
      className="rounded-md border px-3 py-1.5 text-sm aria-pressed:bg-teal-800 aria-pressed:text-white">{path}</button>)}</div>
    {html && <HtmlPreview name={active} text={files[active]} onSelect={path=>{if(names.includes(path)) setChosen(path);}} />}
    <details open={!html} className="rounded-lg border p-3 text-sm">
      <summary className="cursor-pointer font-medium">{active} · submitted source</summary>
      <pre className="mt-3 max-h-[38rem] overflow-auto whitespace-pre-wrap break-words text-xs leading-5">{files[active]}</pre>
    </details>
  </section>;
}

// The opaque iframe may only request that the parent select another known output.
export function HtmlPreview({ name, text, onSelect }: { name: string; text: string; onSelect: (path: string)=>void }) {
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    function select(event: MessageEvent) {
      if (event.source !== frame.current?.contentWindow || event.origin !== "null" ||
          typeof event.data?.outputPath !== "string") return;
      const base = new URL(name, "https://outputs.invalid/");
      if (!URL.canParse(event.data.outputPath, base)) return;
      const target = new URL(event.data.outputPath, base);
      if (target.origin === "https://outputs.invalid") onSelect(target.pathname.slice(1));
    }
    window.addEventListener("message", select);
    return () => window.removeEventListener("message", select);
  }, [name, onSelect]);
  const prefix = `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}">`;
  const navigate = `<script>document.addEventListener("click", e => {
    const href = e.target.closest("a[href]")?.getAttribute("href");
    if (!href || href.startsWith("#")) return;
    e.preventDefault();
    parent.postMessage({outputPath: href}, "*");
  }, true)</script>`;
  return <iframe ref={frame} key={name} title={name} sandbox="allow-scripts" referrerPolicy="no-referrer"
    className="h-[min(72vh,48rem)] min-h-96 w-full rounded-lg border bg-white" srcDoc={prefix + navigate + text} />;
}
