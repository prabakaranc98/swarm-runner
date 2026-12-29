"use client";

import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/lab/states";
import {
  getTeamBlog,
  type DispositionObservation,
  type MentorRound,
  type RunAnalysis,
  type TeamworkObservation,
} from "@/lib/lab-types";

export function TeamworkPanel({
  observation,
  analysis,
  promptCondition,
  live,
  mock = false,
  trace = [],
}: {
  observation: TeamworkObservation | null;
  analysis: RunAnalysis | null;
  promptCondition?: string | null;
  live: boolean;
  mock?: boolean;
  trace?: { kind: string; payload: Record<string, unknown> }[];
}) {
  const deck = observation?.deck_markdown ?? null;
  const viewHtml = observation?.view_html ?? null;
  const deckHtml = observation?.deck_html ?? null;
  const slides = useMemo(
    () => (viewHtml || deckHtml ? [] : splitSlides(deck)),
    [deck, viewHtml, deckHtml],
  );
  const [slide, setSlide] = useState(0);
  const current = slides[Math.min(slide, Math.max(slides.length - 1, 0))] ?? "";

  if (!observation && live) {
    return (
      <EmptyState
        title="Teamwork observation waits for the run"
        detail="Tool calls, files, and the deck are recording now. Roles are not assigned in advance."
      />
    );
  }
  if (!observation) {
    return (
      <EmptyState
        title="No teamwork observation yet"
        detail="Finished teamwork runs store the subgoal timeline, work split, and deck here."
      />
    );
  }

  const subgoals = observation.subgoals ?? analysis?.subgoals ?? [];
  const work = observation.work_split ?? analysis?.work_split ?? [];
  const quality = observation.quality ?? analysis?.quality;
  const revisions = observation.revisions ?? analysis?.revisions ?? [];
  const figured = observation.figured_out ?? analysis?.figured_out ?? [];
  const unresolved = observation.unresolved ?? analysis?.unresolved ?? [];
  const dispositions = observation.dispositions ?? analysis?.dispositions ?? null;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">
          Prompt: {promptCondition ?? observation.prompt_condition ?? "implicit"}
        </Badge>
        <Badge variant={observation.deck_produced ? "default" : "outline"}>
          {observation.deck_produced ? "Shared result produced" : "No shared result yet"}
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
        {observation.quality_role === "diagnostic" || observation.quality ? (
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

      {viewHtml ? (
        <ArtifactView html={viewHtml} title="Shared design view" />
      ) : deckHtml ? (
        <ArtifactView html={deckHtml} title="Stored deck" />
      ) : (
        <Presentation
          slides={slides}
          slide={slide}
          onSlide={setSlide}
          current={current}
          deck={deck ?? ""}
        />
      )}
      {deck && !viewHtml ? (
        <details className="rounded-lg border px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium">Markdown source</summary>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-xs leading-5 text-muted-foreground">
            {deck}
          </pre>
        </details>
      ) : null}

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
        <p className="text-sm text-muted-foreground">
          Each agent works in its own workspace, private database, markdown memory, and tool permissions.
          Agents run at the same time and interact only through shared context, messages, meetings, and handoffs.
        </p>
        <p className="text-xs text-muted-foreground">
          Tool kit: {(observation.tool_kit ?? observation.tool_use?.primitives ?? []).join(", ") || "default kit"}
        </p>
        {Object.keys(observation.environments ?? {}).length ? (
          <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
            {Object.entries(observation.environments ?? {}).map(([agentId, env]) => (
              <li key={agentId} className="rounded-md border px-2 py-1 font-mono">
                {agentId}: {(env.parts ?? []).join(", ")} · {(env.permissions ?? []).length} tools
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <ToolUseSection toolUse={observation.tool_use ?? toolUseFromTrace(trace)} />

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Storage</h3>
        <p className="text-sm text-muted-foreground">
          Each agent keeps a local database, markdown memory, and notes. The swarm keeps a shared log and a shared artifact folder.
        </p>
        {(observation.storage?.agents ?? []).length ? (
          <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
            {(observation.storage?.agents ?? []).map((row) => (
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
        {(observation.memory_files ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No markdown memory files yet. Each agent keeps memory/journal.md beyond the short active memory.
          </p>
        ) : (
          <div className="grid gap-2 lg:grid-cols-2">
            {(observation.memory_files ?? []).map((file) => (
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
              .map(([agentId, model]) => `${agentId}: ${model}`)
              .join(" · ")}
          </p>
          {observation.model_follow?.notes ? (
            <p className="text-sm text-muted-foreground">{observation.model_follow.notes}</p>
          ) : null}
        </section>
      ) : null}

      <MentorSection rounds={observation.mentor_rounds ?? []} />

      <DispositionSection dispositions={dispositions} />
    </div>
  );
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

function ArtifactView({ html, title }: { html: string; title: string }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">{title}</h3>
      <iframe
        title={title}
        sandbox="allow-scripts"
        srcDoc={html}
        className="h-[36rem] w-full rounded-xl border bg-[#f6f1e7]"
      />
    </section>
  );
}

function Presentation({
  slides,
  slide,
  onSlide,
  current,
  deck,
}: {
  slides: string[];
  slide: number;
  onSlide: (update: (value: number) => number) => void;
  current: string;
  deck: string;
}) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Presentation</h3>
      {slides.length === 0 ? (
        <EmptyState
          title="No deck yet"
          detail="The team writes Marp markdown such as slides.md. Mock mode still produces a deck."
        />
      ) : (
        <>
          <div className="flex items-center justify-between gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => onSlide((value) => Math.max(0, value - 1))}
              disabled={slide <= 0}
            >
              Previous
            </Button>
            <span className="text-xs text-muted-foreground">
              Slide {Math.min(slide, slides.length - 1) + 1} of {slides.length}
            </span>
            <Button
              type="button"
              variant="outline"
              onClick={() => onSlide((value) => Math.min(slides.length - 1, value + 1))}
              disabled={slide >= slides.length - 1}
            >
              Next
            </Button>
          </div>
          <SlideView markdown={current} deck={deck} />
        </>
      )}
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

function toolUseFromTrace(
  trace: { kind: string; payload: Record<string, unknown> }[],
): NonNullable<TeamworkObservation["tool_use"]> | null {
  const calls = trace.filter((entry) => entry.kind === "tool_call");
  if (calls.length === 0) {
    return null;
  }
  const primitives = [
    "web_search",
    "fs_list",
    "fs_read",
    "fs_write",
    "bash",
    "memory_write",
    "memory_read",
    "marp_render",
    "view_render",
    "python",
    "publish",
    "say",
    "meet",
    "handoff",
  ];
  const byAgent = new Map<string, { round: number; tool: string; ok: boolean; did: string }[]>();
  const used = new Set<string>();
  for (const entry of calls) {
    const agentId = String(entry.payload.agent_id ?? "");
    const tool = String(entry.payload.tool ?? "tool");
    used.add(tool);
    const rows = byAgent.get(agentId) ?? [];
    rows.push({
      round: Number(entry.payload.round ?? 0),
      tool,
      ok: entry.payload.ok !== false,
      did: String(entry.payload.error ?? entry.payload.tool ?? tool),
    });
    byAgent.set(agentId, rows);
  }
  return {
    primitives,
    used: primitives.filter((name) => used.has(name)),
    unused: primitives.filter((name) => !used.has(name)),
    agents: [...byAgent.entries()].map(([agentId, agentCalls]) => {
      const agentUsed = [...new Set(agentCalls.map((call) => call.tool))];
      return {
        agent_id: agentId,
        used: agentUsed,
        unused: primitives.filter((name) => !agentUsed.includes(name)),
        calls: agentCalls,
      };
    }),
  };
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

function deckTheme(deck: string): { ink: string; paper: string; accent: string } {
  const read = (name: string, fallback: string) => {
    const match = deck.match(new RegExp(`^${name}:\\s*"?(#[0-9a-fA-F]{6})"?`, "m"));
    return match?.[1] ?? fallback;
  };
  return {
    ink: read("color", "#1c1915"),
    paper: read("background", "#f6f1e7"),
    accent: read("accent", "#1f4e79"),
  };
}

function SlideView({ markdown, deck }: { markdown: string; deck: string }) {
  const theme = deckTheme(deck);
  const lines = markdown.split("\n");
  const kicker =
    lines.find((line) => line.trim().toLowerCase().startsWith("<!-- kicker:"))?.match(/kicker:\s*(.*?)\s*-->/i)?.[1] ??
    "Presentation";
  const title = lines.find((line) => line.trim().startsWith("# "))?.trim().slice(2) ?? "Slide";
  const blocks: { kind: "lead" | "section" | "point" | "diagram"; text: string }[] = [];
  let diagram: string[] | null = null;
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith("# ") || line.toLowerCase().startsWith("<!-- kicker:")) {
      continue;
    }
    if (line.startsWith("```diagram") || line.startsWith("```schema") || line.startsWith(":::diagram")) {
      diagram = [];
      continue;
    }
    if (diagram && (line.startsWith("```") || line.startsWith(":::"))) {
      blocks.push({ kind: "diagram", text: diagram.join("\n") });
      diagram = null;
      continue;
    }
    if (diagram) {
      diagram.push(line);
      continue;
    }
    if (line.startsWith("## ")) {
      blocks.push({ kind: "section", text: line.slice(3) });
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      blocks.push({ kind: "point", text: line.slice(2) });
    } else {
      blocks.push({ kind: "lead", text: line });
    }
  }
  if (diagram) {
    blocks.push({ kind: "diagram", text: diagram.join("\n") });
  }
  return (
    <article
      className="flex aspect-video min-h-72 flex-col justify-between rounded-xl border p-6 shadow-sm sm:p-8"
      style={{ background: theme.paper, color: theme.ink, borderColor: theme.accent }}
    >
      <div>
        <p className="text-[11px] uppercase tracking-[0.18em]" style={{ color: theme.accent }}>
          {kicker}
        </p>
        <h4 className="mt-3 font-heading text-2xl font-medium tracking-tight sm:text-3xl">{title}</h4>
        <div className="mt-4 h-px w-16" style={{ background: theme.accent }} />
        <div className="mt-5 flex flex-col gap-3">
          {blocks.map((block, index) => {
            if (block.kind === "section") {
              return (
                <h5 key={index} className="text-sm font-medium uppercase tracking-[0.12em]" style={{ color: theme.accent }}>
                  {block.text}
                </h5>
              );
            }
            if (block.kind === "diagram") {
              return <SchemaDiagram key={index} text={block.text} accent={theme.accent} ink={theme.ink} />;
            }
            if (block.kind === "point") {
              return (
                <p key={index} className="border-l-2 pl-3 text-sm leading-6 sm:text-base" style={{ borderColor: theme.accent }}>
                  {block.text}
                </p>
              );
            }
            return (
              <p key={index} className="max-w-3xl text-sm leading-6 sm:text-base">
                {block.text}
              </p>
            );
          })}
        </div>
      </div>
    </article>
  );
}

function SchemaDiagram({ text, accent, ink }: { text: string; accent: string; ink: string }) {
  const rows = text.split("\n").map((line) => line.trim()).filter(Boolean);
  return (
    <div className="flex flex-col gap-3 rounded-lg border px-3 py-3" style={{ borderColor: accent }}>
      {rows.map((row, rowIndex) => {
        const nodes = row.split(/\s*->\s*|\s*\|\s*/).map((node) => node.trim()).filter(Boolean);
        const arrows = row.includes("->");
        return (
          <div key={rowIndex} className="flex flex-wrap items-center gap-2">
            {nodes.map((node, index) => (
              <div key={`${rowIndex}-${node}`} className="flex items-center gap-2">
                <span
                  className="rounded-md border px-2 py-1 text-xs sm:text-sm"
                  style={{ borderColor: accent, color: ink }}
                >
                  {node}
                </span>
                {arrows && index < nodes.length - 1 ? (
                  <span className="text-sm" style={{ color: accent }}>
                    →
                  </span>
                ) : null}
              </div>
            ))}
          </div>
        );
      })}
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

function splitSlides(markdown: string | null): string[] {
  if (!markdown) {
    return [];
  }
  let body = markdown;
  if (body.trimStart().startsWith("---")) {
    const parts = body.split("---");
    if (parts.length >= 3) {
      body = parts.slice(2).join("---");
    }
  }
  return body
    .split(/\n---\n/)
    .map((chunk) => chunk.trim())
    .filter(Boolean);
}
