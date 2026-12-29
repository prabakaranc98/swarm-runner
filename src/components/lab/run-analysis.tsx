"use client";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/lab/states";
import type { RunAnalysis } from "@/lib/lab-types";

export function RunAnalysisCard({
  analysis,
  live,
  analyzing,
  error,
  onRetry,
}: {
  analysis: RunAnalysis | null;
  live: boolean;
  analyzing: boolean;
  error: string | null;
  onRetry?: () => void;
}) {
  if (live) {
    return (
      <EmptyState
        title="Analysis waits for the run"
        detail="Communications, handoffs, and interactions are recording now. The analysis appears when the run finishes."
      />
    );
  }
  if (analyzing && !analysis) {
    return <LoadingState label="Analyzing how the agents did…" />;
  }
  if (error && !analysis) {
    return (
      <ErrorState
        title="Analysis unavailable"
        detail={error}
        onRetry={onRetry}
      />
    );
  }
  if (!analysis) {
    return (
      <EmptyState
        title="No analysis yet"
        detail="Finished runs are scored from the stored trace. Retry if this stays empty."
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={analysis.source === "llm" ? "default" : "outline"}>
          {analysis.source === "llm" ? "LLM analysis" : analysis.source === "local" ? "Trace analysis" : "Mock analysis"}
        </Badge>
        <span className="text-xs text-muted-foreground">
          {analysis.provider} · {analysis.model}
          {analysis.source === "mock"
            ? " · scripted analysis, not a quality score"
            : ` · score ${analysis.score.toFixed(2)}`}
        </span>
      </div>
      {analysis.fallback_reason ? (
        <p className="text-sm text-muted-foreground">{analysis.fallback_reason}</p>
      ) : null}
      {analysis.source !== "mock" && analysis.accounting_note ? (
        <p className="text-xs text-muted-foreground">{analysis.accounting_note}</p>
      ) : null}
      <p className="text-sm leading-6">{analysis.summary}</p>
      <dl className="grid gap-3 sm:grid-cols-2">
        <AnalysisField label="Communication" value={analysis.communication} />
        <AnalysisField label="Handoffs" value={analysis.handoffs} />
        <AnalysisField label="Interactions" value={analysis.interactions} />
        <AnalysisField label="Agent performance" value={analysis.agent_performance} />
        {analysis.organization ? (
          <AnalysisField label="How the team organized" value={analysis.organization} />
        ) : null}
        {analysis.leadership ? (
          <AnalysisField label="Who led" value={analysis.leadership} />
        ) : null}
        {analysis.free_riding_notes ? (
          <AnalysisField label="Free-riding" value={analysis.free_riding_notes} />
        ) : null}
        {analysis.presentation ? (
          <AnalysisField label="Presentation" value={analysis.presentation} />
        ) : null}
      </dl>
      {analysis.figured_out && analysis.figured_out.length > 0 ? (
        <div>
          <p className="text-xs text-muted-foreground">Figured out</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {analysis.figured_out.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {analysis.dispositions?.summary ? (
        <p className="text-sm leading-6">{analysis.dispositions.summary}</p>
      ) : null}
      {analysis.unresolved && analysis.unresolved.length > 0 ? (
        <div>
          <p className="text-xs text-muted-foreground">Unresolved</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {analysis.unresolved.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {analysis.findings.length > 0 ? (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {analysis.findings.map((finding) => (
            <li key={finding}>{finding}</li>
          ))}
        </ul>
      ) : null}
      {onRetry ? (
        <div>
          <Button type="button" variant="outline" onClick={onRetry}>
            Re-run analysis
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function AnalysisField({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-muted/50 px-3 py-2">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-sm leading-5">{value}</dd>
    </div>
  );
}
