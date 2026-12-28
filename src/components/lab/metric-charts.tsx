import { stanceColor } from "@/lib/lab-format";
import type { AgentSnapshot, SwarmMessage } from "@/lib/lab-types";

function stanceCounts(agents: AgentSnapshot["agents"]): [string, number][] {
  const counts = new Map<string, number>();
  for (const agent of agents) {
    counts.set(agent.stance, (counts.get(agent.stance) ?? 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1]);
}

export function MetricCharts({
  snapshots,
  messages,
  currentRound,
}: {
  snapshots: AgentSnapshot[];
  messages: SwarmMessage[];
  currentRound: number;
}) {
  const visible = snapshots.filter((snapshot) => snapshot.round <= currentRound);
  if (visible.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Metric charts appear after the first round snapshot.
      </p>
    );
  }

  const volume = visible.map((snapshot) => ({
    round: snapshot.round,
    count: messages.filter((message) => message.round === snapshot.round).length,
  }));
  const maxVolume = Math.max(1, ...volume.map((item) => item.count));
  const latest = visible[visible.length - 1];
  const latestCounts = stanceCounts(latest.agents);
  const total = Math.max(1, latest.agents.length);

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div>
        <p className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Stance share at round {latest.round}
        </p>
        <div className="flex h-4 overflow-hidden rounded-full bg-muted">
          {latestCounts.map(([stance, count]) => (
            <div
              key={stance}
              title={`${stance}: ${count}`}
              style={{
                width: `${(count / total) * 100}%`,
                backgroundColor: stanceColor(stance),
              }}
            />
          ))}
        </div>
        <ul className="mt-2 flex flex-wrap gap-2 text-xs">
          {latestCounts.slice(0, 8).map(([stance, count]) => (
            <li key={stance} className="flex items-center gap-1.5">
              <span
                className="size-2 rounded-full"
                style={{ backgroundColor: stanceColor(stance) }}
              />
              {stance} · {count}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <p className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Messages per round
        </p>
        <div className="flex h-28 items-end gap-1">
          {volume.map((item) => (
            <div
              key={item.round}
              className="flex h-full flex-1 flex-col items-center justify-end gap-1"
            >
              <div
                className="w-full rounded-t bg-primary/80"
                style={{
                  height: `${Math.max(item.count === 0 ? 0 : 8, (item.count / maxVolume) * 88)}px`,
                }}
                title={`Round ${item.round}: ${item.count} messages`}
              />
              <span className="text-[10px] text-muted-foreground">{item.round}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="lg:col-span-2">
        <p className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Unique stances by round
        </p>
        <StanceSparkline snapshots={visible} />
      </div>
    </div>
  );
}

function StanceSparkline({ snapshots }: { snapshots: AgentSnapshot[] }) {
  const width = 320;
  const height = 72;
  const values = snapshots.map((snapshot) => stanceCounts(snapshot.agents).length);
  const max = Math.max(1, ...values);
  const points = values
    .map((value, index) => {
      const x = values.length === 1 ? width / 2 : (index / (values.length - 1)) * width;
      const y = height - (value / max) * (height - 8) - 4;
      return `${x},${y}`;
    })
    .join(" ");

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-20 w-full" role="img">
      <polyline
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        points={points}
        className="text-primary"
      />
    </svg>
  );
}
