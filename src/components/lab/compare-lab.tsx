"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { LabHeader } from "@/components/lab/lab-header";
import { RunBoard } from "@/components/lab/run-board";
import { RunList } from "@/components/lab/run-list";
import { EmptyState, ErrorState } from "@/components/lab/states";
import { Button } from "@/components/ui/button";
import { formatUsd, runSummary } from "@/lib/lab-format";
import { fetchReplay } from "@/lib/lab-api";
import { getArtifactChecks } from "@/lib/lab-types";
import type { LabStatus, ReplayPayload, RunRecord } from "@/lib/lab-types";

function artifactReview(replay: ReplayPayload | null) {
  const result = replay?.teamwork;
  if (!result) return undefined;
  if (!result.deck_produced) return "Draft missing or invalid";
  const checks = getArtifactChecks(result);
  if (!checks?.length) return "Draft present";
  const gaps = checks.filter((check) => !check.met).length;
  if (gaps === 0) return "Automated checks passed";
  return gaps === 1 ? "1 draft gap" : gaps + " draft gaps";
}

export function CompareLab({
  status,
  runs,
  error,
}: {
  status: LabStatus | null;
  runs: RunRecord[];
  error: string | null;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const leftParam = searchParams.get("left") ?? "";
  const rightParam = searchParams.get("right") ?? "";
  const [picked, setPicked] = useState<string[]>(
    [leftParam, rightParam].filter(Boolean),
  );

  const left = picked[0] ?? "";
  const right = picked[1] ?? "";
  const leftRun = runs.find((run) => run.id === leftParam);
  const rightRun = runs.find((run) => run.id === rightParam);
  const canCompare = Boolean(left && right && left !== right);
  const [comparison, setComparison] = useState<{
    left: string;
    right: string;
    replays: [ReplayPayload, ReplayPayload] | null;
    error: string | null;
  } | null>(null);
  const currentComparison =
    comparison?.left === leftParam && comparison.right === rightParam
      ? comparison
      : null;
  const leftReplay = currentComparison?.replays?.[0] ?? null;
  const rightReplay = currentComparison?.replays?.[1] ?? null;

  useEffect(() => {
    if (!leftParam || !rightParam) {
      return;
    }
    let cancelled = false;
    void Promise.all([fetchReplay(leftParam), fetchReplay(rightParam)])
      .then((replays) => {
        if (cancelled) return;
        setComparison({ left: leftParam, right: rightParam, replays, error: null });
      })
      .catch((err) => {
        if (cancelled) return;
        setComparison({
          left: leftParam,
          right: rightParam,
          replays: null,
          error: err instanceof Error ? err.message : "Could not load comparison details.",
        });
      });
    return () => {
      cancelled = true;
    };
  }, [leftParam, rightParam]);

  function toggle(id: string) {
    setPicked((current) => {
      if (current.includes(id)) {
        return current.filter((item) => item !== id);
      }
      if (current.length >= 2) {
        return [current[1], id];
      }
      return [...current, id];
    });
  }

  function openCompare() {
    if (!canCompare) {
      return;
    }
    router.replace(`/compare?left=${left}&right=${right}`);
  }

  const metricRows = useMemo(() => {
    if (!leftRun?.metrics || !rightRun?.metrics) {
      return [];
    }
    return [
      ["Consensus time", leftRun.metrics.consensus_time, rightRun.metrics.consensus_time],
      ["Convention", leftRun.metrics.convention_winner, rightRun.metrics.convention_winner],
      ["Messages", leftRun.metrics.message_volume, rightRun.metrics.message_volume],
      ["Polarization", leftRun.metrics.polarization, rightRun.metrics.polarization],
      ["Free-riding", leftRun.metrics.free_riding, rightRun.metrics.free_riding],
      ["Cost", formatUsd(leftRun.metrics.cost_usd), formatUsd(rightRun.metrics.cost_usd)],
      ["Artifact review", artifactReview(leftReplay), artifactReview(rightReplay)],
      [
        "Meetings",
        leftReplay?.teamwork?.meetings?.length,
        rightReplay?.teamwork?.meetings?.length,
      ],
      [
        "Mentor",
        leftReplay?.teamwork?.mentor_enabled === false ? "off" : "on",
        rightReplay?.teamwork?.mentor_enabled === false ? "off" : "on",
      ],
      [
        "Sol follow",
        leftReplay?.teamwork?.model_follow?.notes,
        rightReplay?.teamwork?.model_follow?.notes,
      ],
    ] as const;
  }, [leftRun, rightRun, leftReplay, rightReplay]);

  return (
    <div className="flex flex-1 flex-col">
      <LabHeader
        mockMode={status?.mock_mode}
        engineOk={error ? false : Boolean(status)}
      />
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-4 py-6 sm:px-6">
        <div>
          <h1 className="font-heading text-2xl font-medium">Compare two runs</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Put two conditions side by side, for example shared versus individual
            reward, or mock versus a later live model.
          </p>
        </div>

        {error ? (
          <ErrorState
            title="Could not load runs"
            detail={error}
            onRetry={() => router.refresh()}
          />
        ) : null}

        {leftParam && rightParam && (!leftRun || !rightRun) ? (
          <ErrorState
            title="Could not compare those runs"
            detail="One or both run ids are missing from the engine log. Pick two runs from the list."
          />
        ) : null}

        {currentComparison?.error ? (
          <ErrorState
            title="Could not load comparison details"
            detail={currentComparison.error}
          />
        ) : null}

        {!error && runs.length < 2 ? (
          <EmptyState
            title="Need two runs"
            detail="Start at least two experiments, then come back to compare them."
          />
        ) : null}

        {!error && runs.length >= 2 ? (
          <>
            <RunList
              runs={runs}
              selectable
              selectedIds={picked}
              onToggle={toggle}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" onClick={openCompare} disabled={!canCompare}>
                Compare selected
              </Button>
              <p className="text-sm text-muted-foreground">
                {picked.length}/2 selected
              </p>
            </div>
          </>
        ) : null}

        {leftParam && rightParam && leftRun && rightRun ? (
          <div className="flex flex-col gap-4">
            {metricRows.length > 0 ? (
              <div className="overflow-x-auto rounded-xl border">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left">
                      <th className="px-3 py-2 font-medium">Metric</th>
                      <th className="px-3 py-2 font-medium">
                        {leftRun ? runSummary(leftRun) : leftParam}
                      </th>
                      <th className="px-3 py-2 font-medium">
                        {rightRun ? runSummary(rightRun) : rightParam}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {metricRows.map(([label, a, b]) => (
                      <tr key={label} className="border-b last:border-b-0">
                        <td className="px-3 py-2 text-muted-foreground">{label}</td>
                        <td className="px-3 py-2">{String(a ?? "—")}</td>
                        <td className="px-3 py-2">{String(b ?? "—")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
            <div className="grid gap-6 lg:grid-cols-2">
              <RunBoard key={`left:${leftParam}`} runId={leftParam} compact />
              <RunBoard key={`right:${rightParam}`} runId={rightParam} compact />
            </div>
          </div>
        ) : null}
      </main>
    </div>
  );
}
