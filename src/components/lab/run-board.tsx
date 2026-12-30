"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
import { Parallel } from "./parallel";
import { Participation } from "./participation";
import { Dynamics } from "@/components/lab/dynamics";
import { AgentGrid } from "@/components/lab/agent-grid";
import { MessageStream } from "@/components/lab/message-stream";
import { MetricCharts } from "@/components/lab/metric-charts";
import { ObservabilityPanel } from "@/components/lab/observability";
import { NotesField } from "@/components/lab/notes-field";
import { RunAnalysisCard } from "@/components/lab/run-analysis";
import { RunTrace } from "@/components/lab/run-trace";
import { describeStudyStep, StudyTimeline } from "@/components/lab/study-timeline";
import { TeamworkPanel } from "@/components/lab/teamwork-panel";
import { EmptyState, ErrorState, LoadingState } from "@/components/lab/states";
import { analyzeRun, fetchReplay, fetchRunAnalysis, fetchSnapshot, resumeRun, stopRun } from "@/lib/lab-api";
import {
  experimentLabel,
  formatUsd,
  INCENTIVE_LABELS,
  isLiveStatus,
  runProviderLabel,
  shortRunId,
  statusLabel,
  TOPOLOGY_LABELS,
} from "@/lib/lab-format";
import {
  containsLegacyReasoning,
  getArtifactChecks,
  getTeamBlog,
  type AgentSnapshot,
  type ReplayPayload,
  type RunAnalysis,
} from "@/lib/lab-types";

const TEAM_BLOG_STATUS = {
  agent_authored: "verified agent write",
  missing: "not recorded",
  unverified: "unverified",
};

