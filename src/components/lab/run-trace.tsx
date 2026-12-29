"use client";

import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/lab/states";
import type { TraceEntry } from "@/lib/lab-types";

const KIND_LABELS: Record<TraceEntry["kind"], string> = {
  communication: "Communication",
  handoff: "Handoff",
  interaction: "Interaction",
};

export function RunTrace({
  trace,
  round,
}: {
  trace: TraceEntry[];
  round: number;
}) {
  const visible = trace.filter((entry) => {
    const entryRound = entry.payload.round;
    return typeof entryRound !== "number" || entryRound <= round;
  });
  const counts = {
    communication: visible.filter((entry) => entry.kind === "communication").length,
    handoff: visible.filter((entry) => entry.kind === "handoff").length,
    interaction: visible.filter((entry) => entry.kind === "interaction").length,
  };

  if (trace.length === 0) {
    return (
      <EmptyState
        title="No trace yet"
        detail="The engine writes communications, handoffs, and interactions as agents talk."
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-2 sm:grid-cols-3">
        <Count label="Communications" value={counts.communication} />
        <Count label="Handoffs" value={counts.handoff} />
        <Count label="Interactions" value={counts.interaction} />
      </div>
      {visible.length > 80 ? (
        <p className="text-xs text-muted-foreground">
          Showing the latest 80 of {visible.length} trace entries.
        </p>
      ) : null}
      <ScrollArea className="h-72 rounded-lg border">
        <ol className="flex flex-col gap-2 p-3">
          {visible.slice(-80).map((entry) => (
            <li key={`${entry.run_id}-${entry.seq}`} className="rounded-md bg-muted/50 px-2.5 py-2">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                <span className="font-mono">#{entry.seq}</span>
                <span className="font-medium text-foreground">{KIND_LABELS[entry.kind]}</span>
                {typeof entry.payload.round === "number" ? (
                  <span className="font-mono">r{entry.payload.round}</span>
                ) : null}
              </div>
              <p className="mt-1 text-sm leading-5">{describeTrace(entry)}</p>
            </li>
          ))}
        </ol>
      </ScrollArea>
    </div>
  );
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}

function describeTrace(entry: TraceEntry): string {
  const payload = entry.payload;
  if (entry.kind === "communication") {
    const recipients = Array.isArray(payload.recipients) ? payload.recipients.length : 0;
    return `${String(payload.sender ?? "?")} → ${recipients} heard: ${String(payload.text ?? "")}`;
  }
  if (entry.kind === "handoff") {
    const reason = String(payload.reason ?? "handoff");
    if (reason === "shared_finding") {
      const heard = Array.isArray(payload.to_agents) ? payload.to_agents.length : 0;
      return `${String(payload.from_agent ?? "?")} shared a finding with ${heard} agents.`;
    }
    if (reason === "speak_turn") {
      return `Turn passed from ${String(payload.from_agent ?? "?")} to ${String(payload.to_agent ?? "?")}.`;
    }
    return `${String(payload.to_agent ?? "?")} adopted ${String(payload.to_stance ?? "a stance")} from ${String(payload.from_agent ?? "?")}.`;
  }
  if (payload.kind === "influence" || payload.influenced) {
    return `${String(payload.recipient ?? "?")} changed ${String(payload.from_stance ?? "?")} → ${String(payload.to_stance ?? "?")} after hearing ${String(payload.sender ?? "?")}.`;
  }
  return `${String(payload.recipient ?? "?")} heard ${String(payload.sender ?? "?")}: ${String(payload.text ?? "")}`;
}
