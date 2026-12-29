"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Slider } from "@/components/ui/slider";
import { AgentGrid } from "@/components/lab/agent-grid";
import { MessageStream } from "@/components/lab/message-stream";
import { MetricCharts } from "@/components/lab/metric-charts";
import { ObservabilityPanel } from "@/components/lab/observability";
import { NotesField } from "@/components/lab/notes-field";
import { RunAnalysisCard } from "@/components/lab/run-analysis";
import { RunTrace } from "@/components/lab/run-trace";
import { TeamworkPanel } from "@/components/lab/teamwork-panel";
import { EmptyState, ErrorState, LoadingState } from "@/components/lab/states";
import { analyzeRun, fetchReplay, fetchRunAnalysis, fetchTrace, stopRun } from "@/lib/lab-api";
import {
  experimentLabel,
  formatUsd,
  INCENTIVE_LABELS,
  isLiveStatus,
  PROVIDER_LABELS,
  shortRunId,
  statusLabel,
  TOPOLOGY_LABELS,
} from "@/lib/lab-format";
import {
  containsLegacyReasoning,
  getTeamBlog,
  type AgentState,
  type ReplayPayload,
  type RunAnalysis,
} from "@/lib/lab-types";

const TEAM_BLOG_STATUS = {
  agent_authored: "verified agent write",
  missing: "not recorded",
  unverified: "unverified",
};