function lastReplayRound(replay: ReplayPayload) {
  const snapshot = (replay.snapshot_summaries ?? replay.snapshots).at(-1)?.round ?? 0;
  return Math.max(snapshot, ...(replay.phases ?? []).map((phase) => phase.last_round ?? 0));
}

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
  const followLive = useRef(true);
  const [refresh, setRefresh] = useState(0);
  const [selectedAgent, setSelectedAgent] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [analysis, setAnalysis] = useState<RunAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [snapshotRead, setSnapshotRead] = useState<{ key: string; snapshot: AgentSnapshot | null; error?: string } | null>(null);
  const [snapshotRetry, setSnapshotRetry] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function load() {
      try {
        const payload = await fetchReplay(runId, "dashboard");
        if (cancelled) return;
        setReplay(payload);
        setError(null);
        setLoading(false);
        const latest = lastReplayRound(payload);
        setRound((current) => (followLive.current ? latest : Math.min(current, latest)));
        const savedAnalysis = payload.analysis ?? payload.run.analysis;
        if (savedAnalysis) {
          setAnalysis(savedAnalysis);
          setAnalysisError(null);
          setAnalyzing(false);
        }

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
          timer = window.setTimeout(load, payload.recovery ? 3500 : live ? 1200 : 700);
        }
      } catch (err) {
        if (!cancelled) {
          timer = window.setTimeout(load, 4000);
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
  }, [runId, refresh]);

  const maxRound = replay ? lastReplayRound(replay) : 0;
  const snapshotSummaries = useMemo(() => replay?.snapshot_summaries ?? (replay?.snapshots ?? []).map((snapshot) => ({
    round: snapshot.round,
    unique_stances: new Set(snapshot.agents.map((agent) => agent.stance)).size,
  })), [replay]);
  const latestSnapshotRound = snapshotSummaries.at(-1)?.round;
  const snapshotRound = snapshotSummaries.filter((item) => item.round <= round).at(-1)?.round;
  const historicalRound = replay?.snapshot_summaries && snapshotRound !== latestSnapshotRound ? snapshotRound : undefined;
  const snapshotKey = historicalRound === undefined ? null
    : `${runId}/${historicalRound}/${latestSnapshotRound}/${replay?.run.status}/${snapshotRetry}`;

  useEffect(() => {
    if (snapshotKey === null || historicalRound === undefined) return;
    const controller = new AbortController();
    fetchSnapshot(runId, historicalRound, controller.signal).then(
      ({ snapshot }) => {
        if (!controller.signal.aborted) setSnapshotRead({ key: snapshotKey, snapshot });
      },
      (error) => {
        if (!controller.signal.aborted) setSnapshotRead({ key: snapshotKey, snapshot: null, error: error.message });
      },
    );
    return () => controller.abort();
  }, [historicalRound, runId, snapshotKey]);

  const historical = snapshotKey === snapshotRead?.key ? snapshotRead : null;
  const snapshotLoading = snapshotKey !== null && historical === null;
  const snapshotAgents = snapshotKey === null
    ? replay?.snapshots.find((item) => item.round === snapshotRound)?.agents ?? replay?.agents ?? []
    : historical?.snapshot?.agents ?? [];

  const messageSummaries = replay?.message_summaries ?? [];
  const messageCount = messageSummaries.reduce((total, item) => total + item.messages, 0);
  const roundMessageCount = messageSummaries.find((item) => item.round === round)?.messages ?? 0;
  const traceVersion = Object.values(replay?.trace_counts ?? {}).reduce((total, count) => total + count, 0);
  const observation = replay?.teamwork ?? replay?.capstone ?? null;
  const activityObservation = useMemo(() => (
    observation?.current ? { ...observation, ...observation.current } : observation
  ), [observation]);

  const selected = snapshotAgents.find((agent) => agent.id === selectedAgent);

  function selectRound(next: number) {
    followLive.current = false;
    setRound(next);
  }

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

  async function handleResume() {
    setResuming(true);
    try {
      await resumeRun(runId);
      setReplay((current) => current ? { ...current, recovery: null } : current);
      followLive.current = true;
      setRefresh((value) => value + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resume the run.");
    } finally {
      setResuming(false);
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
          setRefresh((value) => value + 1);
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
  const independent = run.config.scheduling === "independent";
  const live = isLiveStatus(run.status);
  const recovery = replay.recovery;
  const isTeamwork = !!observation || [
    "capstone_roundup",
    "fuel_economy", "storyboard", "newsletter", "startup_studio", "calendar_studio", "lunchbox_design", "product_3d", "curriculum_2027", "dispatch_search",
    "mobile_planner",
    "open_collective",
    "social_meetup",
    "market_exchange",
    "mechanism_vote",
  ].includes(run.config.experiment);
  const currentAnalysis = analysis ?? run.analysis ?? replay.analysis ?? null;
  const runtime = observation?.current?.runtime ?? observation?.runtime;
  const scheduledAgents = runtime?.agents_started;
  const omittedSlots = observation?.execution?.main_slots_omitted ?? 0;
  const runtimeDetail = runtime?.recorded
    ? [
      `${runtime.stages?.finished ?? 0} turns finished`,
      `peak ${runtime.peak_active_turns ?? 0} active`,
      scheduledAgents == null ? null : `${scheduledAgents} of ${run.config.n_agents} agents started`,
      omittedSlots > 0 ? `${omittedSlots.toLocaleString()} slots unassigned` : null,
    ].filter(Boolean).join(" · ")
    : undefined;
  const artifactLabel = run.config.experiment === "mobile_planner" ? "Planner app"
    : run.config.experiment === "lunchbox_design" ? "Lunchbox design"
    : run.config.experiment === "product_3d" ? "3D models"
    : run.config.experiment === "curriculum_2027" ? "Course modules"
    : isCapstone ? "Presentation deck" : "Shared result";
  const deliverable = observation?.deliverable;
  const artifactPassed = deliverable ? deliverable.state === "present" : observation?.deck_produced;
  const artifactPath = deliverable?.path ?? observation?.artifact_identity?.path;
  const draftStatus = deliverable?.state === "missing" ? "Draft missing"
    : deliverable?.state === "invalid" ? "Draft needs changes" : live ? "Pending" : "Unavailable";
  const artifactChecks = getArtifactChecks(observation);
  const reviewGaps = artifactChecks?.filter((check) => !check.met).length ?? 0;
  const phases = replay.phases ?? [];
  const formatStep = (position: number) => describeStudyStep(position, phases, independent);
  const selectedStep = formatStep(round);
  const activeSnapshotRound = historical?.snapshot?.round ?? snapshotRound;
  const mainProgress = phases[0]?.completed ?? Math.min(run.config.rounds, run.metrics?.rounds_completed ?? maxRound);
  const navItems = [
    ...(isTeamwork ? [["work", "Who did what"]] : []), ["activity", "Activity"], ["agents", "Agents"], ["messages", "Messages"],
    ...(isTeamwork ? [["artifacts", "Artifacts"]] : []), ["trace", "Trace"], ["analysis", "Analysis"],
  ];

  return (
    <div className="flex min-w-0 flex-col gap-4">
      {error ? <ErrorState title="Live update failed" detail={error} /> : null}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-heading text-2xl font-semibold tracking-tight sm:text-3xl">
              {experimentLabel(run.config.experiment)}
            </h1>
            <Badge className="capitalize" variant={run.status === "failed" ? "destructive" : live && !recovery ? "default" : "outline"}>
              {recovery ? "Interrupted" : statusLabel(run.status)}
            </Badge>
            {run.config.provider === "mock" ? (
              <Badge variant="outline">Scripted run, no model</Badge>
            ) : null}
            <span className="font-mono text-xs text-muted-foreground">
              {shortRunId(run.id)}
            </span>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {run.config.panel_source ? "Panel replay · " + run.config.n_agents + " in source team" : run.config.n_agents + " agents"} · {independent ? "Independent scheduling" : "Synchronized rounds"} · {run.config.provider !== "mock" ? `${runProviderLabel(run)} · ` : ""}
            {TOPOLOGY_LABELS[run.config.topology]} ·{" "}
            {INCENTIVE_LABELS[run.config.incentive]} · seed {run.config.seed} ·{" "}
            {mainProgress} {independent ? "main local steps" : isTeamwork ? "main rounds" : "rounds"}
            {run.config.prompt_condition
              ? ` · ${run.config.prompt_condition} prompts`
              : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!compact && isTeamwork && <a className="rounded-lg bg-teal-800 px-3 py-2 text-sm font-medium text-white" href="#artifacts">View output ↓</a>}
          {recovery?.available ? (
            <Button type="button" onClick={() => void handleResume()} disabled={resuming}>
              {resuming ? "Resuming…" : "Resume run"}
            </Button>
          ) : live && !recovery ? (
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

      {run.config.shared_brief && <p className="whitespace-pre-wrap rounded-lg bg-muted p-3 text-sm"><b>Shared brief</b> · {run.config.shared_brief}</p>}
      {run.error ? (
        <ErrorState title="Run failed" detail={run.error} />
      ) : null}
      {recovery ? (
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-muted-foreground">
          <p role="status">{recovery.detail}</p>
          {!recovery.available ? (
            <a className="underline underline-offset-4" href={`/engine/runs/${encodeURIComponent(runId)}/effects?unresolved=true`}>
              Review operation receipts
            </a>
          ) : null}
        </div>
      ) : null}

      {!compact ? (
        <nav className="sticky top-0 z-10 -mx-1 flex flex-wrap gap-1 border-b bg-background/95 px-1 py-1.5 backdrop-blur" aria-label="Run sections">
          {navItems.map(([id, label]) => <a key={id} href={`#${id}`} className="rounded-md px-2.5 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">{label}</a>)}
        </nav>
      ) : null}

      {!compact && !isTeamwork && <Parallel id={run.id} live={live} select={setSelectedAgent} />}
      {!compact && isTeamwork && <Participation key={runId} run={run} live={live} />}
      {!compact && <Dynamics run={run} observation={activityObservation} team={isTeamwork}
        agents={snapshotAgents} step={formatStep(activeSnapshotRound ?? round)} messages={messageCount} />}

      <div className={`grid grid-cols-2 gap-2 ${compact ? "" : "lg:grid-cols-4"}`}>
        {isTeamwork ? (
          <Stat
            label={artifactLabel}
            value={artifactPassed ? artifactChecks ? "Draft present" : "Produced" : draftStatus}
            detail={artifactPassed && reviewGaps ? `${reviewGaps} draft ${reviewGaps === 1 ? "gap" : "gaps"}` : artifactPath ?? undefined}
            tone={artifactPassed ? artifactChecks ? undefined : "success" : !live ? "failed" : undefined}
          />
        ) : (
          <Stat label="Consensus" value={run.metrics?.consensus_time != null ? `Round ${run.metrics.consensus_time}` : "None yet"} detail={run.metrics?.convention_winner ?? undefined} />
        )}
        <Stat
          label={independent ? "Main step reached" : "Main rounds"}
          value={`${mainProgress} / ${run.config.rounds}`}
          progress={mainProgress / run.config.rounds}
          detail={runtimeDetail}
        />
        <Stat
          label="Messages"
          value={messageCount.toLocaleString()}
          detail={replay.trace_counts?.tool_call != null ? `${replay.trace_counts.tool_call.toLocaleString()} recorded tool calls` : undefined}
        />
        <Stat
          label={run.config.provider === "mock" ? "Provider cost" : "Cost"}
          value={formatUsd(run.metrics?.cost_usd ?? run.budget?.cost_usd ?? 0)}
          detail={`${(run.budget?.tokens_used ?? run.metrics?.tokens ?? 0).toLocaleString()} / ${run.config.budget_tokens.toLocaleString()} tokens · ${run.config.provider === "mock" ? "scripted" : "reported"}`}
        />
      </div>

      {run.config.provider !== "mock" && run.config.max_tokens && (
        <p className="text-xs text-muted-foreground break-words">
          Output per reply · {run.config.max_tokens.toLocaleString()} tokens
          {Object.entries(run.config.agent_max_tokens ?? {}).map(([actor,limit]) =>
            <span key={actor}> · {actor} up to {limit.toLocaleString()}</span>)}
        </p>
      )}
      {run.config.provider !== "mock" && run.budget && (run.budget.strict_tokens || !!run.budget.tokens_unknown) ? (
        <p className="text-xs text-muted-foreground">
          {run.budget.tokens_used.toLocaleString()} provider-reported tokens
          {" + "}{(run.budget.tokens_unknown ?? 0).toLocaleString()} allocated for unknown usage
          {" of "}{run.budget.budget_tokens.toLocaleString()} allowed.
          {run.budget.bound_violated ? " The provider reported a bound violation." : ""}
        </p>
      ) : null}

      <section id={compact ? undefined : "activity"} className="grid min-w-0 gap-4 scroll-mt-20" aria-label="Observability">
        <StudyTimeline phases={phases} round={round} independent={independent} onRoundChange={selectRound} />

        <Card size="sm">
          <CardContent className="flex flex-wrap items-center gap-3">
            <p className="min-w-28 text-sm font-medium tabular-nums">{selectedStep}</p>
            <input
              type="range"
              className="min-w-28 flex-1 accent-chart-1 focus-visible:outline-2 focus-visible:outline-ring"
              aria-label="Replay position"
              aria-valuetext={selectedStep}
              min={0}
              max={Math.max(maxRound, 1)}
              disabled={maxRound === 0}
              value={round}
              onChange={(event) => selectRound(event.currentTarget.valueAsNumber)}
            />
            {live ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  followLive.current = true;
                  setRound(maxRound);
                }}
              >
                Follow live
              </Button>
            ) : null}
          </CardContent>
        </Card>

        <ObservabilityPanel
          runId={runId}
          agents={replay.agents}
          messages={messageSummaries}
          round={round}
          maxRound={maxRound}
          independent={independent}
          formatStep={formatStep}
          hasFollowUp={phases.length > 1}
          observation={activityObservation}
          onRoundChange={selectRound}
        />
      </section>

      <div className={`grid min-w-0 items-start gap-4 ${compact ? "" : "lg:grid-cols-2"}`}>
        <Card id={compact ? undefined : "agents"} className="min-w-0 scroll-mt-20">
          <CardHeader>
            <CardTitle>Agents</CardTitle>
            <CardDescription>
              {activeSnapshotRound === undefined ? "Select an agent to read its goal and memory."
                : `Snapshot at ${formatStep(activeSnapshotRound)}. Select an agent to read its goal and memory.`}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {snapshotLoading ? (
              <LoadingState label="Loading agents at this position…" />
            ) : historical?.error ? (
              <ErrorState title="Agent snapshot unavailable" detail={historical.error} onRetry={() => setSnapshotRetry((value) => value + 1)} />
            ) : snapshotAgents.length === 0 ? (
              <EmptyState
                title="Waiting for agents"
                detail="The engine writes a snapshot when the run starts."
              />
            ) : null}
            {replay.agents.length || snapshotAgents.length ? (
              <div hidden={snapshotAgents.length === 0}>
                <AgentGrid agents={snapshotAgents} selectedId={selectedAgent} onSelect={setSelectedAgent} />
              </div>
            ) : null}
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
                {run.config.agent_behavior?.[selected.id] && <p className="mt-1 text-xs">Working preference · {run.config.agent_behavior[selected.id]}</p>}
                {selected.secondary_incentive && <p className="mt-1 text-xs">Side incentive · {selected.secondary_incentive.replaceAll("_", " ")}</p>}
                <p className="mt-2 text-xs font-medium">Current memory</p>
                <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                  {selected.memory
                    .filter((item) => !isCapstone || !containsLegacyReasoning(item))
                    .map((item, index) => (
                      <li key={`${selected.id}-memory-${index}`}>{item}</li>
                    ))}
                </ul>
                <p className="mt-2 text-xs font-medium">Memory file</p>
                <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
                  {(observation?.memory_files ?? []).find((file) => file.agent_id === selected.id)
                    ?.content ?? "No memory/journal.md yet."}
                </pre>
                <section className="mt-4 flex flex-col gap-2" aria-label={`Recorded activity for ${selected.id}`}>
                  <h3 className="text-xs font-medium">Recorded activity at {selectedStep}</h3>
                  <RunTrace key={selected.id} runId={runId} round={round} version={traceVersion}
                    actor={selected.id} formatStep={formatStep} showReasoning={false} />
                </section>
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card id={compact ? undefined : "messages"} className="min-w-0 scroll-mt-20">
          <CardHeader>
            <CardTitle>Message stream</CardTitle>
            <CardDescription>{selectedStep} · {roundMessageCount.toLocaleString()} messages · {messageCount.toLocaleString()} in the run</CardDescription>
          </CardHeader>
          <CardContent>
            <MessageStream live={live && isTeamwork} runId={runId} round={round} count={roundMessageCount} positionLabel={selectedStep} />
          </CardContent>
        </Card>
      </div>

      {isTeamwork ? (
        <Card id={compact ? undefined : "artifacts"} className="min-w-0 scroll-mt-20">
          <CardHeader>
            <CardTitle>Artifacts and teamwork</CardTitle>
            <CardDescription>
              {isCapstone && observation ? `Team blog · ${TEAM_BLOG_STATUS[getTeamBlog(observation).status]}` : "Published results and file provenance."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <TeamworkPanel
              observation={observation}
              analysis={currentAnalysis}
              promptCondition={run.config.prompt_condition}
              live={live}
              mock={run.config.provider === "mock"}
              focusedAgent={selectedAgent}
            />
          </CardContent>
        </Card>
      ) : null}

      <Card id={compact ? undefined : "trace"} className="min-w-0 scroll-mt-20">
        <CardHeader>
          <CardTitle>Trace</CardTitle>
          <CardDescription>
            {selectedStep}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <RunTrace runId={runId} round={round} version={traceVersion}
            showReasoning={!isCapstone} />
        </CardContent>
      </Card>

      {!compact ? (
        <Card id="analysis" className="min-w-0 scroll-mt-20">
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
            snapshots={snapshotSummaries}
            agents={snapshotAgents}
            messages={messageSummaries}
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

function Stat({ label, value, detail, progress, tone }: {
  label: string;
  value: string;
  detail?: string;
  progress?: number;
  tone?: "success" | "failed";
}) {
  return (
    <div className="min-w-0 rounded-xl border bg-card px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`mt-0.5 text-lg leading-tight font-semibold tracking-tight tabular-nums ${tone === "failed" ? "text-destructive" : tone === "success" ? "text-chart-5" : ""}`}>{value}</div>
      {progress != null ? (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label={label} aria-valuenow={Math.round(progress * 100)}>
          <div className="h-full rounded-full bg-chart-1" style={{ width: `${progress * 100}%` }} />
        </div>
      ) : null}
      {detail ? <p className="mt-1 wrap-anywhere text-xs text-muted-foreground">{detail}</p> : null}
    </div>
  );
}
