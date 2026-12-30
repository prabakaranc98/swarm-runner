"use client";

import { useState } from "react";

const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'";

export function StudioView({files}: {files: Record<string,string>}) {
  const [chosen, setChosen] = useState("");
  const names = Object.keys(files);
  const active = names.includes(chosen) ? chosen : names[0];
  if (!active) return <p className="text-sm">Waiting for the first shared studio file.</p>;
  const html = active.endsWith(".html");
  const prefix = `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}">`;
  return <section className="grid min-w-0 gap-3">
    <div className="flex flex-wrap gap-2">{names.map(path => <button key={path} type="button"
      aria-pressed={active === path} onClick={() => setChosen(path)}
      className="rounded-md border px-3 py-1.5 text-sm aria-pressed:bg-teal-800 aria-pressed:text-white">{path}</button>)}</div>
    {html && <iframe key={active} title={active} sandbox="allow-scripts" referrerPolicy="no-referrer"
      className="h-[42rem] w-full rounded-xl border bg-white" srcDoc={prefix + files[active]} />}
    <details open={!html} className="rounded-lg border p-3 text-sm">
      <summary className="cursor-pointer font-medium">{active} · submitted source</summary>
      <pre className="mt-3 max-h-[38rem] overflow-auto whitespace-pre-wrap break-words text-xs leading-5">{files[active]}</pre>
    </details>
  </section>;
}
