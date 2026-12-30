"use client";

import type { StudyPhase } from "@/lib/lab-types";

const PHASE_STATES = {
  active: "In progress",
  complete: "Complete",
  ended_early: "Ended early",
  interrupted: "Interrupted",
  pending: "Not started",
  skipped: "Skipped",
};

export function describeStudyStep(round: number, phases: StudyPhase[], independent: boolean) {
  if (round === 0) return "Before the first turn";
  const phase = phases.find((row) => round >= row.first_round && round < row.first_round + row.planned);
  if (phase?.kind === "follow_up") {
    return phase.label + " round " + (round - phase.first_round + 1);
  }
  if (phase?.kind === "mentor_revision") {
    return phase.label + " · Revision " + (round - phase.first_round + 1);
  }
  return (independent ? "Local step " : "Round ") + round;
}

export function StudyTimeline({ phases, round, independent, onRoundChange }: {
  phases: StudyPhase[];
  round: number;
  independent: boolean;
  onRoundChange: (round: number) => void;
}) {
  if (phases.length < 2) return null;
  return (
    <section className="grid gap-2" aria-label="Run phases">
      <h2 className="text-sm font-medium">Run phases</h2>
      <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {phases.map((phase) => {
          const selected = round >= phase.first_round && round < phase.first_round + phase.planned;
          const unit = phase.kind === "mentor_revision" ? "revision round"
            : phase.kind === "main" && independent ? "local step" : "round";
          const target = phase.last_round;
          return (
            <li key={phase.id} className="min-w-0">
              <button
                type="button"
                aria-pressed={selected}
                disabled={target === null}
                onClick={() => { if (target !== null) onRoundChange(target); }}
                className="grid h-full w-full gap-2 rounded-lg border bg-card p-3 text-left enabled:hover:bg-muted/60 aria-pressed:border-chart-1 aria-pressed:bg-muted/45"
              >
                <span className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                  <span className="text-sm font-semibold">{phase.label}</span>
                  <span className="text-xs text-muted-foreground">{PHASE_STATES[phase.state]}</span>
                </span>
                <span className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                  <span className="block h-full rounded-full bg-chart-1" style={{ width: phase.completed / Math.max(1, phase.planned) * 100 + "%" }} />
                </span>
                <span className="text-xs text-muted-foreground">
                  {phase.completed} / {phase.planned} {unit}{phase.planned === 1 ? "" : "s"}
                  {phase.critique_received ? " · Critique recorded" : ""}
                  {phase.skip_reason?.startsWith("required_artifact") ? " · Required draft unavailable" : ""}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
