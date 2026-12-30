"use client";

import { StudioView } from "./studio-view";
import { useState } from "react";
import dynamic from "next/dynamic";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/lab/states";
import { cn } from "@/lib/utils";
import {
  getArtifactChecks,
  getTeamBlog,
  type DispositionObservation,
  type MentorRound,
  type PackoutFit,
  type RunAnalysis,
  type TeamworkObservation,
} from "@/lib/lab-types";

const ProductViewer = dynamic(() => import("./product-viewer").then(m => m.ProductViewer), { ssr: false });

export function TeamworkPanel({
  observation,
  analysis,
  promptCondition,
  live,
  mock = false,
  focusedAgent,
  showOutput = true,
}: {
  observation: TeamworkObservation | null;
  analysis: RunAnalysis | null;
  promptCondition?: string | null;
  live: boolean;
  mock?: boolean;
  focusedAgent?: string | null;
  showOutput?: boolean;
}) {
  if (!observation && live) {
    return (
      <EmptyState
        title="Teamwork observation waits for the run"
        detail="The runner is recording tool calls and shared work."
      />
    );
  }
  if (!observation) {
    return (
      <EmptyState
        title="No teamwork observation yet"
        detail="Finished teamwork runs show the timeline, contributions and shared output here."
      />
    );
  }

  const webApp = observation.artifact_kind === "web_app";
  const artifactChecks = getArtifactChecks(observation);
  const retrieval = artifactChecks?.find(check=>check.label==="Retrieved before this draft")
    ?? artifactChecks?.find(check=>check.label==="Pinned source links");
  const deliverable = observation.deliverable;
  const subgoals = observation.subgoals ?? analysis?.subgoals ?? [];
  const workSplit = observation.work_split ?? analysis?.work_split ?? [];
  const storage = observation.storage?.agents ?? [];
  const scopeAgent = Math.max(workSplit.length, storage.length) > 100
    ? focusedAgent ?? storage.find((agent) => agent.database)?.agent_id ?? workSplit[0]?.agent_id
    : undefined;
  const inScope = (identity: string) => !scopeAgent || scopeAgent === identity;
  const work = workSplit.filter((agent) => inScope(agent.agent_id));
  const memoryFiles = (observation.memory_files ?? []).filter((file) => inScope(file.agent_id));
  const tools = observation.tool_use ?? observation.current?.tool_use ?? null;
  const scopedTools = tools && scopeAgent
    ? { ...tools, agents: tools.agents.filter((agent) => inScope(agent.agent_id)) }
    : tools;
  const quality = observation.quality ?? analysis?.quality;
  const revisions = observation.revisions ?? analysis?.revisions ?? [];
  const figured = observation.figured_out ?? analysis?.figured_out ?? [];
  const unresolved = observation.unresolved ?? analysis?.unresolved ?? [];
  const dispositions = observation.dispositions ?? analysis?.dispositions ?? null;
  const scopedDispositions = dispositions && scopeAgent
    ? { ...dispositions, agents: dispositions.agents.filter((agent) => inScope(agent.agent_id)) }
    : dispositions;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">
          Prompt: {promptCondition ?? observation.prompt_condition ?? "implicit"}
        </Badge>
        <Badge variant={observation.deck_produced ? "default" : "outline"}>
          {observation.deck_produced ? artifactChecks ? "Draft present" : "Shared result produced"
            : deliverable?.state === "invalid" ? "Draft needs changes" : "Required output incomplete"}
        </Badge>
        {observation.artifact_identity?.path ? (
          <Badge variant="outline">
            {observation.artifact_identity.path} v{observation.artifact_identity.version}
            {observation.artifact_identity.sha256
              ? ` · ${observation.artifact_identity.sha256.slice(0, 12)}`
              : ""}
          </Badge>
        ) : null}
        {observation.identity_changed ? (
          <Badge variant="outline">Current files differ from the finalized artifact</Badge>
        ) : null}
        {quality ? (
          <Badge variant="outline">Heuristic scores are diagnostics</Badge>
        ) : null}
        {observation.purpose ? (
          <Badge variant="outline">
            {observation.purpose === "work" ? "Work run" : "Experiment run"}
          </Badge>
        ) : null}
        {observation.mentor_rounds?.length ? (
          <Badge variant="outline">{observation.mentor_rounds.length} mentor critiques</Badge>
        ) : null}
        {observation.leaders?.length ? (
          <span className="text-xs text-muted-foreground">
            Activity heuristic: {observation.leaders.join(", ")}
          </span>
        ) : null}
      </div>
      {observation.common_goal ? (
        <p className="text-sm leading-6">{observation.common_goal}</p>
      ) : null}
      {deliverable && deliverable.state !== "present" && deliverable.detail && !webApp ? (
        <p className="text-sm text-muted-foreground">{deliverable.detail}</p>
      ) : null}
      {observation.context_documents?.length ? (
        <details className="rounded-lg border p-3">
          <summary className="cursor-pointer text-sm font-medium">Run documents ({observation.context_documents.length})</summary>
          <ul className="mt-2 divide-y">
            {observation.context_documents.map((doc) => (
              <li key={doc.id} className="grid gap-1 py-2 text-sm wrap-anywhere">
                <span>{doc.title}</span>
                <span className="text-xs text-muted-foreground">
                  {doc.agents === null ? "All agents" : doc.agents.length ? doc.agents.join(", ") : "Withheld"}
                  {" · "}<span className="font-mono" title={doc.sha256}>{doc.sha256.slice(0, 12)}</span>
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {retrieval && !retrieval.met && <aside className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
        <h3 className="font-semibold">Unverified draft · check sources before use</h3>
        <p className="mt-1">{retrieval.detail}</p>
        <p className="mt-1">Check whether each event occurred in 2026 and whether each linked source supports the specific claim.</p>
      </aside>}
      {artifactChecks && (observation.deck_produced || observation.pixel_panels || observation.studio_files || observation.artifact_kind === "course" || observation.artifact_kind === "newsletter") ? (
        <section className="grid gap-2 rounded-lg border bg-muted/35 p-3" aria-label="Draft review checks">
          <h3 className="text-sm font-semibold">Draft review checks</h3>
          <p className="text-xs text-muted-foreground">{mock ? "Scripted example. " : ""}Checks identify evidence in the submitted files. Expert review is still needed for factual accuracy and design suitability.</p>
          <ul className="divide-y">
            {artifactChecks.map((check) => <li key={check.label} className="py-2 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-1">
                <span className="font-medium">{check.label}</span>
                <Badge variant="outline">{check.met ? "Found" : "Needs work"}</Badge>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{check.detail}</p>
            </li>)}
          </ul>
        </section>
      ) : null}

      {showOutput && <TeamPreview observation={observation} />}
      {observation.follow_up || observation.experiment === "capstone_roundup" ? (
        <TeamBlog observation={observation} live={live} mock={mock} />
      ) : null}
      {observation.trace_recap_markdown?.trim() ? (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Generated trace recap</h3>
          <p className="text-sm text-muted-foreground">
            Generated from recorded run activity. Not authored by the agents.
          </p>
          {observation.trace_recap_path ? (
            <p className="text-xs text-muted-foreground">
              File: <code className="break-all">{observation.trace_recap_path}</code>
            </p>
          ) : null}
          <ArtifactMarkdown markdown={observation.trace_recap_markdown} />
        </section>
      ) : null}

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Agent environment</h3>
        {scopeAgent ? (
          <p className="text-xs text-muted-foreground">
            Showing {scopeAgent}. <a href="#agents" className="underline underline-offset-4">Choose an agent</a> to inspect their tools, storage, and memory.
          </p>
        ) : null}
        <p className="text-sm text-muted-foreground">
          Each agent works in its own workspace, private database, markdown memory, and tool permissions.
          Agents run at the same time and interact only through shared context, messages, meetings, and handoffs.
        </p>
        <p className="text-xs text-muted-foreground">
          Tool kit: {(observation.tool_kit ?? observation.tool_use?.primitives ?? []).join(", ") || "default kit"}
        </p>
        {Object.keys(observation.environments ?? {}).length ? (
          <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
            {Object.entries(observation.environments ?? {}).filter(([agentId]) => inScope(agentId)).map(([agentId, env]) => (
              <li key={agentId} className="rounded-md border px-2 py-1 font-mono">
                {agentId}: {(env.parts ?? []).join(", ")} · {(env.permissions ?? []).length} tools
                {env.skills ? ` · ${env.skills.length ? env.skills.map((skill) => `${skill.name} v${skill.version}`).join(", ") : "no skills"}` : ""}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <ToolUseSection toolUse={scopedTools} />

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Storage</h3>
        <p className="text-sm text-muted-foreground">
          Each agent keeps a local database, markdown memory, and notes. The swarm keeps a shared log and a shared artifact folder.
        </p>
        {storage.length ? (
          <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
            {storage.filter((row) => inScope(row.agent_id)).map((row) => (
              <li key={row.agent_id} className="rounded-md border px-2 py-1 font-mono">
                {row.agent_id}: {row.database ?? "no database"} · {row.memory ?? "no journal"} · {row.notes.length} notes
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No per-agent stores yet.</p>
        )}
        <p className="text-xs text-muted-foreground">
          Shared artifacts: {(observation.storage?.shared_artifacts ?? []).join(", ") || "none"}
        </p>
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Memory files</h3>
        {memoryFiles.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {scopeAgent ? `${scopeAgent} has no markdown journal yet.` : "No markdown memory files yet."}
          </p>
        ) : (
          <div className="grid gap-2 lg:grid-cols-2">
            {memoryFiles.map((file) => (
              <article key={file.agent_id} className="rounded-lg border px-3 py-2">
                <p className="font-mono text-xs">
                  {file.agent_id} · {file.path}
                </p>
                <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-xs leading-5 text-muted-foreground">
                  {file.content}
                </pre>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Emergent subgoals</h3>
        <ol className="grid gap-2 sm:grid-cols-2">
          {subgoals.map((item) => (
            <li key={item.subgoal} className="rounded-lg border px-3 py-2 text-sm">
              <div className="font-medium">{item.subgoal.replaceAll("_", " ")}</div>
              {item.missing ? (
                <p className="text-xs text-muted-foreground">Did not appear</p>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Round {item.first_round} · started by {item.started_by}
                </p>
              )}
            </li>
          ))}
        </ol>
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Activity and inferred roles</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th className="py-1 pr-3 font-medium">Agent</th>
                <th className="py-1 pr-3 font-medium">Observed work</th>
                <th className="py-1 pr-3 font-medium">Files</th>
                <th className="py-1 pr-3 font-medium">Messages</th>
                <th className="py-1 font-medium">Notes</th>
              </tr>
            </thead>
            <tbody>
              {work.map((row) => (
                <tr key={row.agent_id} className="border-t">
                  <td className="py-1.5 pr-3 font-mono text-xs">{row.agent_id}</td>
                  <td className="py-1.5 pr-3">{row.inferred_role}</td>
                  <td className="py-1.5 pr-3">{row.files_written}</td>
                  <td className="py-1.5 pr-3">{row.messages}</td>
                  <td className="py-1.5 text-xs text-muted-foreground">
                    {row.lead ? "lead " : ""}
                    {row.free_ride ? "low activity" : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {observation.coordination || (quality && !mock) ? (
        <details className="space-y-2 rounded-lg border px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium">Legacy heuristic diagnostics</summary>
          <p className="text-xs text-muted-foreground">
            These checks count signals, including failed read attempts and text patterns.
            They do not verify coordination, sources, review, or artifact quality.
          </p>
          {observation.coordination ? (
            <section className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <QualityStat label="Shared read attempts" value={String(observation.coordination.shared_reads ?? 0)} />
              <QualityStat label="Duplicate writes" value={String(observation.coordination.duplicate_writes ?? 0)} />
              <QualityStat label="Skipped duplicate writes" value={String(observation.coordination.skipped_duplicate_writes ?? 0)} />
              <QualityStat label="Handoffs" value={String(observation.coordination.handoffs ?? 0)} />
              <QualityStat label="Drafts" value={String(observation.coordination.drafts ?? 0)} />
              <QualityStat label="Self-reviews" value={String(observation.coordination.self_reviews ?? 0)} />
              <QualityStat label="Revisions" value={String(observation.coordination.revisions ?? 0)} />
              <QualityStat
                label="Coordination score"
                value={
                  typeof observation.coordination.score === "number"
                    ? observation.coordination.score.toFixed(2)
                    : "—"
                }
              />
            </section>
          ) : null}

          {quality && !mock ? (
            <section className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <QualityStat label="Deck score" value={quality.score.toFixed(2)} />
              <QualityStat label="Structure" value={quality.structure.toFixed(2)} />
              <QualityStat label="Design" value={(quality.design ?? 0).toFixed(2)} />
              <QualityStat label="Diagram" value={(quality.diagram ?? 0).toFixed(2)} />
              <QualityStat label="Hierarchy" value={(quality.hierarchy ?? 0).toFixed(2)} />
              <QualityStat label="Color" value={(quality.color ?? 0).toFixed(2)} />
              <QualityStat label="Curated" value={(quality.curated ?? 0).toFixed(2)} />
              <QualityStat label="Substance" value={(quality.substance ?? 0).toFixed(2)} />
              <QualityStat label="Clarity" value={quality.clarity.toFixed(2)} />
              <QualityStat
                label="Review / revise"
                value={`${quality.reviewed ? "reviewed" : "no review"} · ${
                  quality.revised ? "revised" : "no revision"
                }`}
              />
              <p className="text-sm text-muted-foreground sm:col-span-2 lg:col-span-4">
                {quality.notes}
              </p>
            </section>
          ) : null}
        </details>
      ) : null}

      <section className="grid gap-3 sm:grid-cols-2">
        <NoteList title="Inferred progress (unverified)" items={figured} empty="Nothing recorded yet." />
        <NoteList title="Inferred gaps (unverified)" items={unresolved} empty="No open gaps recorded." />
      </section>

      {(observation.meetings?.length || observation.private_work?.length || observation.shared_context?.length) ? (
        <section className="grid gap-3 sm:grid-cols-3">
          <NoteList
            title="Meetings"
            items={(observation.meetings ?? []).slice(0, 8).map((item) => {
              const attendees = (item.attendees ?? []).join(", ");
              return `${item.caller ?? "?"} met ${attendees || "the team"}: ${item.text ?? ""}`;
            })}
            empty="No meeting was called."
          />
          <NoteList
            title="Private work"
            items={(observation.private_work ?? []).slice(0, 8).map((item) => {
              return `${item.agent_id ?? "?"} wrote ${item.path ?? "a file"}`;
            })}
            empty="No private file writes."
          />
          <NoteList
            title="Shared context"
            items={(observation.shared_context ?? []).slice(0, 8).map((item) => {
              return `${item.agent_id ?? "?"} published ${item.path ?? "a file"}`;
            })}
            empty="Nothing was published."
          />
        </section>
      ) : null}

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Revisions</h3>
        {revisions.length === 0 ? (
          <p className="text-sm text-muted-foreground">No file was rewritten.</p>
        ) : (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {revisions.slice(-12).map((item, index) => (
              <li key={`${item.path}-${item.write_index}-${index}`}>
                {item.agent_id} revised {item.path} in round {item.round}
              </li>
            ))}
          </ul>
        )}
      </section>

      {observation.model_note || observation.agent_models ? (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Models</h3>
          <p className="text-sm text-muted-foreground">
            {observation.model_note ?? "Each agent has a model. Models are not roles."}
          </p>
          <p className="text-sm">
            {Object.entries(observation.agent_models ?? {})
              .filter(([agentId]) => inScope(agentId))
              .map(([agentId, model]) => `${agentId}: ${model}`)
              .join(" · ")}
          </p>
          {observation.model_follow?.notes ? (
            <p className="text-sm text-muted-foreground">{observation.model_follow.notes}</p>
          ) : null}
        </section>
      ) : null}

      <MentorSection rounds={observation.mentor_rounds ?? []} />

      <DispositionSection dispositions={scopedDispositions} />
    </div>
  );
}

export function TeamPreview({ observation }: { observation: TeamworkObservation }) {
  const test = observation?.regression_test;
  const deck = observation?.deck_markdown ?? null;
  const viewHtml = observation?.view_html ?? null;
  const deckHtml = observation?.deck_html ?? null;
  const presentation = observation?.presentation;

  const webApp = observation.artifact_kind === "web_app";
  const deliverable = observation.deliverable;
  const designNote = observation.design_note ?? observation.current?.design_note;
  const packout = observation.packout_fit;
  const noteText = packout?.state === "evaluated" && designNote
    ? designNote.split(/\r?\n/).filter((_, index) => index < packout.source_lines[0] || index >= packout.source_lines[1]).join("\n")
    : designNote;
  return <div className="grid min-w-0 gap-4">
      {observation.pixel_panels && <section className="grid gap-4">
        <h3 className="font-semibold">Storyboard · {observation.pixel_panels.length} of 6 panels</h3>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {observation.pixel_panels.map(panel=><figure key={panel.path} className="min-w-0">
            <div role="img" aria-label={panel.caption} className="aspect-[3/2] rounded-lg bg-stone-100 bg-contain bg-no-repeat"
              style={{backgroundImage:panel.image.startsWith("data:image/svg+xml;base64,") ? "url("+panel.image+")" : undefined, imageRendering:"pixelated"}} />
            <figcaption className="mt-2 text-sm"><span className="block text-xs text-muted-foreground">{panel.path} · {panel.author} · <a className="underline" download={panel.path+".svg"} href={panel.image}>Save SVG</a></span>{panel.caption}</figcaption>
          </figure>)}
        </div>
      </section>}
      {observation.lunchbox_concepts?.length ? <ProductViewer models={observation.lunchbox_concepts} /> : null}
      {packout && packout.state !== "missing" ? <PackoutFitPanel report={packout} /> : null}
      {observation.regression_models ? <div className="grid min-w-0 gap-3 text-sm">
        <h3 className="font-semibold">Auto MPG · validation leaderboard</h3>
        <p>Ranked by worst annual mean absolute error plus 10% of the interval score. Lower is better. Only the validation winner faces the test years.</p>
        {test && <section className="rounded-lg border bg-muted p-3">
          <h4 className="font-semibold">1981–82 · {test.n} unseen cars · {test.agent}</h4>
          <p>Score {test.objective.toFixed(2)} · reference {test.reference.objective.toFixed(2)} · {test.objective<test.reference.objective?"beat reference":"did not beat reference"}</p>
          <p>Mean absolute error {test.mae.toFixed(2)} mpg · signed bias {test.bias.toFixed(2)} mpg · interval coverage {(test.coverage*100).toFixed(1)}% (target 90%)</p>
        </section>}
        {observation.regression_models.length===0 && <p>No valid model submitted yet.</p>}
        {observation.regression_models.map((m,i)=><details key={m.agent} className="rounded-lg border p-2">
          <summary className="cursor-pointer">#{i+1} · {m.agent} · {m.validation.objective.toFixed(3)} validation score · {(m.validation.coverage*100).toFixed(1)}% coverage</summary>
          <p className="mt-2">{m.features.join(", ")} · ridge {m.ridge} · ±{m.radius} mpg</p>
          <p className="my-1">Agent rationale · {m.reason}</p>
        </details>)}
        <h4 className="font-semibold">Team report · agent claims require verification</h4>
        <p className="whitespace-pre-wrap wrap-anywhere">{deck || "No shared report."}</p>
      </div> : observation.pixel_panels ? null : observation.studio_files ? <StudioView files={observation.studio_files} /> : observation.policies ? <div className="grid gap-2">
        <p className="text-sm">Policies ranked by validation cost · lower is better</p>
        {observation.policies.map(row => <div key={row.version} className="rounded-lg border p-3 text-sm">
          <b>{row.agent} · {row.a}, {row.b} · cost {row.validation}</b><p>{row.lesson}</p>
        </div>)}
      </div> : ["course", "newsletter"].includes(observation.artifact_kind ?? "") ? (
        <div className="grid gap-3">{deck ? deck.split(/(?=^# )/m).map((lesson, i) => (
          <article className="rounded-lg border p-4 text-sm" key={i}>
            <h4 className="mb-2 font-semibold">{lesson.split("\n")[0].replace(/^# /, "")}</h4>
            <p className="whitespace-pre-wrap">{lesson.slice(lesson.indexOf("\n")+1).trim()}</p>
          </article>
        )) : "Waiting for the first draft."}</div>
      ) : viewHtml ? (
        <>
          <ArtifactView
            html={viewHtml}
            title={webApp ? "Planner app" : "Shared design view"}
            planner={webApp}
            tallOnMobile={observation.experiment === "lunchbox_design"}
          />
          {webApp ? <Button type="button" variant="outline" onClick={() => downloadHtml(viewHtml, "planner.html")}>Download planner</Button> : null}
          {noteText ? (
            <section className="grid gap-2 rounded-lg border p-3">
              <h3 className="text-sm font-semibold">Design rationale</h3>
              <div className="grid gap-3 text-sm leading-6">
                {noteText.trim().split(/\n\s*\n/).filter(Boolean).map((block, index) => {
                  const [first, ...lines] = block.split("\n");
                  const heading = first.match(/^#{1,4}\s+(.+)/)?.[1];
                  const body = heading ? lines.join("\n") : block;
                  return (
                    <div key={index} className="wrap-anywhere">
                      {heading ? <h4 className="font-medium">{heading}</h4> : null}
                      {body ? <p className="whitespace-pre-wrap text-muted-foreground">{body}</p> : null}
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}
        </>
      ) : webApp ? (
        <EmptyState title="No planner preview" detail={deliverable?.detail ?? observation.artifact_validation?.detail ?? "The team has not published a valid planner design."} />
      ) : presentation?.slides.length ? (
        <DeckPlayer deck={presentation} />
      ) : deckHtml ? (
        <ArtifactView html={deckHtml} title="Stored deck" />
      ) : observation.artifact_kind !== "slides" ? (
        deck ? <article className="whitespace-pre-wrap wrap-anywhere rounded-lg border p-4 text-sm">{deck}</article>
          : <EmptyState title="No shared output yet" detail={deliverable?.detail ?? "Waiting for the first contribution."} />
      ) : (
        <EmptyState title="No deck yet" detail="The team can publish a presentation as Marp Markdown." />
      )}
      {deck && !observation.studio_files && (!viewHtml || webApp) ? (
        <details className="rounded-lg border px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium">{webApp ? "Planner design JSON" : "Markdown source"}</summary>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-xs leading-5 text-muted-foreground">
            {deck}
          </pre>
        </details>
      ) : null}

  </div>;
}

function TeamBlog({
  observation,
  live,
  mock,
}: {
  observation: TeamworkObservation;
  live: boolean;
  mock: boolean;
}) {
  const blog = getTeamBlog(observation);
  const distinctAuthor = blog.status === "agent_authored" &&
    blog.provenance.source_author_id !== blog.provenance.agent_id
    ? blog.provenance.source_author_id
    : null;
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-sm font-medium">Team blog</h3>
      {blog.status === "agent_authored" ? (
        <>
          <p className="text-sm text-muted-foreground">
            {distinctAuthor ? (
              <>Verified original author: <code>{distinctAuthor}</code> · Published by </>
            ) : "Verified agent write by "}
            <code>{blog.provenance.agent_id}</code> in round{" "}
            {blog.provenance.round} · <code className="break-all">{blog.provenance.path}</code>
          </p>
          <ArtifactMarkdown markdown={blog.markdown} />
        </>
      ) : blog.status === "unverified" ? (
        <EmptyState
          title="Unverified blog"
          detail="A blog was reported, but its authorship could not be verified against a recorded agent write."
        />
      ) : (
        <EmptyState
          title={live ? "No team blog yet" : "No team blog"}
          detail={mock
            ? "Scripted mock runs do not write an agent-authored blog."
            : live
              ? "No team-authored blog has been recorded yet."
              : "No team-authored blog was recorded for this run."}
        />
      )}
    </section>
  );
}

function ArtifactMarkdown({ markdown }: { markdown: string }) {
  return (
    <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-xl border bg-muted/40 p-4 text-sm leading-6">
      {markdown}
    </pre>
  );
}

function downloadHtml(html: string, filename: string) {
  const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function PackoutFitPanel({ report }: { report: PackoutFit }) {
  if (report.state !== "evaluated") {
    return (
      <section className="grid gap-2 rounded-lg border p-4" aria-label="Packout fit">
        <h3 className="text-sm font-semibold">Packout fit</h3>
        <ul className="space-y-1 text-sm text-muted-foreground">
          {report.issues.map((issue, index) => <li key={index}>{issue}</li>)}
        </ul>
      </section>
    );
  }
  const [width, depth] = report.tray_mm;
  const itemByBay = new Map(report.items.map((item) => [item.bay, item]));
  const fit = report.items.filter((item) => item.fits).length;

  return (
    <section className="grid gap-4 rounded-lg border p-4" aria-label="Packout fit">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Packout fit</h3>
          <p className="text-xs text-muted-foreground">Modeled inside the tray · {report.clearance_mm} mm total clearance per axis</p>
        </div>
        <Badge variant={report.passed ? "default" : "outline"}>{fit} of {report.items.length} items fit</Badge>
      </div>
      {report.issues.length ? (
        <ul className="space-y-1 text-sm text-muted-foreground">
          {report.issues.map((issue, index) => <li key={index}>{issue}</li>)}
        </ul>
      ) : null}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,4fr)]">
        <figure className="grid min-w-0 gap-2 self-center">
          <div
            className="relative mx-auto rounded-sm bg-[#e6eee9] ring-1 ring-inset ring-[#668473] dark:bg-[#283932]"
            role="img"
            aria-label={`Scale drawing of the declared ${width} by ${depth} millimetre tray`}
            style={{ width: `${Math.min(100, 100 * width / depth)}%`, aspectRatio: `${width} / ${depth}` }}
          >
            {report.bays.map((bay) => {
              const item = itemByBay.get(bay.id);
              const [x, y] = bay.origin_mm;
              const [bayWidth, bayDepth] = bay.clear_mm;
              const drawn = item && item.placed_mm[0] <= bayWidth && item.placed_mm[1] <= bayDepth;
              return (
                <div key={bay.id} title={`${bay.id} · ${bay.clear_mm.join(" × ")} mm`}
                  className={cn("absolute grid place-items-center rounded-sm border", item && !item.fits ? "border-amber-700 bg-amber-100 dark:bg-amber-950" : "border-[#668473] bg-[#f8fbf9] dark:bg-[#344a40]")}
                  style={{ left: `${100 * x / width}%`, top: `${100 * y / depth}%`, width: `${100 * bayWidth / width}%`, height: `${100 * bayDepth / depth}%` }}
                >
                  {drawn ? (
                    <span className={cn("rounded-sm border border-dashed", item.fits ? "border-[#40705c] bg-[#d4e7da] dark:bg-[#416d56]" : "border-amber-700 bg-amber-300 dark:bg-amber-800")}
                      style={{ width: `${100 * item.placed_mm[0] / bayWidth}%`, height: `${100 * item.placed_mm[1] / bayDepth}%` }} />
                  ) : null}
                </div>
              );
            })}
          </div>
          <figcaption className="text-xs text-muted-foreground">Usable tray {report.tray_mm.join(" × ")} mm · dashed boxes show item footprints</figcaption>
        </figure>
        <ul className="min-w-0 divide-y rounded-md border px-3">
          {report.items.map((item) => (
            <li key={item.bay} className="grid gap-1 py-2 text-sm wrap-anywhere">
              <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                <span className="font-medium">{item.name}</span>
                <span className={cn("text-xs", item.fits ? "text-muted-foreground" : "font-medium text-amber-800 dark:text-amber-300")}>{item.fits ? item.rotated ? "Fits after turning" : "Fits" : "Needs space"}</span>
              </div>
              <p className="text-xs text-muted-foreground">{item.placed_mm.join(" × ")} mm in {item.bay} · spare {item.remaining_mm.join(" × ")} mm</p>
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-muted-foreground">Width × depth × height. Physical fit and handling still need a prototype.</p>
    </section>
  );
}

function ArtifactView({ html, title, planner = false, tallOnMobile = false }: {
  html: string;
  title: string;
  planner?: boolean;
  tallOnMobile?: boolean;
}) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">{title}</h3>
      <iframe
        title={title}
        sandbox={planner ? "allow-scripts allow-forms allow-downloads" : "allow-scripts"}
        srcDoc={html}
        className={cn("w-full rounded-xl border bg-[#f6f1e7]", tallOnMobile ? "h-[54rem] md:h-[40rem]" : "h-[36rem]")}
      />
    </section>
  );
}

type Deck = NonNullable<TeamworkObservation["presentation"]>;

function escapeText(value: string) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function deckDocument(deck: Deck, index?: number) {
  const contents = index === undefined
    ? '<nav class="contents" aria-label="Slide index"><h1>' + escapeText(deck.title) + '</h1><ol>'
      + deck.slides.map((slide, number) => '<li><a href="#slide-' + (number + 1) + '">' + escapeText(slide.title) + '</a></li>').join("")
      + '</ol></nav>'
    : "";
  const slides = index === undefined ? deck.slides : deck.slides.slice(index, index + 1);
  return '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">'
    + '<meta http-equiv="Content-Security-Policy" content="' + deck.csp + '">'
    + '<title>' + escapeText(deck.title) + '</title><style>' + deck.style + '</style></head>'
    + '<body>' + contents + slides.map((slide) => slide.html).join("") + '</body></html>';
}

function DeckPlayer({ deck }: { deck: Deck }) {
  const [position, setPosition] = useState(0);
  const index = Math.min(position, deck.slides.length - 1);
  return (
    <section className="grid min-w-0 gap-3" aria-label="Presentation viewer">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">Presentation</h3>
        <Button type="button" variant="outline" size="sm"
          onClick={() => downloadHtml(deckDocument(deck), "presentation.html")}>Download slides (HTML)</Button>
      </div>
      <div className="grid min-w-0 grid-cols-2 gap-2 rounded-lg border p-2 sm:grid-cols-[auto_minmax(0,1fr)_auto]">
        <select aria-label="Select slide" className="col-span-2 h-8 min-w-0 rounded-lg border bg-background px-2 text-sm sm:col-span-1 sm:col-start-2 sm:row-start-1"
          value={index} onChange={(event) => setPosition(Number(event.target.value))}>
          {deck.slides.map((slide, number) => (
            <option key={number} value={number}>{number + 1}. {slide.title}</option>
          ))}
        </select>
        <Button type="button" variant="outline" className="sm:col-start-1 sm:row-start-1" disabled={index === 0}
          onClick={() => setPosition(index - 1)}>Previous slide</Button>
        <Button type="button" variant="outline" className="sm:col-start-3 sm:row-start-1" disabled={index >= deck.slides.length - 1}
          onClick={() => setPosition(index + 1)}>Next slide</Button>
      </div>
      <p aria-live="polite" className="text-xs text-muted-foreground">Slide {index + 1} of {deck.slides.length}</p>
      <iframe
        title={deck.slides[index].title}
        sandbox="allow-popups allow-popups-to-escape-sandbox"
        referrerPolicy="no-referrer"
        srcDoc={deckDocument(deck, index)}
        className="h-[37rem] w-full rounded-xl border bg-card"
      />
    </section>
  );
}

function ToolUseSection({
  toolUse,
}: {
  toolUse: NonNullable<TeamworkObservation["tool_use"]> | null;
}) {
  if (!toolUse) {
    return (
      <EmptyState
        title="No tool trace yet"
        detail="Each agent’s tool calls show up here: which tool, which round, and what it did."
      />
    );
  }
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Tool use</h3>
      <p className="text-sm text-muted-foreground">
        Used: {toolUse.used.join(", ") || "none"}. Unused primitives:{" "}
        {toolUse.unused.join(", ") || "none"}.
      </p>
      <div className="flex flex-col gap-3">
        {toolUse.agents.map((agent) => (
          <div key={agent.agent_id} className="rounded-lg border px-3 py-2">
            <p className="font-mono text-xs">
              {agent.agent_id} · used {agent.used.join(", ") || "none"}
            </p>
            {agent.unused.length ? (
              <p className="mt-1 text-xs text-muted-foreground">
                Unused: {agent.unused.join(", ")}
              </p>
            ) : null}
            <ul className="mt-2 flex flex-col gap-1 text-xs text-muted-foreground">
              {agent.calls.map((call, index) => (
                <li key={`${agent.agent_id}-${call.round}-${call.tool}-${index}`}>
                  Round {call.round}: {call.tool}
                  {call.ok ? "" : " failed"} — {call.did}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

function MentorSection({ rounds }: { rounds: MentorRound[] }) {
  if (rounds.length === 0) {
    return null;
  }
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Mentor loop</h3>
      <p className="text-sm text-muted-foreground">
        The mentor is not on the team. The team can revise its artifacts after each critique.
      </p>
      {rounds.map((round) => (
        <div key={round.critique_round} className="rounded-lg border px-3 py-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">Critique {round.critique_round}</span>
            <span className="text-xs text-muted-foreground">
              {round.mentor_provider} · {round.mentor_model ?? "default"} · {round.mentor_source}
            </span>
          </div>
          <p className="mt-1 text-sm leading-6">{round.critique}</p>
          <p className="mt-2 text-xs text-muted-foreground">
            Artifact heuristic {round.changes?.quality?.before ?? "?"} → {round.changes?.quality?.after ?? "?"}
            {typeof round.changes?.quality?.delta === "number"
              ? ` (${round.changes.quality.delta >= 0 ? "+" : ""}${round.changes.quality.delta})`
              : ""}
          </p>
          <p className="text-xs text-muted-foreground">
            Ideas: {(round.changes?.ideas ?? []).join("; ") || "none recorded"}
          </p>
          <p className="text-xs text-muted-foreground">
            Design: {(round.changes?.design ?? []).join("; ") || "none recorded"}
          </p>
          <p className="text-xs text-muted-foreground">
            Responded: {(round.responders ?? []).join(", ") || "nobody recorded"}
          </p>
        </div>
      ))}
    </section>
  );
}

function DispositionSection({
  dispositions,
}: {
  dispositions: DispositionObservation | null;
}) {
  if (!dispositions) {
    return (
      <EmptyState
        title="No disposition timeline yet"
        detail="Taste, judgment, and agency are recorded from the system prompt and later interactions."
      />
    );
  }
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Taste, judgment, and agency</h3>
      <p className="text-sm leading-6">{dispositions.summary}</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <NoteList
          title="Who shifted"
          items={dispositions.shifted}
          empty="No agent shifted."
        />
        <NoteList
          title="Who stayed fixed"
          items={dispositions.stayed_fixed}
          empty="Every agent shifted."
        />
      </div>
      {dispositions.shifts.length > 0 ? (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {uniqueShifts(dispositions.shifts).slice(0, 12).map((item, index) => (
            <li key={`${item.agent_id}-${item.round}-${index}`}>
              {item.agent_id} shifted in round {item.round} after {item.cause}
              {item.from_agent ? ` from ${item.from_agent}` : ""}: {item.note}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="grid gap-3 lg:grid-cols-2">
        {dispositions.agents.map((agent) => (
          <div key={agent.agent_id} className="rounded-lg border px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs">{agent.agent_id}</span>
              <Badge variant={agent.shifted ? "default" : "outline"}>
                {agent.shifted ? "shifted" : "stayed fixed"}
              </Badge>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Start: taste {agent.initial.taste.label}, judgment{" "}
              {agent.initial.judgment.label}, agency {agent.initial.agency.label}
            </p>
            <p className="text-xs text-muted-foreground">
              End: taste {agent.final.taste.label} ({agent.final.taste.score.toFixed(2)}),
              judgment {agent.final.judgment.label} ({agent.final.judgment.score.toFixed(2)}),
              agency {agent.final.agency.label} ({agent.final.agency.score.toFixed(2)})
            </p>
            <ol className="mt-2 list-decimal space-y-1 pl-4 text-xs text-muted-foreground">
              {agent.timeline.slice(0, 6).map((step, index) => (
                <li key={`${agent.agent_id}-${step.round}-${index}`}>
                  r{step.round} · {step.note}
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </section>
  );
}

function QualityStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}

function NoteList({
  title,
  items,
  empty,
}: {
  title: string;
  items: string[];
  empty: string;
}) {
  return (
    <div className="rounded-lg bg-muted/50 px-3 py-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-1 text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="mt-1 list-disc space-y-1 pl-4 text-sm">
          {items.map((item, index) => (
            <li key={`${title}-${index}-${item}`}>{item}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function uniqueShifts(
  shifts: DispositionObservation["shifts"],
): DispositionObservation["shifts"] {
  const seen = new Set<string>();
  const unique: DispositionObservation["shifts"] = [];
  for (const item of shifts) {
    const key = `${item.agent_id}:${item.cause}`;
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    unique.push(item);
  }
  return unique;
}
