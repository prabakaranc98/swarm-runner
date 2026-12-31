"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { fetchMessages } from "@/lib/lab-api";
import { stanceColor } from "@/lib/lab-format";
import type { SwarmMessage } from "@/lib/lab-types";

const PAGE_SIZE = 50;
const exposureLabels = {
  no_later_prompt: "No later prompt for the author",
  not_shown: "No matching request in later prompts",
  no_reply: "Shown without a recorded model reply",
  excerpt_only: "Only an excerpt reached the author",
  shown_with_reply: "Shown in full before a model reply",
};

export function MessageStream({
  runId,
  round,
  count,
  positionLabel,
  live,
}: {
  live: boolean;
  runId: string;
  round: number;
  count: number;
  positionLabel: string;
}) {
  const [pagination, setPagination] = useState({ round, page: 0 });
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{ key: string; messages: SwarmMessage[]; error?: string } | null>(null);
  const pages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const page = pagination.round === round ? Math.min(pagination.page, pages - 1) : 0;
  const key = `${runId}/${round}/${page}/${retry}`;

  useEffect(() => {
    if (!count) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const refresh = () => fetchMessages(runId, { round, limit: PAGE_SIZE, offset: page * PAGE_SIZE }, controller.signal).then(({ messages }) => {
      if (!controller.signal.aborted) setResult({ key, messages });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setResult({ key, messages: [], error: error instanceof Error ? error.message : "Could not load messages." });
    }).finally(() => {
      if (live && !controller.signal.aborted) timer = setTimeout(refresh, 6000);
    });
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [runId, round, page, count, key, live]);

  if (!count) {
    return <p className="text-sm text-muted-foreground">No messages at this replay position.</p>;
  }
  const current = result?.key === key ? result : null;

  return (
    <div className="flex flex-col gap-3">
      {!current ? <p role="status" className="text-sm text-muted-foreground">Loading messages…</p>
        : current.error ? <p role="status" className="text-sm text-muted-foreground">{current.error}{" "}<button className="underline" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>
        : <><p className="text-xs text-muted-foreground">{current.messages.filter(m=>m.flags?.length).length} flagged on this page · flags check wording and shared writes at send time. A flag can also indicate planned or private work.</p>
        {current.messages.some(message => message.exposure) && (
          <p className="text-xs text-muted-foreground">
            Through the latest recorded turn, including later rounds. A citation links this message to a saved file. Review votes apply to that version. A revision can still need corrections.
          </p>
        )}
        <ScrollArea key={key} className="h-96 rounded-lg border">
          <ol className="flex flex-col gap-2 p-3">
            {current.messages.map((message) => (
              <li key={message.id} className="rounded-md bg-muted/50 px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                  <span>{positionLabel}</span>
                  <span className="font-mono text-foreground">{message.sender}</span>
                  <span title={message.recipients.join(", ")}>→ {message.recipients.length <= 3 ? message.recipients.join(", ") || "no recipients" : `${message.recipients.length} recipients`}</span>
                  {message.stance ? (
                    <span
                      className="rounded-full px-1.5 py-0.5 text-[10px] font-medium text-white"
                      style={{ backgroundColor: stanceColor(message.stance) }}
                    >
                      {message.stance}
                    </span>
                  ) : null}
                </div>
                <p className="mt-1 wrap-anywhere text-sm leading-5">{message.text}</p>
                {message.exposure && (
                  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 border-t pt-1.5 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">Shown to {message.exposure.prompt_ids} of {message.exposure.addressed}</span>
                    {message.exposure.excerpt_only > 0 && <span>{message.exposure.excerpt_only} excerpt only</span>}
                    <span>{message.exposure.replied} with a model response</span>
                    <span>{message.exposure.cited_deliveries} cited in shared writes</span>
                    {message.exposure.no_later_prompt > 0 && <span className="text-amber-800">{message.exposure.no_later_prompt} had no later prompt</span>}
                  </div>
                )}
                {message.exposure?.change && (
                  <p className="mt-2 wrap-anywhere rounded-md border bg-background p-2 text-xs">
                    <strong>Change requested</strong> · {message.exposure.change.path} v{message.exposure.change.version} · {message.exposure.change.owner}
                    {message.exposure.change.exposure && <span className="block mt-1">
                      {exposureLabels[message.exposure.change.exposure]}
                      {!!message.exposure.change.reminder_prompts && <> · {message.exposure.change.reminder_prompts} prompts with a reminder</>}
                      {!!message.exposure.change.deferred_prompts && <> · {message.exposure.change.deferred_prompts} prompts without room for a reminder</>}
                    </span>}
                    {message.exposure.change.decision && <> · {message.exposure.change.decision}</>}
                    {message.exposure.change.state !== message.exposure.change.decision && <> · {message.exposure.change.state}</>}
                  </p>
                )}
                {message.exposure?.writes?.map(write =>
                  <div key={write.write_id} className="mt-2 wrap-anywhere rounded-md border-l-2 border-teal-600 bg-background p-2 text-xs">
                    <p><strong>{write.author} cited this message</strong> · {write.path} v{write.version} · {write.latest ? "latest recorded" : "superseded"}</p>
                    <p className="mt-1 text-muted-foreground">Turn {write.turn} · trace #{write.trace}
                      {write.changed === false && " · same content"}
                      {write.approvals + write.objections > 0
                        ? ` · ${write.approvals} approved · ${write.objections} requested changes`
                        : " · no peer vote recorded"}
                    </p>
                  </div>
                )}
                {(message.exposure?.write_count ?? 0) > 6 && <p className="mt-1 text-xs">Showing the last six of {message.exposure?.write_count} linked writes.</p>}
                {message.flags?.map(flag=><p key={flag} className="mt-1 text-xs font-medium text-amber-800">{flag}</p>)}
              </li>
            ))}
          </ol>
        </ScrollArea></>}
      {pages > 1 ? (
        <div className="flex flex-wrap items-center gap-2" aria-label="Message pages">
          <Button type="button" size="sm" variant="outline" disabled={!current || page === 0}
            onClick={() => setPagination({ round, page: page - 1 })}>Previous</Button>
          <span className="text-xs text-muted-foreground">Page {page + 1} of {pages}</span>
          <Button type="button" size="sm" variant="outline" disabled={!current || page + 1 === pages}
            onClick={() => setPagination({ round, page: page + 1 })}>Next</Button>
        </div>
      ) : null}
    </div>
  );
}
