import { stanceColor } from "@/lib/lab-format";
import type { AgentState, SwarmMessage } from "@/lib/lab-types";

export function CommGraph({
  agents,
  messages,
}: {
  agents: AgentState[];
  messages: SwarmMessage[];
}) {
  if (agents.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        The communication graph fills in as agents speak.
      </p>
    );
  }

  const size = 320;
  const cx = size / 2;
  const cy = size / 2;
  const radius = agents.length > 40 ? 128 : 118;
  const nodeR = agents.length > 50 ? 4 : agents.length > 20 ? 6 : 9;
  const positions = new Map<string, { x: number; y: number }>();

  agents.forEach((agent, index) => {
    const angle = (Math.PI * 2 * index) / agents.length - Math.PI / 2;
    positions.set(agent.id, {
      x: cx + radius * Math.cos(angle),
      y: cy + radius * Math.sin(angle),
    });
  });

  const edges = messages.flatMap((message) =>
    message.recipients.slice(0, 8).map((recipient) => ({
      id: `${message.id}-${recipient}`,
      from: message.sender,
      to: recipient,
      stance: message.stance,
    })),
  );
  const visibleEdges = edges.slice(-180);

  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      className="h-auto w-full max-w-[420px]"
      role="img"
      aria-label="Communication graph of recent messages"
    >
      {visibleEdges.map((edge) => {
        const from = positions.get(edge.from);
        const to = positions.get(edge.to);
        if (!from || !to) {
          return null;
        }
        return (
          <line
            key={edge.id}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            stroke={edge.stance ? stanceColor(edge.stance) : "#94a3b8"}
            strokeOpacity={0.35}
            strokeWidth={agents.length > 40 ? 0.6 : 1.1}
          />
        );
      })}
      {agents.map((agent) => {
        const point = positions.get(agent.id);
        if (!point) {
          return null;
        }
        return (
          <g key={agent.id}>
            <circle
              cx={point.x}
              cy={point.y}
              r={nodeR}
              fill={stanceColor(agent.stance || "none")}
            >
              <title>
                {agent.id} · {agent.stance}
              </title>
            </circle>
            {agents.length <= 20 ? (
              <text x={point.x} y={point.y - nodeR - 3} textAnchor="middle" className="fill-foreground text-[9px]">
                {agent.id}
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
