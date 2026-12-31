"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { fetchTrace } from "@/lib/lab-api";
import { ScrollArea } from "@/components/ui/scroll-area";
import { EmptyState } from "@/components/lab/states";
import { containsLegacyReasoning, type TraceEntry } from "@/lib/lab-types";

const KIND_LABELS: Record<TraceEntry["kind"], string> = {
  agent_turn: "Agent turn",
  communication: "Communication",
  model_attempt: "Model attempt",
  effect: "Effect receipt",
  handoff: "Handoff",
  interaction: "Interaction",
  tool_call: "Tool call",
  file_write: "File write",
  meeting: "Meeting",
  private_work: "Private work",
  shared_context: "Shared context",
  mentor_critique: "Mentor critique",
  downstream_skipped: "Phase skipped",
  reasoning: "Reasoning",
  memory: "Memory",
  work_time: "Work time",
  draft: "Draft",
  self_review: "Self-review",
  revision: "Revision",
};

const PAGE_SIZE = 100;

export function RunTrace({
  runId,
  round,
  version,
  actor,
  formatStep,
  showReasoning = true,
}: {
  runId: string;
  round: number;
  version: number;
  actor?: string;
  formatStep?: (round: number) => string;
  showReasoning?: boolean;
}) {
  const [kind, setKind] = useState(actor ? "tool_call" : "all");
  const [range, setRange] = useState("position");
  const [pagination, setPagination] = useState({ round, page: 0 });
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    trace: TraceEntry[];
    counts: Record<string, number>;
    error?: string;
  } | null>(null);
  const activeKind = !showReasoning && kind === "reasoning" ? "all" : kind;
  const page = pagination.round === round ? pagination.page : 0;
  const key = JSON.stringify([runId, round, actor, range, activeKind, page, retry]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTrace(runId, {
      ...(range === "through" ? { through_round: round } : { round }),
      actor, include_reasoning: showReasoning, kind: activeKind === "all" ? undefined : activeKind,
      limit: PAGE_SIZE, offset: page * PAGE_SIZE,
    }, controller.signal).then(({ trace, counts }) => {
      if (!controller.signal.aborted) setResult({ key, trace, counts });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setResult({
        key, trace: [], counts: {}, error: error instanceof Error ? error.message : "Could not load trace entries.",
      });
    });
    return () => controller.abort();
  }, [key, runId, round, actor, range, showReasoning, activeKind, page, version]);

  const current = result?.key === key ? result : null;
  const entries = current?.trace.filter((entry) => showReasoning || entry.kind !== "reasoning") ?? [];
  const counts = Object.entries(current?.counts ?? {}).filter(([name]) => showReasoning || name !== "reasoning");
  const total = activeKind === "all" ? Object.values(current?.counts ?? {}).reduce((sum, count) => sum + count, 0)
    : current?.counts[activeKind] ?? 0;
  const hasNext = (page + 1) * PAGE_SIZE < total;

  return (
    <div className="flex flex-col gap-3">
      {counts.length ? (
        <ul className="flex flex-wrap gap-1.5 text-xs text-muted-foreground" aria-label="Trace counts at the selected position">
          {counts.map(([name, count]) => (
            <li key={name} className="rounded-md bg-muted px-2 py-1">
              <span className="font-medium text-foreground">{count.toLocaleString()}</span>{" "}
              {KIND_LABELS[name as TraceEntry["kind"]] ?? name}
            </li>
          ))}
        </ul>
      ) : null}
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Kind
        <select
          className="rounded-md border bg-background px-2 py-1 text-foreground"
          value={activeKind}
          onChange={(event) => {
            setKind(event.target.value);
            setPagination({ round, page: 0 });
          }}
        >
          <option value="all">All kinds</option>
          {Object.entries(KIND_LABELS)
            .filter(([value]) => showReasoning || value !== "reasoning")
            .map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      {actor ? (
        <label className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          Position range
          <select className="rounded-md border bg-background px-2 py-1 text-foreground" value={range} onChange={(event) => {
            setRange(event.target.value);
            setPagination({ round, page: 0 });
          }}>
            <option value="position">Selected position</option>
            <option value="through">Through selected position</option>
          </select>
        </label>
      ) : null}
      {!current ? <p role="status" className="text-sm text-muted-foreground">Loading trace…</p>
        : current.error ? <p role="status" className="text-sm text-muted-foreground">{current.error}{" "}<button className="underline" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>
        : !entries.length ? <EmptyState title="No matching trace entries" detail="Choose a different replay position or operation kind." />
        : (
          <ScrollArea className="h-72 rounded-lg border">
            <ol className="flex flex-col gap-2 p-3">
              {entries.map((entry) => {
                const refs = traceReferences(entry);
                return (
                  <li key={entry.seq} className="rounded-md bg-muted/50 px-2.5 py-2">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                      <span className="font-mono">#{entry.seq}</span>
                      <span className="font-medium text-foreground">{KIND_LABELS[entry.kind] ?? entry.kind}</span>
                      {range === "through" && formatStep && typeof entry.payload.round === "number" ? <span>{formatStep(entry.payload.round)}</span> : null}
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
        )}
      {page > 0 || hasNext ? (
        <div className="flex items-center gap-2" aria-label="Trace pages">
          <Button size="sm" variant="outline" disabled={page === 0 || !current}
            onClick={() => setPagination({ round, page: page - 1 })}>Previous</Button>
          <span className="text-xs text-muted-foreground">Page {page + 1}</span>
          <Button size="sm" variant="outline" disabled={!hasNext || !current}
            onClick={() => setPagination({ round, page: page + 1 })}>Next</Button>
        </div>
      ) : null}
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
  if (entry.kind === "agent_turn") {
    const p = entry.payload;
    if (p.stage === "woke" && p.detail && typeof p.detail === "object" && "topic" in p.detail && typeof p.detail.topic === "string" && p.detail.topic.startsWith("work:")) {
      const item = p.detail.topic.slice(5);
      return "revision" in p.detail && typeof p.detail.revision === "number"
        ? `${String(p.agent_id)} woke when work item #${item} reached revision ${p.detail.revision}.`
        : `${String(p.agent_id)} woke when the wait for work item #${item} reached its deadline.`;
    }
    return `${String(p.agent_id)} · ${String(p.phase)} · ${String(p.stage)}${p.outcome ? ` · ${String(p.outcome)}` : ""} · queue ${String(p.queue_ms ?? 0)} ms · turn ${String(p.duration_ms ?? 0)} ms`;
  }
  const payload = entry.payload;
  if (entry.kind === "effect") {
    return `${String(payload.agent_id ?? "?")} · ${String(payload.operation ?? "operation")} · ${String(payload.state ?? "state unavailable")}`;
  }
  if (entry.kind === "downstream_skipped") {
    const phases = Array.isArray(payload.skipped) ? payload.skipped.join(", ") : "follow-up work";
    return `${phases} skipped · ${String(payload.reason ?? "reason unavailable").replaceAll("_", " ")}`;
  }
  if (entry.kind === "work_time") {
    return `${String(payload.agent_id ?? "?")} · ${String(payload.phase ?? "turn")} · ${String(payload.duration_ms ?? 0)} ms`;
  }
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
    const scope = typeof payload.scope === "string" ? ` (${payload.scope})` : "";
    const status = payload.ok === true ? "succeeded" : payload.ok === false ? String(payload.error ?? "failed") : "result unavailable";
    return `${String(payload.agent_id ?? "?")} called ${String(payload.tool ?? "a tool")}${scope} · ${status}`;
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
    if (reason === "adopted_heard_stance") return "Historical stance attribution · timing unverified";
    return reason;
  }
  if (payload.kind === "stance_change") {
    const prior = Array.isArray(payload.prior_matches) ? payload.prior_matches : [];
    const senders = [...new Set(prior.map(m => String(m.sender)))].join(", ");
    return `${String(payload.recipient)} changed ${String(payload.from_stance)} → ${String(payload.to_stance)}. Earlier inbox matches · ${senders || "none"}`;
  }
  if (payload.kind === "influence" || payload.influenced) {
    return `${String(payload.recipient ?? "?")} changed ${String(payload.from_stance ?? "?")} → ${String(payload.to_stance ?? "?")} · historical attribution to ${String(payload.sender ?? "?")} unverified.`;
  }
  return `${String(payload.recipient ?? "?")} heard ${String(payload.sender ?? "?")}: ${String(payload.text ?? "")}`;
}
