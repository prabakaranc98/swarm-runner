"use client";

import { CommGraph } from "@/components/lab/comm-graph";
import type { AgentState, SwarmMessage, TeamworkObservation } from "@/lib/lab-types";

type WorkGraph = NonNullable<TeamworkObservation["work_graph"]>;
type TalkOverTime = NonNullable<TeamworkObservation["communication_over_time"]>;
type WorkTime = NonNullable<TeamworkObservation["agent_work_time"]>;

export function ObservabilityPanel({
  agents,
  messages,
  round,
  observation,
}: {
  agents: AgentState[];
  messages: SwarmMessage[];
  round: number;
  observation: TeamworkObservation | null;
}) {
  const workGraph = observation?.work_graph ?? graphFromMessages(agents, messages);
  const talk = observation?.communication_over_time ?? talkFromMessages(agents, messages);
  const workTime = observation?.agent_work_time ?? timeFromMessages(agents, messages);
  const roundMessages = messages.filter((message) => message.round === round);
  const maxMessages = Math.max(1, ...talk.rounds.map((item) => item.messages));
  const maxTime = Math.max(1, ...workTime.agents.map((item) => item.duration_ms));

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Work graph</h3>
        <p className="text-sm text-muted-foreground">
          Who used which tool, wrote which file, met, handed work off, or spoke.
        </p>
        <WorkGraphView graph={workGraph} />
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">Communication over time</h3>
        <p className="text-sm text-muted-foreground">
          Each bar is one round. The graph below is round {round}.
        </p>
        {talk.rounds.length === 0 ? (
          <p className="text-sm text-muted-foreground">No messages yet.</p>
        ) : (
          <div className="flex h-24 items-end gap-1">
            {talk.rounds.map((item) => (
              <div key={item.round} className="flex min-w-4 flex-1 flex-col items-center gap-1">
                <div
                  className={`w-full rounded-sm ${item.round === round ? "bg-foreground" : "bg-muted-foreground/50"}`}
                  style={{ height: `${Math.max(8, (item.messages / maxMessages) * 72)}px` }}
                  title={`Round ${item.round}: ${item.messages} messages, ${item.meetings} meetings, ${item.handoffs} handoffs`}
                />
                <span className="text-[10px] text-muted-foreground">{item.round}</span>
              </div>
            ))}
          </div>
        )}
        <CommGraph agents={agents} messages={roundMessages} />
      </section>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-medium">How long each agent worked</h3>
        <p className="text-sm text-muted-foreground">
          {workTime.source === "turn"
            ? "Turn time recorded while each agent worked."
            : "Turn time was not stored on this run, so the bars use recorded latency."}
        </p>
        {workTime.agents.length === 0 ? (
          <p className="text-sm text-muted-foreground">No work time yet.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {workTime.agents.map((row) => (
              <li key={row.agent_id} className="grid grid-cols-[4.5rem_1fr_4.5rem] items-center gap-2 text-xs">
                <span className="font-mono">{row.agent_id}</span>
                <span className="h-2 rounded-sm bg-muted">
                  <span
                    className="block h-2 rounded-sm bg-foreground/80"
                    style={{ width: `${Math.max(2, (row.duration_ms / maxTime) * 100)}%` }}
                  />
                </span>
                <span className="text-right text-muted-foreground">{formatMs(row.duration_ms)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function WorkGraphView({ graph }: { graph: WorkGraph }) {
  const agents = graph.nodes.filter((node) => node.kind === "agent");
  const workNodes = new Map(graph.nodes.filter((node) => node.kind !== "agent").map((node) => [node.id, node]));
  const work = pickWorkNodes(agents, graph.edges, workNodes);
  if (agents.length === 0) {
    return <p className="text-sm text-muted-foreground">The work graph fills in as agents act.</p>;
  }
  const width = 520;
  const height = Math.max(220, Math.max(agents.length, work.length) * 22 + 24);
  const left = 70;
  const right = width - 150;
  const agentY = (index: number) => 20 + index * ((height - 32) / Math.max(agents.length, 1));
  const workY = (index: number) => 20 + index * ((height - 32) / Math.max(work.length, 1));
  const positions = new Map<string, { x: number; y: number }>();
  agents.forEach((node, index) => positions.set(node.id, { x: left, y: agentY(index) }));
  work.forEach((node, index) => positions.set(node.id, { x: right, y: workY(index) }));
  const visible = graph.edges.filter((edge) => positions.has(edge.from) && positions.has(edge.to));

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full" role="img" aria-label="Work graph of who did what">
      {visible.map((edge) => {
        const from = positions.get(edge.from);
        const to = positions.get(edge.to);
        if (!from || !to) {
          return null;
        }
        return (
          <line
            key={`${edge.from}-${edge.to}-${edge.kind}`}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            stroke="#64748b"
            strokeOpacity={0.35}
            strokeWidth={Math.min(3, 0.6 + edge.count * 0.3)}
          />
        );
      })}
      {agents.map((node) => {
        const point = positions.get(node.id);
        if (!point) {
          return null;
        }
        return (
          <g key={node.id}>
            <circle cx={point.x} cy={point.y} r={5} fill="#0f172a" />
            <text x={point.x - 10} y={point.y + 3} textAnchor="end" className="fill-foreground text-[10px]">
              {node.label}
            </text>
          </g>
        );
      })}
      {work.map((node) => {
        const point = positions.get(node.id);
        if (!point) {
          return null;
        }
        return (
          <g key={node.id}>
            <rect x={point.x - 4} y={point.y - 4} width={8} height={8} fill="#334155" />
            <text x={point.x + 10} y={point.y + 3} className="fill-foreground text-[10px]">
              {node.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function pickWorkNodes(
  agents: { id: string }[],
  edges: { from: string; to: string; count: number }[],
  workNodes: Map<string, { id: string; kind: string; label: string }>,
) {
  const chosen: { id: string; kind: string; label: string }[] = [];
  const seen = new Set<string>();
  const ranked = [...edges].sort((a, b) => b.count - a.count);
  for (const agent of agents) {
    const edge = ranked.find((item) => item.from === agent.id && workNodes.has(item.to) && !seen.has(item.to));
    const node = edge ? workNodes.get(edge.to) : undefined;
    if (node) {
      chosen.push(node);
      seen.add(node.id);
    }
  }
  for (const edge of ranked) {
    if (chosen.length >= 24) {
      break;
    }
    const node = workNodes.get(edge.to);
    if (node && !seen.has(node.id)) {
      chosen.push(node);
      seen.add(node.id);
    }
  }
  return chosen;
}

function graphFromMessages(agents: AgentState[], messages: SwarmMessage[]): WorkGraph {
  return {
    nodes: agents.map((agent) => ({ id: agent.id, kind: "agent", label: agent.id })),
    edges: messages.flatMap((message) =>
      message.recipients.slice(0, 8).map((recipient) => ({
        from: message.sender,
        to: recipient,
        kind: "said",
        count: 1,
      })),
    ),
  };
}

function talkFromMessages(agents: AgentState[], messages: SwarmMessage[]): TalkOverTime {
  const rounds = new Map<number, { messages: number; speakers: Set<string> }>();
  for (const message of messages) {
    const row = rounds.get(message.round) ?? { messages: 0, speakers: new Set<string>() };
    row.messages += 1;
    row.speakers.add(message.sender);
    rounds.set(message.round, row);
  }
  return {
    agents: agents.map((agent) => agent.id),
    rounds: [...rounds.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([round, row]) => ({
        round,
        messages: row.messages,
        meetings: 0,
        handoffs: 0,
        speakers: [...row.speakers],
        edges: [],
      })),
  };
}

function timeFromMessages(agents: AgentState[], messages: SwarmMessage[]): WorkTime {
  return {
    source: "latency",
    agents: agents.map((agent) => {
      const own = messages.filter((message) => message.sender === agent.id);
      const duration = own.reduce((sum, message) => sum + (message.latency_ms || 0), 0);
      return { agent_id: agent.id, duration_ms: duration, rounds: [] };
    }),
  };
}

function formatMs(value: number): string {
  if (value >= 1000) {
    return `${(value / 1000).toFixed(1)} s`;
  }
  return `${Math.round(value)} ms`;
}
