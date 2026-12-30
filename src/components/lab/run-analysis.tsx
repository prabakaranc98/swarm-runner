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
  teamwork = false,
}: {
  analysis: RunAnalysis | null;
  live: boolean;
  analyzing: boolean;
  error: string | null;
  onRetry?: () => void;
  teamwork?: boolean;
}) {
  const legacyTeamwork = teamwork && !!analysis && !analysis.evidence;
  if (live) {
    return (
      <EmptyState
        title="Analysis waits for the run"
        detail="Communications, handoffs, and interactions are recording now. The analysis appears when the run finishes."
      />
    );
  }
  if (analyzing && (!analysis || legacyTeamwork)) {
    return <LoadingState label="Analyzing how the agents did…" />;
  }
  if (error && (!analysis || legacyTeamwork)) {
    return (
      <ErrorState
        title="Analysis unavailable"
        detail={error}
        onRetry={onRetry}
      />
    );
  }
  if (!analysis || legacyTeamwork) {
    return (
      <div className="flex flex-col gap-3">
        <EmptyState
          title={analysis ? "Legacy teamwork analysis" : "No analysis yet"}
          detail={analysis ? "Regenerate from the stored trace to see evidence without heuristic verdicts." : "Analysis is available after the run finishes."}
        />
        {onRetry ? (
          <div><Button type="button" variant="outline" onClick={onRetry}>Analyze stored trace</Button></div>
        ) : null}
      </div>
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
          {analysis.evidence
            ? " · no quality verdict"
            : analysis.source === "mock"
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
      {analysis.evidence ? (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-medium">Recorded evidence</h3>
          <ul className="space-y-2">
            {analysis.evidence.map((fact) => (
              <li key={fact.label} className="rounded-lg border px-3 py-2 text-sm">
                <p className="font-medium">{fact.label}</p>
                <p>{fact.detail}</p>
                {Object.keys(fact.counts).length > 0 ? (
                  <p>{Object.entries(fact.counts).map(([outcome, count]) => `${count} ${outcome}`).join(" · ")}</p>
                ) : null}
                {fact.provenance ? (
                  <p className="break-all font-mono text-xs">Source: {fact.provenance.path} · {fact.provenance.provider} · write {fact.provenance.write_id}</p>
                ) : null}
                {fact.refs.length > 0 ? (
                  <p className="text-xs text-muted-foreground">
                    Trace examples: {fact.refs.map((ref) => `#${ref.seq} ${ref.kind} (${ref.outcome})`).join(" · ")}
                  </p>
                ) : null}
                {fact.trace_paths?.map((path) => (
                  <ol key={path.at(-1)?.seq} aria-label="File evidence path" className="mt-2 flex flex-wrap gap-2">
                    {path.map((step, index) => (
                      <li key={step.seq} className="flex min-w-0 items-center gap-2">
                        {index > 0 ? <span aria-hidden="true" className="text-muted-foreground">→</span> : null}
                        <span className="min-w-0 rounded-md border bg-muted/30 px-2 py-1 text-xs wrap-anywhere">
                          <span className="mr-1 font-mono text-muted-foreground">#{step.seq}</span>
                          {step.outcome}
                        </span>
                      </li>
                    ))}
                  </ol>
                ))}
              </li>
            ))}
          </ul>
          <h3 className="text-sm font-medium">Not verified by this analysis</h3>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {(analysis.unverified ?? []).map((item) => <li key={item}>{item}</li>)}
          </ul>
        </section>
      ) : null}
      {!analysis.evidence && analysis.figured_out && analysis.figured_out.length > 0 ? (
        <div>
          <p className="text-xs text-muted-foreground">Figured out</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {analysis.figured_out.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {!analysis.evidence && analysis.dispositions?.summary ? (
        <p className="text-sm leading-6">{analysis.dispositions.summary}</p>
      ) : null}
      {!analysis.evidence && analysis.unresolved && analysis.unresolved.length > 0 ? (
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
