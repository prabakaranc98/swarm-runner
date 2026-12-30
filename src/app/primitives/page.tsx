import Link from "next/link";
import { Suspense } from "react";
import { LabHeader } from "@/components/lab/lab-header";
import { fetchExperiments } from "@/lib/lab-api";

const groups = [
  ["Research", "web_search · firecrawl_search · source_reference · context_read", "Search parsing and briefing fallback, pinned source receipts, document access by recipient and page."],
  ["Workspace", "fs_list · fs_read · fs_write · publish · claim", "Private and shared scope, path containment, stale versions, conflicting claims and expired claims."],
  ["Memory", "memory_read · memory_write · private SQLite store", "Journal updates, bounded recall and reopening an agent’s checkpoint."],
  ["Execution", "bash · python", "Live private checks run with a read-only macOS sandbox. No shell chaining or network access."],
  ["Artifacts", "marp_render · view_render · inspect_artifact · review_artifact · peer_check", "Rendered output, current file identity and missing draft evidence."],
  ["Domain checks", "check_packout · check_lunchbox_concepts · validate_planner", "Compartment fit, three different opening mechanisms and an interactive planner schema."],
  ["Communication", "say · meet · handoff · handoff_ack · inbox_read · pass", "Neighbor visibility, exact recipients, multiple inbox updates and a chance to resume work after speaking."],
  ["Delegation", "work_list · work_update · work_wait", "Post, suggest a peer, claim, release and complete with a published file. Waiting requires independent scheduling."],
  ["Decision", "cast_vote", "One valid ballot per agent, abstention, revision checks, ties and an absolute majority of the electorate."],
  ["Audit and improvement", "audit_strategy · propose_skill", "Measure training cost, test a selected rule on held-out jobs, or propose a versioned procedure for later review."],
  ["Extensions", "skill_read · mcp.<server>.<tool>", "Versioned skill access and per-agent grants. A local MCP fixture tests missing, changed and authorized input. External services require host configuration."],
];

async function Inventory() {
  const catalog = await fetchExperiments().catch(() => null);
  if (!catalog) return <p>Start the engine for the installed inventory.</p>;
  return <div className="divide-y">{catalog.experiments.filter(study => study.runner === "teamwork").map(study =>
    <details className="py-3" key={study.id}>
      <summary className="cursor-pointer text-sm font-semibold">{study.name} <span className="ml-2 font-normal text-muted-foreground">{study.tools?.length} tools · {study.skills?.length} skills</span></summary>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {study.skills?.map(skill => <div key={skill.name} className="rounded-lg bg-teal-50 p-3 text-sm"><b>Skill · {skill.name} v{skill.version}</b><p>{skill.description}</p></div>)}
        {study.tools?.map(tool => <div key={tool.name} className="rounded-lg bg-muted p-3 text-sm">
          <code>{tool.name}</code> · {tool.scope} · {tool.effect.replaceAll("_", " ")} · {tool.default_enabled ? "default" : "opt-in"}
          {tool.description && <p className="mt-1 text-xs">{tool.description}</p>}</div>)}
      </div>
      <Link className="mt-3 inline-block text-sm font-medium text-teal-800 hover:underline" href={`/configure?study=${study.id}`}>Configure individual grants ↗</Link>
    </details>)}</div>;
}

export default function Primitives() {
  return <>
    <LabHeader/>
    <main className="mx-auto grid w-full max-w-6xl gap-5 px-4 py-8 sm:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">Primitives and plugins</h1>
      <p className="max-w-3xl text-sm leading-6 text-muted-foreground">A study makes tools available. Each agent gets its own permissions, skills, goal and working preferences. The harness records the results. The swarm routes messages and schedules work.</p>
      <div className="grid gap-3 md:grid-cols-2">{groups.map(([name, tools, test]) =>
        <article key={name} className="rounded-xl border p-4">
          <h2 className="font-semibold">{name}</h2><p className="mt-1 font-mono text-xs leading-5 text-teal-800">{tools}</p>
          <p className="mt-2 text-sm text-muted-foreground">{test}</p>
        </article>)}</div>
      <h2 className="mt-4 text-xl font-semibold">Installed by study</h2>
      <p className="text-sm text-muted-foreground">Run documents enable context_read. The catalog lists work_wait for eligible independent runs. Open a study to choose which tools each agent can call.</p>
      <Suspense fallback={<p>Reading the registry…</p>}><Inventory /></Suspense>
    </main>
  </>;
}
