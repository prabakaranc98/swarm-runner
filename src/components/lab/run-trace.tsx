"use client";

import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/lab/states";
import type { TraceEntry } from "@/lib/lab-types";

const KIND_LABELS: Record<TraceEntry["kind"], string> = {
  communication: "Communication",
  handoff: "Handoff",
  interaction: "Interaction",
  tool_call: "Tool call",
  file_write: "File write",
  meeting: "Meeting",
  private_work: "Private work",
  shared_context: "Shared context",
  mentor_critique: "Mentor critique",
  reasoning: "Reasoning",
  memory: "Memory",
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
    if (typeof entryRound !== "number") {
      return round === 0;
    }
    if (entry.kind === "communication") {
      return entryRound <= round && round > 0;
    }
    return entryRound === round;
  });
  const counts = {
    communication: visible.filter((entry) => entry.kind === "communication").length,
    handoff: visible.filter((entry) => entry.kind === "handoff").length,
    interaction: visible.filter((entry) => entry.kind === "interaction").length,
    tool_call: visible.filter((entry) => entry.kind === "tool_call").length,
    file_write: visible.filter((entry) => entry.kind === "file_write").length,
    meeting: visible.filter((entry) => entry.kind === "meeting").length,
    private_work: visible.filter((entry) => entry.kind === "private_work").length,
    shared_context: visible.filter((entry) => entry.kind === "shared_context").length,
    mentor_critique: visible.filter((entry) => entry.kind === "mentor_critique").length,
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
      <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-4">
        <Count label="Communications" value={counts.communication} />
        <Count label="Handoffs" value={counts.handoff} />
        <Count label="Interactions" value={counts.interaction} />
        <Count label="Tool calls" value={counts.tool_call} />
        <Count label="File writes" value={counts.file_write} />
        <Count label="Meetings" value={counts.meeting} />
        <Count label="Private work" value={counts.private_work} />
        <Count label="Shared context" value={counts.shared_context} />
        <Count label="Mentor critiques" value={counts.mentor_critique} />
      </div>
      <p className="text-xs text-muted-foreground">
        {visible.length} trace entries. Messages stay visible through round {round}; other entries are for this round.
      </p>
      <ScrollArea className="h-72 rounded-lg border">
        <ol className="flex flex-col gap-2 p-3">
          {visible.map((entry) => (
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
  if (entry.kind === "tool_call") {
    return `${String(payload.agent_id ?? "?")} called ${String(payload.tool ?? "a tool")}${
      payload.ok === false ? ` (${String(payload.error ?? "failed")})` : ""
    }.`;
  }
  if (entry.kind === "file_write") {
    return `${String(payload.agent_id ?? "?")} wrote ${String(payload.path ?? "a file")}${
      payload.revision ? " (revision)" : ""
    }${payload.scope ? ` in ${String(payload.scope)}` : ""}.`;
  }
  if (entry.kind === "private_work") {
    return `${String(payload.agent_id ?? "?")} did private work on ${String(payload.path ?? "a file")}.`;
  }
  if (entry.kind === "shared_context") {
    return `${String(payload.agent_id ?? "?")} updated shared context: ${String(payload.path ?? "a file")}.`;
  }
  if (entry.kind === "mentor_critique") {
    return `Mentor critique ${String(payload.critique_round ?? payload.round ?? "")}: ${String(payload.text ?? "")}`;
  }
  if (entry.kind === "reasoning") {
    return `${String(payload.agent_id ?? "?")} reasoned: ${String(payload.reasoning ?? "")}`;
  }
  if (entry.kind === "memory") {
    return `${String(payload.agent_id ?? "?")} summarized memory: ${String(payload.summary ?? "")}`;
  }
  if (entry.kind === "meeting") {
    const attendees = Array.isArray(payload.attendees) ? payload.attendees.join(", ") : "the team";
    return `${String(payload.caller ?? "?")} called a meeting with ${attendees}: ${String(payload.text ?? "")}`;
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
    if (reason === "work_handoff") {
      return `${String(payload.from_agent ?? "?")} handed work to ${String(payload.to_agent ?? "?")}: ${String(payload.text ?? "")}`;
    }
    return `${String(payload.to_agent ?? "?")} adopted ${String(payload.to_stance ?? "a stance")} from ${String(payload.from_agent ?? "?")}.`;
  }
  if (payload.kind === "influence" || payload.influenced) {
    return `${String(payload.recipient ?? "?")} changed ${String(payload.from_stance ?? "?")} → ${String(payload.to_stance ?? "?")} after hearing ${String(payload.sender ?? "?")}.`;
  }
  return `${String(payload.recipient ?? "?")} heard ${String(payload.sender ?? "?")}: ${String(payload.text ?? "")}`;
}
