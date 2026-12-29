"use client";

import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/lab/states";
import type { DispositionObservation, MentorRound, RunAnalysis, TeamworkObservation } from "@/lib/lab-types";

export function TeamworkPanel({
  observation,
  analysis,
  promptCondition,
  live,
}: {
  observation: TeamworkObservation | null;
  analysis: RunAnalysis | null;
  promptCondition?: string | null;
  live: boolean;
}) {
  const deck = observation?.deck_markdown ?? null;
  const slides = useMemo(() => splitSlides(deck), [deck]);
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
        {observation.follow_up ? (
          <Badge variant={observation.blog_produced ? "default" : "outline"}>
            {observation.blog_produced ? "Blog produced" : "No blog yet"}
          </Badge>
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
            Led by {observation.leaders.join(", ")}
          </span>
        ) : null}
      </div>
      {observation.common_goal ? (
        <p className="text-sm leading-6">{observation.common_goal}</p>
      ) : null}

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
        <h3 className="text-sm font-medium">Who took which work</h3>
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

      {quality ? (
        <section className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <QualityStat label="Deck score" value={quality.score.toFixed(2)} />
          <QualityStat label="Structure" value={quality.structure.toFixed(2)} />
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

      <section className="grid gap-3 sm:grid-cols-2">
        <NoteList title="What the team figured out" items={figured} empty="Nothing recorded yet." />
        <NoteList title="What stayed unresolved" items={unresolved} empty="No open gaps recorded." />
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

      <MentorSection rounds={observation.mentor_rounds ?? []} />

      <DispositionSection dispositions={dispositions} />

      {observation.follow_up ? (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Team blog</h3>
          {observation.blog_markdown ? (
            <>
              {observation.blog_quality?.notes ? (
                <p className="text-sm text-muted-foreground">{observation.blog_quality.notes}</p>
              ) : null}
              <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border bg-muted/40 p-4 text-sm leading-6">
                {observation.blog_markdown}
              </pre>
            </>
          ) : (
            <EmptyState
              title="No blog yet"
              detail="After the deck, the same agents write a blog about what they did and how they organized. Mock mode still produces one."
            />
          )}
        </section>
      ) : null}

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
                onClick={() => setSlide((value) => Math.max(0, value - 1))}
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
                onClick={() => setSlide((value) => Math.min(slides.length - 1, value + 1))}
                disabled={slide >= slides.length - 1}
              >
                Next
              </Button>
            </div>
            <pre className="min-h-40 whitespace-pre-wrap rounded-xl border bg-muted/40 p-4 text-sm leading-6">
              {current}
            </pre>
          </>
        )}
      </section>
    </div>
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
        The mentor is not on the team. After each critique, the team revises the deck and blog.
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
            Quality {round.changes?.quality?.before ?? "?"} → {round.changes?.quality?.after ?? "?"}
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
          {dispositions.shifts.slice(0, 12).map((item, index) => (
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
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
    </div>
  );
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
