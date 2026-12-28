import { ScrollArea } from "@/components/ui/scroll-area";
import { stanceColor } from "@/lib/lab-format";
import type { SwarmMessage } from "@/lib/lab-types";

export function MessageStream({
  messages,
  emptyLabel,
}: {
  messages: SwarmMessage[];
  emptyLabel: string;
}) {
  if (messages.length === 0) {
    return <p className="text-sm text-muted-foreground">{emptyLabel}</p>;
  }

  return (
    <ScrollArea className="h-72 rounded-lg border">
      <ol className="flex flex-col gap-2 p-3">
        {messages.map((message) => (
          <li key={message.id} className="rounded-md bg-muted/50 px-2.5 py-2">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
              <span className="font-mono">r{message.round}</span>
              <span className="font-mono text-foreground">{message.sender}</span>
              <span>→ {message.recipients.length} heard</span>
              {message.stance ? (
                <span
                  className="rounded-full px-1.5 py-0.5 text-[10px] font-medium text-white"
                  style={{ backgroundColor: stanceColor(message.stance) }}
                >
                  {message.stance}
                </span>
              ) : null}
            </div>
            <p className="mt-1 text-sm leading-5">{message.text}</p>
          </li>
        ))}
      </ol>
    </ScrollArea>
  );
}
