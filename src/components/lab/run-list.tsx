import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import {
  experimentLabel,
  formatWhen,
  runProviderLabel,
  shortRunId,
  statusLabel,
} from "@/lib/lab-format";
import type { RunRecord } from "@/lib/lab-types";
import { EmptyState } from "@/components/lab/states";

export function RunList({
  runs,
  selectable,
  selectedIds,
  onToggle,
}: {
  runs: RunRecord[];
  selectable?: boolean;
  selectedIds?: string[];
  onToggle?: (id: string) => void;
}) {
  if (runs.length === 0) {
    return (
      <EmptyState
        title="No runs yet"
        detail="Configure an experiment and start a run. Finished runs stay here for replay and compare."
      />
    );
  }

  return (
    <ul className="flex flex-col gap-2">
      {runs.map((run) => {
        const selected = selectedIds?.includes(run.id) ?? false;
        return (
          <li
            key={run.id}
            className="flex flex-col gap-2 rounded-xl border p-3 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Link
                  href={`/runs/${run.id}`}
                  className="font-medium hover:underline"
                >
                  {experimentLabel(run.config.experiment)}
                </Link>
                <Badge variant="outline">{statusLabel(run.status)}</Badge>
                {run.finished_at && run.metrics && <Badge variant="secondary">{run.metrics.task_success ? "Goal met" : "Goal unmet"}</Badge>}
                <span className="font-mono text-xs text-muted-foreground">
                  {shortRunId(run.id)}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                N={run.config.n_agents} · {runProviderLabel(run)} ·{" "}
                {run.config.agent_models ? "Mixed models" : run.config.model} · {run.config.agent_goals ? "Assigned goals" : "Shared brief"} ·{" "}
                {run.config.topology.replaceAll("_", " ")} · {run.config.incentive} · {run.config.scheduling ?? "rounds"} · seed {run.config.seed} ·{" "}
                {formatWhen(run.created_at)}
                {run.stop_reason && " · " + run.stop_reason.replaceAll("_", " ")}
              </p>
              {run.notes ? (
                <p className="mt-1 line-clamp-2 text-xs">{run.notes}</p>
              ) : null}
            </div>
            <div className="flex items-center gap-2">
              {!selectable && run.teamwork && (
                <Link href={`/runs/${run.id}#artifacts`}
                  className="rounded-lg border px-3 py-1.5 text-sm font-medium hover:bg-muted">
                  Outputs
                </Link>
              )}
              {selectable ? (
                <ButtonToggle
                  selected={selected}
                  onClick={() => onToggle?.(run.id)}
                />
              ) : null}
              <Link
                href={`/runs/${run.id}`}
                className="text-sm font-medium hover:underline"
              >
                Open
              </Link>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function ButtonToggle({
  selected,
  onClick,
}: {
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-lg border px-2 py-1 text-xs font-medium"
    >
      {selected ? "Selected" : "Select"}
    </button>
  );
}
