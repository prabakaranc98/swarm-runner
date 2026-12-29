"use client";

import { useState } from "react";
import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/lab/states";
import { containsLegacyReasoning, type TraceEntry } from "@/lib/lab-types";

const KIND_LABELS: Record<TraceEntry["kind"], string> = {
  communication: "Communication",
  model_attempt: "Model attempt",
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
  work_time: "Work time",
  draft: "Draft",
  self_review: "Self-review",
  revision: "Revision",
};

export function RunTrace({
  trace,
  round,
  counts,
  showReasoning = true,
}: {
  trace: TraceEntry[];
  round: number;
  counts?: Record<string, number>;
  showReasoning?: boolean;
}) {
  const [kind, setKind] = useState<string>("all");
  const activeKind = !showReasoning && kind === "reasoning" ? "all" : kind;
  const entries = showReasoning ? trace : trace.filter((entry) => entry.kind !== "reasoning");
  const visible = entries.filter((entry) => {
    if (activeKind !== "all" && entry.kind !== activeKind) {
      return false;
    }
    const entryRound = entry.payload.round;
    if (typeof entryRound !== "number") {
      return round === 0;
    }
    if (entry.kind === "communication") {
      return entryRound <= round && round > 0;
    }
    return entryRound === round;
  });
  const shown = {
    communication: counts?.communication ?? trace.filter((entry) => entry.kind === "communication").length,
    handoff: counts?.handoff ?? trace.filter((entry) => entry.kind === "handoff").length,
    interaction: counts?.interaction ?? trace.filter((entry) => entry.kind === "interaction").length,
    tool_call: counts?.tool_call ?? trace.filter((entry) => entry.kind === "tool_call").length,
    file_write: counts?.file_write ?? trace.filter((entry) => entry.kind === "file_write").length,
    meeting: counts?.meeting ?? trace.filter((entry) => entry.kind === "meeting").length,
    private_work: counts?.private_work ?? trace.filter((entry) => entry.kind === "private_work").length,
    shared_context: counts?.shared_context ?? trace.filter((entry) => entry.kind === "shared_context").length,
    mentor_critique: counts?.mentor_critique ?? trace.filter((entry) => entry.kind === "mentor_critique").length,
    reasoning: counts?.reasoning ?? trace.filter((entry) => entry.kind === "reasoning").length,
    memory: counts?.memory ?? trace.filter((entry) => entry.kind === "memory").length,
    draft: counts?.draft ?? trace.filter((entry) => entry.kind === "draft").length,
    self_review: counts?.self_review ?? trace.filter((entry) => entry.kind === "self_review").length,
    revision: counts?.revision ?? trace.filter((entry) => entry.kind === "revision").length,
  };

  if (entries.length === 0) {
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
        <Count label="Communications" value={shown.communication} />
        <Count label="Handoffs" value={shown.handoff} />
        <Count label="Interactions" value={shown.interaction} />
        <Count label="Tool calls" value={shown.tool_call} />
        <Count label="File writes" value={shown.file_write} />
        <Count label="Meetings" value={shown.meeting} />
        <Count label="Private work" value={shown.private_work} />
        <Count label="Shared context" value={shown.shared_context} />
        <Count label="Mentor critiques" value={shown.mentor_critique} />
        {showReasoning ? <Count label="Reasoning" value={shown.reasoning} /> : null}
        <Count label="Memory" value={shown.memory} />
        <Count label="Drafts" value={shown.draft} />
        <Count label="Self-reviews" value={shown.self_review} />
        <Count label="Revisions" value={shown.revision} />
      </div>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Kind
        <select
          className="rounded-md border bg-background px-2 py-1 text-foreground"
          value={activeKind}
          onChange={(event) => setKind(event.target.value)}
        >
          <option value="all">All kinds</option>
          {Object.entries(KIND_LABELS)
            .filter(([value]) => showReasoning || value !== "reasoning")
            .map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
        </select>
      </label>
      <p className="text-xs text-muted-foreground">
        {visible.length} trace entries on this page. Messages stay visible through round {round}; other entries are for this round.
      </p>
      <ScrollArea className="h-72 rounded-lg border">
        <ol className="flex flex-col gap-2 p-3">
          {visible.map((entry) => {
            const refs = traceReferences(entry);
            return (
              <li key={`${entry.run_id}-${entry.seq}`} className="rounded-md bg-muted/50 px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                  <span className="font-mono">#{entry.seq}</span>
                  <span className="font-medium text-foreground">{KIND_LABELS[entry.kind]}</span>
                  {typeof entry.payload.round === "number" ? (
                    <span className="font-mono">r{entry.payload.round}</span>
                  ) : null}
                </div>
                <p className="mt-1 text-sm leading-5">{describeTrace(entry, showReasoning)}</p>
                {refs.length ? (
                  <dl className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    {refs.map(({ label, value }) => (
                      <div key={label}>
                        <dt className="inline">{label}: </dt>
                        <dd className="inline"><code className="break-all">{value}</code></dd>
                      </div>
                    ))}
                  </dl>
                ) : null}
              </li>
            );
          })}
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

function traceReferences({ kind, payload }: TraceEntry) {
  const refs: { label: string; value: string }[] = [];
  function add(label: string, value: unknown) {
    if (typeof value === "string" && value.trim()) {
      refs.push({ label, value });
    }
  }

  if (kind === "tool_call") {
    const result = payload.result;
    const readRef = result && typeof result === "object" && "read_ref" in result
      ? result.read_ref
      : undefined;
    add("Read ref", readRef);
    if (payload.action_id !== readRef) add("Action ID", payload.action_id);
    if (Array.isArray(payload.uses)) {
      const uses = payload.uses.filter((ref) => typeof ref === "string" && ref.trim());
      add("Declared refs", uses.join(", "));
    }
  } else if (kind === "handoff") {
    add("Handoff ref", payload.handoff_id);
    add("Message ID", payload.message_id);
  }
  return refs;
}

function describeTrace(entry: TraceEntry, showReasoning: boolean): string {
  const payload = entry.payload;
  if (entry.kind === "model_attempt") {
    const attempt = `${String(payload.phase)} / ${String(payload.agent_id)} / ${String(payload.call)}${
      payload.turn_id ? ` / ${String(payload.turn_id)}` : ""
    }`;
    if (payload.state === "count_dispatch") return `${attempt}: requesting a free Responses input count.`;
    if (payload.state === "count_settled") return payload.error
      ? `${attempt}: input preflight failed; generation was not dispatched.`
      : `${attempt}: counted ${Number(payload.counted_input_tokens).toLocaleString()} input tokens before admission.`;
    if (payload.state === "denied") return `${attempt}: not dispatched (${String(payload.reason)}).`;
    if (payload.state === "dispatch") return `${attempt}: reserved ${Number(payload.bound_tokens).toLocaleString()} tokens before dispatch.`;
    const usage = payload.usage === "reported"
      ? `${Number(payload.input_tokens).toLocaleString()} input + ${Number(payload.output_tokens).toLocaleString()} output tokens reported`
      : `${Number(payload.allocated_unknown_tokens).toLocaleString()} tokens allocated; actual usage unknown`;
    return `${attempt}: ${usage}${payload.bound_violated ? " (bound violated)" : ""}.`;
  }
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
    const agent = String(payload.agent_id ?? "?");
    const summary = String(payload.summary ?? "");
    return !showReasoning && containsLegacyReasoning(summary)
      ? `${agent} summarized memory.`
      : `${agent} summarized memory: ${summary}`;
  }
  if (entry.kind === "draft") {
    return `${String(payload.agent_id ?? "?")} drafted ${String(payload.path ?? "the artifact")}${
      payload.after_mentor ? " after mentor feedback" : " before mentor feedback"
    }.`;
  }
  if (entry.kind === "self_review") {
    const opened = `${String(payload.agent_id ?? "?")} opened ${String(payload.rendered_path ?? payload.path ?? "the rendered artifact")}`;
    const judgment = showReasoning && typeof payload.judgment === "string" ? payload.judgment : "";
    return judgment ? `${opened} and judged: ${judgment}` : `${opened}.`;
  }
  if (entry.kind === "revision") {
    return `${String(payload.agent_id ?? "?")} revised ${String(payload.path ?? "the artifact")}${
      payload.after_mentor ? " after mentor feedback" : " before mentor feedback"
    }.`;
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