export function RunBoard({
  runId,
  compact = false,
}: {
  runId: string;
  compact?: boolean;
}) {
  const [replay, setReplay] = useState<ReplayPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [round, setRound] = useState(0);
  const [followLive, setFollowLive] = useState(true);
  const [selectedAgent, setSelectedAgent] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [analysis, setAnalysis] = useState<RunAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [trace, setTrace] = useState<ReplayPayload["trace"]>([]);
  const [traceCounts, setTraceCounts] = useState<Record<string, number>>({});

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function load() {
      try {
        const payload = await fetchReplay(runId, "summary");
        const isCapstone = payload.run.config.experiment === "capstone_roundup";
        const [tracePage, reasoningPage, memoryPage, toolPage, draftPage, reviewPage, revisionPage, handoffPage] = await Promise.all([
          fetchTrace(runId, { limit: 300 }),
          isCapstone ? null : fetchTrace(runId, { kind: "reasoning", limit: 400 }),
          fetchTrace(runId, { kind: "memory", limit: 400 }),
          fetchTrace(runId, { kind: "tool_call", limit: 800 }),
          fetchTrace(runId, { kind: "draft", limit: 200 }),
          fetchTrace(runId, { kind: "self_review", limit: 200 }),
          fetchTrace(runId, { kind: "revision", limit: 200 }),
          fetchTrace(runId, { kind: "handoff", limit: 200 }),
        ]);
        const merged = [
          ...tracePage.trace,
          ...(reasoningPage?.trace ?? []),
          ...memoryPage.trace,
          ...toolPage.trace,
          ...draftPage.trace,
          ...reviewPage.trace,
          ...revisionPage.trace,
          ...handoffPage.trace,
        ];
        const seen = new Set<string>();
        const uniqueTrace = merged.filter((entry) => {
          if (isCapstone && entry.kind === "reasoning") {
            return false;
          }
          const key = `${entry.run_id}-${entry.seq}`;
          if (seen.has(key)) {
            return false;
          }
          seen.add(key);
          return true;
        });
        if (cancelled) {
          return;
        }
        setReplay(payload);
        setTrace(uniqueTrace);
        setTraceCounts(tracePage.counts);
        setError(null);
        setLoading(false);
        if (payload.analysis) {
          setAnalysis(payload.analysis);
          setAnalysisError(null);
          setAnalyzing(false);
        } else if (payload.run.analysis) {
          setAnalysis(payload.run.analysis);
          setAnalysisError(null);
          setAnalyzing(false);
        }
        const latest = payload.snapshots.at(-1)?.round ?? 0;
        setRound((current) => (followLive ? latest : Math.min(current, latest)));
        const live = isLiveStatus(payload.run.status);
        const waitingForAnalysis =
          !live && !(payload.analysis ?? payload.run.analysis);
        if (live || waitingForAnalysis) {
          if (waitingForAnalysis) {
            setAnalyzing(true);
            try {
              const result = await fetchRunAnalysis(runId);
              if (!cancelled && result.analysis) {
                setAnalysis(result.analysis);
                setAnalyzing(false);
                setAnalysisError(null);
              }
            } catch (err) {
              if (!cancelled) {
                setAnalysisError(
                  err instanceof Error ? err.message : "Could not analyze this run.",
                );
                setAnalyzing(false);
              }
            }
          }
          timer = window.setTimeout(load, live ? 1200 : 700);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Could not load this run.");
          setLoading(false);
        }
      }
    }

    void load();
    return () => {
      cancelled = true;
      if (timer) {
        window.clearTimeout(timer);
      }
    };
  }, [runId, followLive]);

  const maxRound = replay?.snapshots.at(-1)?.round ?? 0;
  const snapshotAgents: AgentState[] = useMemo(() => {
    if (!replay) {
      return [];
    }
    const match =
      replay.snapshots.find((snapshot) => snapshot.round === round) ??
      replay.snapshots.at(-1);
    return match?.agents ?? replay.agents;
  }, [replay, round]);

  const visibleMessages = useMemo(() => {
    if (!replay) {
      return [];
    }
    return replay.messages;
  }, [replay, round]);

  const roundMessages = visibleMessages.filter((message) => message.round === round);
  const selected = snapshotAgents.find((agent) => agent.id === selectedAgent);

  async function handleStop() {
    setStopping(true);
    try {
      await stopRun(runId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not stop the run.");
    } finally {
      setStopping(false);
    }
  }

  async function handleAnalyze() {
    setAnalyzing(true);
    setAnalysisError(null);
    try {
      const result = await analyzeRun(runId);
      setAnalysis(result.analysis);
    } catch (err) {
      setAnalysisError(
        err instanceof Error ? err.message : "Could not analyze this run.",
      );
    } finally {
      setAnalyzing(false);
    }
  }

  if (loading) {
    return <LoadingState label="Loading run…" />;
  }
  if (error && !replay) {
    return (
      <ErrorState
        title="Run unavailable"
        detail={error}
        onRetry={() => {
          setLoading(true);
          setError(null);
          setFollowLive(true);
        }}
      />
    );
  }
  if (!replay) {
    return (
      <EmptyState
        title="Run not found"
        detail="This run id is not in the engine log."
      />
    );
  }

  const { run } = replay;
  const isCapstone = run.config.experiment === "capstone_roundup";
  const live = isLiveStatus(run.status);
  const observation = replay.teamwork ?? replay.capstone ?? null;
  const isTeamwork = !!observation || [
    "capstone_roundup",
    "lunchbox_design",
    "open_collective",
    "social_meetup",
    "market_exchange",
    "mechanism_vote",
  ].includes(run.config.experiment);
  const currentAnalysis = analysis ?? run.analysis ?? replay.analysis ?? null;

  return (
    <div className="flex flex-col gap-4">
      {error ? <ErrorState title="Live update failed" detail={error} /> : null}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-heading text-xl font-medium">
              {experimentLabel(run.config.experiment)}
            </h1>
            <Badge variant={live ? "default" : "outline"}>
              {statusLabel(run.status)}
            </Badge>
            {run.config.provider === "mock" ? (
              <Badge variant="outline">Scripted run, no model</Badge>
            ) : null}
            <span className="font-mono text-xs text-muted-foreground">
              {shortRunId(run.id)}
            </span>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            N={run.config.n_agents} · {PROVIDER_LABELS[run.config.provider]} ·{" "}
            {TOPOLOGY_LABELS[run.config.topology]} ·{" "}
            {INCENTIVE_LABELS[run.config.incentive]} · seed {run.config.seed} ·{" "}
            {run.metrics?.rounds_completed ?? maxRound ?? run.config.rounds} rounds
            {run.config.prompt_condition
              ? ` · ${run.config.prompt_condition} prompts`
              : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {live ? (
            <Button
              type="button"
              variant="destructive"
              onClick={() => void handleStop()}
              disabled={stopping || run.status === "stopping"}
            >
              {stopping || run.status === "stopping" ? "Stopping…" : "Stop run"}
            </Button>
          ) : null}
          {!compact ? (
            <Link
              href={`/compare?left=${run.id}`}
              className="inline-flex h-8 items-center rounded-lg border px-2.5 text-sm font-medium"
            >
              Compare
            </Link>
          ) : null}
        </div>
      </div>

      {run.error ? (
        <ErrorState title="Run failed" detail={run.error} />
      ) : null}

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {observation ? (
          <>
            <Stat
              label="Deck"
              value={observation.deck_produced ? "produced" : "none yet"}
            />
            <Stat
              label="Team blog"
              value={
                isCapstone || observation.follow_up
                  ? TEAM_BLOG_STATUS[getTeamBlog(observation).status]
                  : "—"
              }
            />
          </>
        ) : (
          <>
            <Stat
              label="Consensus"
              value={
                run.metrics?.consensus_time != null
                  ? `round ${run.metrics.consensus_time}`
                  : "none yet"
              }
            />
            <Stat
              label="Convention"
              value={run.metrics?.convention_winner ?? "—"}
            />
          </>
        )}
        <Stat
          label="Messages"
          value={String(run.metrics?.message_volume ?? visibleMessages.length)}
        />
        <Stat
          label="Cost"
          value={
            (run.budget?.budget_usd ?? run.config.budget_usd) > 0
              ? `${formatUsd(run.metrics?.cost_usd ?? run.budget?.cost_usd ?? 0)} of ${formatUsd(run.budget?.budget_usd ?? run.config.budget_usd)}`
              : formatUsd(run.metrics?.cost_usd ?? run.budget?.cost_usd ?? 0)
          }
        />
      </div>

      {run.config.provider === "mock" ? (
        <p className="text-xs text-muted-foreground">
          This run is scripted. No model was called. Mock scores only check that
          the plumbing ran. They are not evidence of quality.
        </p>
      ) : run.budget?.strict_tokens ? (
        <p className="text-xs text-muted-foreground">
          {run.budget.tokens_used.toLocaleString()} provider-reported tokens
          {" + "}{(run.budget.tokens_unknown ?? 0).toLocaleString()} allocated for unknown usage
          {" of "}{run.budget.budget_tokens.toLocaleString()} allowed.
          {run.budget.bound_violated ? " The provider reported a bound violation." : ""}
        </p>
      ) : (
        <p className="text-xs text-muted-foreground">
          Cost is priced by each call&apos;s own model. A dollar cap stops the
          run only when one is set. The token budget still applies.
          {run.budget?.cost_by_model && Object.keys(run.budget.cost_by_model).length > 0
            ? ` ${Object.entries(run.budget.cost_by_model)
                .map(([model, cost]) => `${model} ${formatUsd(cost)}`)
                .join(" · ")}`
            : ""}
        </p>
      )}

      {run.estimate ? (
        <p className="text-xs text-muted-foreground">
          Estimate before start: {run.estimate.estimated_calls} calls ·{" "}
          {run.estimate.estimated_tokens.toLocaleString()} tokens ·{" "}
          {formatUsd(run.estimate.estimated_usd)} · {run.estimate.model}
        </p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Replay</CardTitle>
          <CardDescription>
            {live
              ? "The board follows the live round. Drag the slider to inspect an earlier snapshot."
              : "Scrub rounds to replay agent stances, messages, and the communication graph."}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <div className="flex items-center justify-between text-sm">
            <span>Round {round}</span>
            <span className="text-muted-foreground">of {maxRound}</span>
          </div>
          <Slider
            min={0}
            max={Math.max(maxRound, 0)}
            value={[round]}
            onValueChange={(value) => {
              const next = Array.isArray(value) ? value[0] : value;
              setFollowLive(false);
              setRound(typeof next === "number" ? next : 0);
            }}
          />
          {live ? (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setFollowLive(true);
                setRound(maxRound);
              }}
            >
              Follow live
            </Button>
          ) : null}
        </CardContent>
      </Card>

      <div className={`grid gap-4 ${compact ? "" : "xl:grid-cols-2"}`}>
        <Card>
          <CardHeader>
            <CardTitle>Agents</CardTitle>
            <CardDescription>
              Color is the current stance. Select an agent to read its private
              goal and memory.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {snapshotAgents.length === 0 ? (
              <EmptyState
                title="Waiting for agents"
                detail="The engine writes a snapshot when the run starts."
              />
            ) : (
              <AgentGrid
                agents={snapshotAgents}
                selectedId={selectedAgent}
                onSelect={setSelectedAgent}
              />
            )}
            {selected ? (
              <div className="rounded-lg bg-muted/60 p-3 text-sm">
                <p className="font-medium">
                  {selected.id} · {selected.role}
                  {selected.model ? ` · ${selected.model}` : ""}
                </p>
                <p className="text-muted-foreground">
                  Stance {selected.stance} · goal {selected.private_goal} · payoff{" "}
                  {selected.payoff}
                </p>
                {!isCapstone ? (
                  <>
                    <p className="mt-2 text-xs font-medium">Private reasoning this round</p>
                    <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                      {agentReasoning(trace, selected.id, round).map((item, index) => (
                        <li key={`${selected.id}-reason-${round}-${index}`}>{item}</li>
                      ))}
                    </ul>
                  </>
                ) : null}
                <p className="mt-2 text-xs font-medium">Current memory</p>
                <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                  {selected.memory
                    .filter((item) => !isCapstone || !containsLegacyReasoning(item))
                    .map((item, index) => (
                      <li key={`${selected.id}-memory-${index}`}>{item}</li>
                    ))}
                </ul>
                <p className="mt-2 text-xs font-medium">Tool use</p>
                <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                  {agentTools(trace, selected.id, round).map((item, index) => (
                    <li key={`${selected.id}-tool-${index}`}>{item}</li>
                  ))}
                </ul>
                <p className="mt-2 text-xs font-medium">Memory file</p>
                <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
                  {(observation?.memory_files ?? []).find((file) => file.agent_id === selected.id)
                    ?.content ?? "No memory/journal.md yet."}
                </pre>
                <p className="mt-2 text-xs font-medium">Memory summaries</p>
                <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                  {agentSummaries(trace, selected.id, round, !isCapstone).map((item, index) => (
                    <li key={`${selected.id}-summary-${index}`}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Observability</CardTitle>
            <CardDescription>
              Who did what, how talk moved over time, and how long each agent worked.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ObservabilityPanel
              agents={snapshotAgents}
              messages={visibleMessages}
              round={round}
              observation={observation}
            />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Message stream</CardTitle>
          <CardDescription>
            {`${replay.messages.length} messages in the full stream. ${roundMessages.length} in round ${round}.`}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <MessageStream
            messages={replay.messages}
            emptyLabel="No messages yet."
          />
        </CardContent>
      </Card>

      {isTeamwork ? (
        <Card>
          <CardHeader>
            <CardTitle>Teamwork observation</CardTitle>
            <CardDescription>
              Shared artifacts and recorded activity. Legacy heuristics are
              diagnostics, not evaluations of team or artifact quality.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <TeamworkPanel
              observation={observation}
              analysis={currentAnalysis}
              promptCondition={run.config.prompt_condition}
              live={live}
              mock={run.config.provider === "mock"}
              trace={trace}
            />
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Trace</CardTitle>
          <CardDescription>
            Communications, handoffs, and interactions recorded for this run
            through round {round}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <RunTrace trace={trace} round={round} counts={traceCounts} showReasoning={!isCapstone} />
        </CardContent>
      </Card>

      {!compact ? (
        <Card>
          <CardHeader>
            <CardTitle>Analysis</CardTitle>
            <CardDescription>
              {isTeamwork
                ? "Documented trace outcomes and artifact provenance. No model request or quality verdict."
                : "How the agents communicated, handed work off, and changed stance."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <RunAnalysisCard
              analysis={currentAnalysis}
              teamwork={isTeamwork}
              live={live}
              analyzing={analyzing}
              error={analysisError}
              onRetry={live ? undefined : () => void handleAnalyze()}
            />
          </CardContent>
        </Card>
      ) : currentAnalysis && (!isTeamwork || currentAnalysis.evidence) ? (
        <p className="text-sm">{currentAnalysis.summary}</p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Metrics</CardTitle>
          <CardDescription>
            Stance share, message volume, and how many names or opinions remain.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <MetricCharts
            snapshots={replay.snapshots}
            messages={replay.messages}
            currentRound={round}
          />
          {run.metrics ? (
            <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
              <Stat label="Polarization" value={run.metrics.polarization.toFixed(2)} />
              <Stat label="Free-riding" value={run.metrics.free_riding.toFixed(2)} />
              <Stat
                label={isTeamwork ? "Shared result check (runner only)" : "Task success"}
                value={run.metrics.task_success ? (isTeamwork ? "present" : "yes") : (isTeamwork ? "absent" : "no")}
              />
            </dl>
          ) : (
            <p className="mt-3 text-sm text-muted-foreground">
              Final metrics land when the run stops or finishes.
            </p>
          )}
        </CardContent>
      </Card>

      {!compact ? (
        <Card>
          <CardHeader>
            <CardTitle>Notes</CardTitle>
            <CardDescription>
              A short “what we saw” note stays with this run for later compare.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <NotesField runId={run.id} initialNotes={run.notes ?? ""} />
          </CardContent>
        </Card>
      ) : run.notes ? (
        <p className="text-sm">{run.notes}</p>
      ) : null}
    </div>
  );
}

function agentReasoning(
  trace: { kind: string; payload: Record<string, unknown> }[],
  agentId: string,
  round: number,
): string[] {
  const rows = trace.filter(
    (entry) =>
      entry.kind === "reasoning" &&
      entry.payload.agent_id === agentId &&
      entry.payload.round === round,
  );
  if (rows.length === 0) {
    return ["No private reasoning stored for this round."];
  }
  return rows.map((entry) => {
    const reasoning = String(entry.payload.reasoning ?? "");
    const message = String(entry.payload.public_message ?? "");
    return message ? `${reasoning} Public message: ${message}` : reasoning;
  });
}

function agentTools(
  trace: { kind: string; payload: Record<string, unknown> }[],
  agentId: string,
  round: number,
): string[] {
  const rows = trace.filter(
    (entry) =>
      entry.kind === "tool_call" &&
      entry.payload.agent_id === agentId &&
      typeof entry.payload.round === "number" &&
      entry.payload.round <= round,
  );
  if (rows.length === 0) {
    return ["No tool calls yet."];
  }
  return rows.map((entry) => {
    const tool = String(entry.payload.tool ?? "tool");
    const failed = entry.payload.ok === false ? " failed" : "";
    return `Round ${String(entry.payload.round)}: ${tool}${failed}`;
  });
}

function agentSummaries(
  trace: { kind: string; payload: Record<string, unknown> }[],
  agentId: string,
  round: number,
  showReasoning: boolean,
): string[] {
  const rows = trace.filter(
    (entry) =>
      entry.kind === "memory" &&
      entry.payload.agent_id === agentId &&
      typeof entry.payload.round === "number" &&
      entry.payload.round <= round,
  );
  if (rows.length === 0) {
    return ["No memory summary yet."];
  }
  return rows.map((entry) => {
    const summary = String(entry.payload.summary ?? "");
    const text = !showReasoning && containsLegacyReasoning(summary)
      ? "Memory summary hidden because it includes legacy private reasoning."
      : summary;
    return `Round ${String(entry.payload.round)}: ${text}`;
  });
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}
