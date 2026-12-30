"use client";

import { useEffect, useMemo, useState } from "react";
import { Activity, ArrowRight, MessagesSquare, Network } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchMessageRoutes, fetchMessages } from "@/lib/lab-api";
import type { AgentState, MessageRoute, MessageSummary, SwarmMessage, TeamworkObservation } from "@/lib/lab-types";

type WorkGraph = NonNullable<TeamworkObservation["work_graph"]>;
type ActivityPoint = { messages: number; tools: number; meetings: number; handoffs: number };
type Scope = "run" | "step";
const ZERO: ActivityPoint = { messages: 0, tools: 0, meetings: 0, handoffs: 0 };
const SERIES = [
  { key: "messages", label: "Messages", color: "bg-chart-1" },
  { key: "tools", label: "Tool calls", color: "bg-chart-3" },
  { key: "meetings", label: "Meetings", color: "bg-chart-2" },
  { key: "handoffs", label: "Handoffs", color: "bg-chart-4" },
] as const;

export function ObservabilityPanel({
  runId,
  agents,
  messages,
  round,
  maxRound,
  independent,
  formatStep,
  hasFollowUp,
  observation,
  onRoundChange,
}: {
  runId: string;
  agents: AgentState[];
  messages: MessageSummary[];
  round: number;
  maxRound: number;
  independent: boolean;
  formatStep: (round: number) => string;
  hasFollowUp: boolean;
  observation: TeamworkObservation | null;
  onRoundChange: (round: number) => void;
}) {
  const [scope, setScope] = useState<Scope>("run");
  const workGraph = observation?.work_graph;
  const workTime = observation?.agent_work_time;
  const workBoard = observation?.work_board;
  const waitRequests = observation?.runtime?.outcomes?.wait_requested ?? 0;
  const wakeups = observation?.runtime?.stages?.woke ?? 0;
  const selectedStep = formatStep(round);
  const activity = useMemo(() => summarizeActivity(observation, messages), [observation, messages]);
  const current = activity.get(round) ?? ZERO;
  const steps = Array.from({ length: maxRound + 1 }, (_, index) => activity.get(index) ?? ZERO);
  const max = Math.max(1, ...steps.map(totalActivity));
  const plotted = observation ? SERIES : SERIES.slice(0, 1);
  const durations = [...(workTime?.agents ?? [])].sort((a, b) => b.duration_ms - a.duration_ms);
  const maxDuration = Math.max(1, ...durations.map((agent) => agent.duration_ms));

  return (
    <div className="grid min-w-0 gap-4">
      <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)]">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle role="heading" aria-level={2} className="flex items-center gap-2"><Activity className="size-4 text-chart-1" aria-hidden />Activity over time</CardTitle>
            <CardDescription>
              {independent && hasFollowUp ? "Main work uses local steps. Follow-up work uses shared rounds." : independent ? "Events grouped by each agent’s local step." : "Events grouped by round."} Select a bar to replay it.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid min-w-0 gap-3">
            <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground" aria-label="Activity legend">
              {plotted.map((series) => <li key={series.key} className="flex items-center gap-1.5"><span className={`size-2 rounded-sm ${series.color}`} aria-hidden />{series.label}</li>)}
            </ul>
            <div className="overflow-x-auto pb-1">
              <div className="grid grid-flow-col gap-0.5" style={{ gridAutoColumns: "minmax(1.8rem, 1fr)" }}>
                {steps.map((point, index) => (
                  <button
                    key={index}
                    type="button"
                    title={formatStep(index)}
                    aria-label={`${formatStep(index)} · ${plotted.map((series) => `${point[series.key]} ${series.label.toLowerCase()}`).join(", ")}`}
                    aria-pressed={round === index}
                    onClick={() => { onRoundChange(index); setScope("step"); }}
                    className="group flex min-w-0 flex-col items-stretch gap-1 rounded-md px-1 py-1 text-xs text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-pressed:bg-muted aria-pressed:font-semibold aria-pressed:text-foreground"
                  >
                    <span className="flex h-24 flex-col-reverse justify-start overflow-hidden rounded-t-sm border-b" aria-hidden="true">
                      {plotted.map((series) => point[series.key] > 0 ? (
                        <span key={series.key} className={`${series.color} group-aria-pressed:opacity-100 opacity-70`} style={{ height: `${point[series.key] / max * 100}%` }} />
                      ) : null)}
                    </span>
                    <span className="text-center tabular-nums">{index}</span>
                  </button>
                ))}
              </div>
            </div>
            <div className="rounded-lg bg-muted/65 px-3 py-2 text-xs leading-5" aria-live="polite">
              <span className="mr-2 font-semibold">{selectedStep}</span>
              <span className="text-muted-foreground">{plotted.map((series) => `${current[series.key]} ${series.label.toLowerCase()}`).join(" · ")}</span>
            </div>
          </CardContent>
        </Card>
        <CommunicationPattern runId={runId} agents={agents} messages={messages} round={round} formatStep={formatStep} scope={scope} onScopeChange={setScope} activity={activity} />
      </div>

      {workBoard?.items.length ? (
        <Card>
          <CardHeader>
            <CardTitle role="heading" aria-level={2}>Shared work</CardTitle>
            <CardDescription>
              {workBoard.counts.open ?? 0} open · {workBoard.counts.claimed ?? 0} claimed · {workBoard.counts.done ?? 0} done
              {workBoard.total > workBoard.items.length ? ` · ${workBoard.items.length} most recently updated` : ""}
            </CardDescription>
            {waitRequests || wakeups ? (
              <p className="text-xs text-muted-foreground tabular-nums">
                {waitRequests} {waitRequests === 1 ? "wait request" : "wait requests"} · {wakeups} {wakeups === 1 ? "wakeup" : "wakeups"}
              </p>
            ) : null}
          </CardHeader>
          <CardContent>
            <ul className="divide-y">
              {workBoard.items.map((item) => (
                <li key={item.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2 text-sm">
                  <span className="min-w-0 wrap-anywhere font-medium"><span className="mr-2 font-mono text-xs text-muted-foreground">#{item.id}</span>{item.title}</span>
                  <span className="wrap-anywhere text-xs text-muted-foreground">
                    {item.state === "done" && item.artifact ? (
                      <>Done by {item.owner} · <span className="font-mono">{item.artifact.path} v{item.artifact.version}</span></>
                    ) : item.owner ? `Claimed by ${item.owner}` : item.suggested_peer
                      ? `Open · Suggested to ${item.suggested_peer}` : `Open · Proposed by ${item.creator}`}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
      {durations.length || workGraph ? (
        <details className="min-w-0 rounded-xl border bg-card p-4">
          <summary className="cursor-pointer text-sm font-medium">Agent work and resource graph</summary>
          <div className="mt-4 grid min-w-0 gap-6 lg:grid-cols-2">
            {durations.length ? (
              <section>
                <h3 className="mb-2 text-sm font-medium">{workTime?.source === "turn" ? "Recorded turn time" : "Recorded tool and message latency"}</h3>
                <ul className="grid max-h-80 gap-2 overflow-y-auto">
                  {durations.map((agent) => (
                    <li key={agent.agent_id} className="grid grid-cols-[2.75rem_minmax(0,1fr)_4rem] items-center gap-2 text-xs">
                      <span className="font-mono">{agent.agent_id}</span>
                      <span className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden="true"><span className="block h-2 rounded-full bg-chart-1" style={{ width: `${agent.duration_ms / maxDuration * 100}%` }} /></span>
                      <span className="text-right text-muted-foreground tabular-nums">{agent.duration_ms >= 1000 ? `${(agent.duration_ms / 1000).toFixed(1)} s` : `${Math.round(agent.duration_ms)} ms`}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
            {workGraph ? (
              <section className="min-w-0">
                <h3 className="text-sm font-medium">Tools and files</h3>
                <p className="text-xs text-muted-foreground">Top links for up to 12 agents.</p>
                <WorkGraphView graph={workGraph} />
              </section>
            ) : null}
          </div>
        </details>
      ) : null}
    </div>
  );
}

function totalActivity(point: ActivityPoint) {
  return point.messages + point.tools + point.meetings + point.handoffs;
}

function summarizeActivity(observation: TeamworkObservation | null, messages: MessageSummary[]) {
  const activity = new Map<number, ActivityPoint>();
  function at(round: number) {
    const point = activity.get(round) ?? { ...ZERO };
    activity.set(round, point);
    return point;
  }
  for (const message of messages) at(message.round).messages = message.messages;
  for (const row of observation?.communication_over_time?.rounds ?? []) {
    const point = at(row.round);
    point.meetings = row.meetings;
    point.handoffs = row.handoffs;
  }
  for (const agent of observation?.tool_use?.agents ?? []) {
    for (const call of agent.calls) {
      if (call.tool !== "say" && call.tool !== "meet" && call.tool !== "handoff") at(call.round).tools += 1;
    }
  }
  return activity;
}

function CommunicationPattern({ runId, agents, messages, round, formatStep, scope, onScopeChange, activity }: {
  runId: string;
  agents: AgentState[];
  messages: MessageSummary[];
  round: number;
  formatStep: (round: number) => string;
  scope: Scope;
  onScopeChange: (scope: Scope) => void;
  activity: ReadonlyMap<number, ActivityPoint>;
}) {
  const [sender, setSender] = useState("");
  const [pair, setPair] = useState<{ from: string; to: string } | null>(null);
  const [retry, setRetry] = useState(0);
  const [routesResult, setRoutesResult] = useState<{ key: string; routes: MessageRoute[]; total: number; error?: string } | null>(null);
  const [sampleResult, setSampleResult] = useState<{ key: string; messages: SwarmMessage[]; error?: string } | null>(null);
  const scopedRound = scope === "step" ? round : undefined;
  const scoped = scopedRound === undefined ? messages : messages.filter((message) => message.round === scopedRound);
  const deliveries = scoped.reduce((total, row) => total + row.deliveries, 0);
  const messageCount = scoped.reduce((total, row) => total + row.messages, 0);
  const routeLimit = agents.length > 8 ? 12 : 64;
  const routeKey = JSON.stringify([runId, scopedRound, sender, routeLimit, retry]);

  useEffect(() => {
    if (!deliveries) return;
    const controller = new AbortController();
    void fetchMessageRoutes(runId, { round: scopedRound, sender: sender || undefined, limit: routeLimit }, controller.signal)
      .then(({ routes, route_count }) => {
        if (!controller.signal.aborted) setRoutesResult({ key: routeKey, routes, total: route_count });
      }).catch((error: unknown) => {
        if (!controller.signal.aborted) setRoutesResult({ key: routeKey, routes: [], total: 0, error: error instanceof Error ? error.message : "Could not load routes." });
      });
    return () => controller.abort();
  }, [runId, scopedRound, sender, deliveries, messageCount, routeLimit, routeKey]);

  const routes = routesResult?.key === routeKey ? routesResult : null;
  const leading = routes?.routes ?? [];
  const ids = [...new Set([...agents.map((agent) => agent.id), ...leading.flatMap((route) => [route.from, route.to])])].sort();
  const routeCounts = new Map(leading.map((route) => [JSON.stringify([route.from, route.to]), route.count]));
  const strongest = Math.max(1, leading[0]?.count ?? 0);
  const rows = scope === "step" ? [activity.get(round) ?? ZERO] : [...activity.values()];
  const selected = leading.find((route) => route.from === pair?.from && route.to === pair?.to);
  const from = selected?.from;
  const to = selected?.to;
  const sampleKey = JSON.stringify([runId, scopedRound, from, to, retry]);

  useEffect(() => {
    if (!from || !to) return;
    const controller = new AbortController();
    void fetchMessages(runId, { round: scopedRound, sender: from, recipient: to, limit: 2, newest_first: true }, controller.signal)
      .then(({ messages }) => {
        if (!controller.signal.aborted) setSampleResult({ key: sampleKey, messages });
      }).catch((error: unknown) => {
        if (!controller.signal.aborted) setSampleResult({ key: sampleKey, messages: [], error: error instanceof Error ? error.message : "Could not load these messages." });
      });
    return () => controller.abort();
  }, [runId, scopedRound, from, to, sampleKey, messageCount]);
  const samples = sampleResult?.key === sampleKey ? sampleResult : null;

  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle role="heading" aria-level={2} className="flex items-center gap-2"><Network className="size-4 text-chart-1" aria-hidden />Communication pattern</CardTitle>
        <CardDescription>Message deliveries by sender and recipient.</CardDescription>
      </CardHeader>
      <CardContent className="grid min-w-0 gap-3">
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Communication time range">
          <Button type="button" size="sm" variant={scope === "run" ? "default" : "outline"} aria-pressed={scope === "run"} onClick={() => onScopeChange("run")}>Whole run</Button>
          <Button type="button" size="sm" variant={scope === "step" ? "default" : "outline"} aria-pressed={scope === "step"} onClick={() => onScopeChange("step")}>{formatStep(round)}</Button>
        </div>
        <p className="text-xs text-muted-foreground tabular-nums" aria-live="polite">
          {deliveries.toLocaleString()} deliveries · {rows.reduce((sum, row) => sum + row.meetings, 0)} meetings · {rows.reduce((sum, row) => sum + row.handoffs, 0)} handoffs
        </p>
        {ids.length > 8 && deliveries > 0 ? (
          <label className="grid gap-1 text-xs text-muted-foreground">Sender
            <select className="h-8 rounded-md border bg-background px-2 text-foreground" value={sender} onChange={(event) => { setSender(event.target.value); setPair(null); }}>
              <option value="">All agents</option>{ids.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
        ) : null}
        {deliveries === 0 ? (
          <p className="rounded-lg bg-muted/60 p-3 text-sm text-muted-foreground">No message deliveries in this window.</p>
        ) : !routes ? (
          <p role="status" className="text-sm text-muted-foreground">Loading routes…</p>
        ) : routes.error ? (
          <p role="status" className="text-sm text-muted-foreground">{routes.error}{" "}<button className="underline" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>
        ) : ids.length <= 8 ? (
          <div className="overflow-x-auto">
            <table className="w-full border-separate border-spacing-1 text-center text-xs tabular-nums">
              <caption className="sr-only">Message deliveries from agents in rows to agents in columns</caption>
              <thead><tr><th scope="col" className="whitespace-nowrap text-left text-[10px] text-muted-foreground">From → To</th>{ids.map((id) => <th key={id} scope="col" className="font-mono font-medium">{id}</th>)}</tr></thead>
              <tbody>{ids.map((from) => (
                <tr key={from}>
                  <th scope="row" className="text-left font-mono font-medium">{from}</th>
                  {ids.map((to) => {
                    const count = routeCounts.get(JSON.stringify([from, to])) ?? 0;
                    return <td key={to}>{count > 0 ? (
                      <button type="button" aria-label={`${from} to ${to}, ${count} deliveries`} aria-pressed={selected?.from === from && selected?.to === to} onClick={() => setPair({ from, to })} className="w-full min-w-8 rounded-md px-1 py-2 font-medium focus-visible:outline-2 focus-visible:outline-ring aria-pressed:ring-2 aria-pressed:ring-chart-1" style={{ background: `color-mix(in oklch, var(--chart-1) ${12 + count / strongest * 25}%, var(--background))` }}>{count}</button>
                    ) : <span className="block min-w-8 rounded-md bg-muted/50 py-2 text-muted-foreground" aria-label="0 deliveries">—</span>}</td>;
                  })}
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : (
          <>
            <ul className="grid max-h-56 gap-1 overflow-y-auto" aria-label="Busiest routes in the selected window">
              {leading.slice(0, 12).map((route) => <li key={`${route.from}-${route.to}`}><Button type="button" variant="ghost" className="w-full justify-between" aria-pressed={selected?.from === route.from && selected?.to === route.to} onClick={() => setPair(route)}><span className="flex items-center gap-2 font-mono">{route.from}<ArrowRight className="size-3" aria-hidden />{route.to}</span>{route.count} deliveries</Button></li>)}
            </ul>
            <p className="text-xs text-muted-foreground">{leading.length === 0 ? "No deliveries from this agent." : `${Math.min(12, leading.length)} of ${routes.total} routes`}</p>
          </>
        )}
        {selected ? (
          <div className="grid gap-1.5 rounded-lg bg-muted/65 p-3 text-xs leading-5" aria-live="polite">
            <p className="flex items-center gap-2 font-medium"><MessagesSquare className="size-3.5" aria-hidden /><span className="font-mono">{selected.from} → {selected.to}</span><span className="text-muted-foreground">{selected.count} deliveries</span></p>
            {!samples ? <p className="text-muted-foreground">Loading messages…</p>
              : samples.error ? <p className="text-muted-foreground">{samples.error}{" "}<button className="underline" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>
              : samples.messages.map((message) => <p key={message.id} className="line-clamp-2 wrap-anywhere"><span className="mr-1 text-muted-foreground">{formatStep(message.round)}</span>{message.text}</p>)}
          </div>
        ) : deliveries > 0 ? <p className="text-xs text-muted-foreground">A broadcast counts once per recipient. Select a route to see messages.</p> : null}
      </CardContent>
    </Card>
  );
}

function WorkGraphView({ graph }: { graph: WorkGraph }) {
  const agents = graph.nodes.filter((node) => node.kind === "agent").slice(0, 12);
  const workNodes = new Map(graph.nodes.filter((node) => node.kind !== "agent").map((node) => [node.id, node]));
  const work = pickWorkNodes(agents, graph.edges, workNodes);
  if (agents.length === 0 || work.length === 0) {
    return <p className="text-sm text-muted-foreground">The work graph fills in as agents act.</p>;
  }
  const width = 520;
  const height = Math.max(220, Math.max(agents.length, work.length) * 22 + 24);
  const left = 70;
  const right = width - 150;
  const agentY = (index: number) => 20 + index * ((height - 32) / Math.max(agents.length, 1));
  const workY = (index: number) => 20 + index * ((height - 32) / Math.max(work.length, 1));
  const positions = new Map<string, { x: number; y: number }>();
  agents.forEach((node, index) => positions.set(node.id, { x: left, y: agentY(index) }));
  work.forEach((node, index) => positions.set(node.id, { x: right, y: workY(index) }));
  const visible = graph.edges.filter((edge) => positions.has(edge.from) && positions.has(edge.to));

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full max-w-3xl" role="img" aria-label="Work graph of who did what">
      {visible.map((edge) => {
        const from = positions.get(edge.from);
        const to = positions.get(edge.to);
        if (!from || !to) {
          return null;
        }
        return (
          <line
            key={`${edge.from}-${edge.to}-${edge.kind}`}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            stroke="#64748b"
            strokeOpacity={0.35}
            strokeWidth={Math.min(3, 0.6 + edge.count * 0.3)}
          />
        );
      })}
      {agents.map((node) => {
        const point = positions.get(node.id);
        if (!point) {
          return null;
        }
        return (
          <g key={node.id}>
            <circle cx={point.x} cy={point.y} r={5} fill="#0f172a" />
            <text x={point.x - 10} y={point.y + 3} textAnchor="end" className="fill-foreground text-[10px]">
              {node.label.length > 23 ? `${node.label.slice(0, 22)}…` : node.label}
              <title>{node.label}</title>
            </text>
          </g>
        );
      })}
      {work.map((node) => {
        const point = positions.get(node.id);
        if (!point) {
          return null;
        }
        return (
          <g key={node.id}>
            <rect x={point.x - 4} y={point.y - 4} width={8} height={8} fill="#334155" />
            <text x={point.x + 10} y={point.y + 3} className="fill-foreground text-[10px]">
              {node.label.length > 23 ? `${node.label.slice(0, 22)}…` : node.label}
              <title>{node.label}</title>
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function pickWorkNodes(
  agents: { id: string }[],
  edges: { from: string; to: string; count: number }[],
  workNodes: Map<string, { id: string; kind: string; label: string }>,
) {
  const chosen: { id: string; kind: string; label: string }[] = [];
  const seen = new Set<string>();
  const ranked = [...edges].sort((a, b) => b.count - a.count);
  for (const agent of agents) {
    const edge = ranked.find((item) => item.from === agent.id && workNodes.has(item.to) && !seen.has(item.to));
    const node = edge ? workNodes.get(edge.to) : undefined;
    if (node) {
      chosen.push(node);
      seen.add(node.id);
    }
  }
  for (const edge of ranked) {
    if (chosen.length >= 24) {
      break;
    }
    const node = workNodes.get(edge.to);
    if (node && !seen.has(node.id)) {
      chosen.push(node);
      seen.add(node.id);
    }
  }
  return chosen;
}
