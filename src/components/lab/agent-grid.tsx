"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { stanceColor } from "@/lib/lab-format";
import type { AgentState } from "@/lib/lab-types";
import { cn } from "@/lib/utils";

export function AgentGrid({
  agents,
  selectedId,
  onSelect,
}: {
  agents: AgentState[];
  selectedId?: string | null;
  onSelect?: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  if (agents.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Agent states appear once the first snapshot is stored.
      </p>
    );
  }

  const dense = agents.length > 20;
  const paginated = agents.length > 100;
  const needle = query.trim().toLowerCase();
  const filtered = paginated && needle ? agents.filter((agent) => agent.id.toLowerCase().includes(needle)) : agents;
  const pageSize = 100;
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const visible = paginated ? filtered.slice(currentPage * pageSize, (currentPage + 1) * pageSize) : filtered;

  return (
    <div className="grid gap-3">
    {paginated ? (
      <div className="flex flex-wrap items-center gap-2">
        <Input
          className="min-w-28 flex-1"
          value={query}
          aria-label="Filter agents by ID"
          placeholder="Agent ID"
          onChange={(event) => { setQuery(event.target.value); setPage(0); }}
        />
        <span className="text-xs tabular-nums text-muted-foreground" aria-live="polite">
          {visible.length ? `${currentPage * pageSize + 1}–${currentPage * pageSize + visible.length} of ${filtered.length}` : "No matching agents"}
        </span>
        <Button variant="outline" size="sm" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous agents</Button>
        <Button variant="outline" size="sm" disabled={currentPage === pageCount - 1} onClick={() => setPage(currentPage + 1)}>Next agents</Button>
      </div>
    ) : null}
    <div
      className={cn(
        "grid gap-1.5",
        agents.length <= 8
          ? "grid-cols-3 sm:grid-cols-4"
          : agents.length <= 20
            ? "grid-cols-4 sm:grid-cols-5"
            : agents.length <= 50
              ? "grid-cols-8 sm:grid-cols-10"
              : "grid-cols-10 sm:grid-cols-12",
      )}
    >
      {visible.map((agent) => {
        const color = stanceColor(agent.stance || "none");
        return (
          <button
            key={agent.id}
            type="button"
            onClick={() => onSelect?.(agent.id)}
            title={`${agent.id} · ${agent.stance} · ${agent.role}`}
            className={cn(
              "rounded-md border text-left transition-shadow",
              dense ? "aspect-square p-0" : "p-2",
              selectedId === agent.id ? "ring-2 ring-foreground" : "hover:ring-1",
            )}
            style={{ backgroundColor: `${color}22`, borderColor: color }}
          >
            {dense ? (
              <span className="sr-only">
                {agent.id} {agent.stance}
              </span>
            ) : (
              <>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {agent.id}
                </div>
                <div className="truncate text-xs font-medium">{agent.stance}</div>
              </>
            )}
          </button>
        );
      })}
    </div>
    </div>
  );
}
