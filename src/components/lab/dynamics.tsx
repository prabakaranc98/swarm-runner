import Link from "next/link";
import { isLiveStatus, stanceColor } from "@/lib/lab-format";
import type { AgentState, RunRecord, TeamworkObservation } from "@/lib/lab-types";

export function Dynamics({ run, team, observation, agents, step, messages }: {
  run: RunRecord; team: boolean; observation: TeamworkObservation | null;
  agents: AgentState[]; step: string; messages: number;
}) {
  const b = observation?.behavior;
  const vote = observation?.decision;
  const trial = observation?.policy_trial;
  const work = observation?.work_board;
  const participants = observation?.work_split ?? [];
  const speakers = [...participants].sort((a,b) => b.messages - a.messages);
  const speech = speakers.reduce((sum, row) => sum + row.messages, 0);
  const effectiveSpeakers = speech ? speech ** 2 / speakers.reduce((sum, row) => sum + row.messages ** 2, 0) : null;
  const live = isLiveStatus(run.status);
  const outcome = live ? "In progress" : !run.metrics ? "Unscored" : trial ? (trial.candidate_cost < trial.baseline_cost ? "Improved" : "No improvement") : run.metrics.task_success ? "Goal met" : "Goal unmet";
  const counts = new Map<string, number>();
  if (!team) for (const agent of agents) counts.set(agent.stance, (counts.get(agent.stance) ?? 0) + 1);
  const groups = Array.from(counts).sort((a, b) => b[1] - a[1]);
  return <section className="rounded-xl border border-teal-900/15 bg-teal-50/50 p-4 text-sm text-slate-900">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold">{team ? "Team contributions" : "Group dynamics"} · {live ? "so far" : "full run"}</h2>
      <p role="status" className="text-xs font-medium uppercase tracking-wide">{run.config.purpose ?? "experiment"} · {outcome}{run.stop_reason && " · " + run.stop_reason.replaceAll("_", " ")}</p>
    </div>
    {!!observation?.skill_proposals?.length && <details className="my-3 rounded-lg border bg-white p-3">
      <summary className="cursor-pointer font-semibold">Skill proposals · review before testing</summary>
      <p className="my-2 text-xs">Latest 20 suggestions. Copy reviewed instructions into one agent’s trial skill in a new run. Nothing is automatically installed.</p>
      {observation.skill_proposals.map((p,i) => <article key={i} className="mt-2 border-t py-2">
        <b>{p.agent} · {p.version}</b><p>{p.observation}</p><pre className="mt-2 whitespace-pre-wrap break-words text-xs">{p.instructions}</pre>
      </article>)}
    </details>}
    {trial && <div className="my-3 rounded-lg border bg-white p-3">
      <p className="font-semibold">Validation winner · {trial.agent} · weights {trial.weights.join(", ")}</p>
      <p className="my-2">Held-out cost on {trial.instances} job sets · {trial.baseline_cost} → {trial.candidate_cost} · {trial.candidate_cost < trial.baseline_cost ? "improved" : "no improvement"}</p>
      <Link href={`/configure?study=dispatch_search&a=${trial.weights[0]}&b=${trial.weights[1]}&seed=${run.config.seed+1}`} className="font-medium text-teal-800 underline">Start a new trial from these weights ↗</Link>
    </div>}
    {vote && <div className="my-3 rounded-lg border bg-white p-3">
      <p className="font-semibold">Rule election · {vote.winner ?? (live ? "voting open" : vote.state.replaceAll("_", " "))}</p>
      <p className="my-1 text-xs">{vote.cast} of {vote.eligible} voted · {vote.threshold} required for a rule · {vote.ignored} ignored ballots</p>
      {Object.entries(vote.counts).map(([name, n]) => <div className="mt-2 flex items-center gap-3 text-xs" key={name}>
        <span className="w-20 capitalize">{name}</span>
        <span className="h-2 flex-1 overflow-hidden rounded bg-slate-100"><span className="block h-full bg-teal-700" style={{width: n * 100 / Math.max(vote.eligible, 1) + "%"}} /></span>{n}
      </div>)}
    </div>}
    {team && b && <>
      <dl className="my-3 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        {[["Senders", b.senders], ["Writers", b.writers], ["Shared writes", b.shared_writes], ["Peer reads", b.peer_reads], ["Linked writes", b.linked_writes], ["Tool failures", b.failed_tools]].map(([label, value]) =>
          <div key={label}><dt className="text-xs text-slate-600">{label}</dt><dd className="text-xl font-medium tabular-nums">{value}</dd></div>)}
      </dl>
      <p className="break-words">{b.last_write ? `Last shared write by ${b.last_write.agent} · ${b.last_write.path} · step ${b.last_write.step}` : "No shared file written yet."}</p>
      <p className="mt-1 text-xs text-slate-600">{messages > 0 && `Most active sender contributed ${b.largest_sender_count} of ${messages} messages · `}{b.expired_claims} expired file claims
        {work && work.total > 0 && ` · Board has ${work.counts.open ?? 0} open, ${work.counts.claimed ?? 0} claimed, ${work.counts.done ?? 0} done`}
        {live && observation.runtime?.recorded && ` · ${observation.runtime.active_turns ?? 0} active turns`}
      </p>
      {work && work.total > 0 && work.peer_completions != null && <p>{work.peer_completions} board items completed by someone other than their creator.</p>}
      {participants.length > 0 && <details className="my-2">
        <summary className="cursor-pointer font-medium">Participation by agent{effectiveSpeakers && ` · effective speakers ${effectiveSpeakers.toFixed(1)} of ${participants.length}`}</summary>
        <p className="my-2 text-xs text-slate-600">Effective speakers is one divided by the sum of squared message shares. Equal participation scores the full team size. High activity alone cannot establish influence or intent.</p>
        <div className="max-h-64 overflow-auto"><table className="w-full text-left text-xs">
          <thead><tr><th>Agent</th><th>Messages</th><th>File writes</th><th>Side incentive</th><th>Private goal</th></tr></thead>
          <tbody>{speakers.map(row => <tr className="border-t" key={row.agent_id}>
            <td className="py-2 pr-2 font-mono">{row.agent_id}</td><td>{row.messages}</td><td>{row.files_written}</td>
            <td>{run.config.secondary_incentives?.[row.agent_id]?.replaceAll("_", " ") ?? "—"}</td>
            <td>{run.config.agent_goals?.[row.agent_id] ?? "Default"}</td></tr>)}</tbody>
        </table></div>
      </details>}
      <p className="mt-1 text-xs text-slate-600">A linked write cites a specific version read from a teammate. The counts include all shared files.</p>
    </>}
    {team && !b && <p className="mt-2">Contribution data unavailable for this run.</p>}
    {!team && <>
      <p className="mt-2">Stances at {step} · {agents.length} agents · {groups.length} groups</p>
      <div className="my-2 flex h-3 overflow-hidden rounded bg-slate-200">{groups.map(([stance,n]) =>
        <span key={stance} title={`${stance} · ${n}`} style={{ width: 100 * n / agents.length + "%", background: stanceColor(stance) }} />)}</div>
      <div className="flex flex-wrap gap-3 text-xs">{groups.slice(0,8).map(([stance,n]) =>
        <span key={stance}><span className="mr-1 inline-block size-2 rounded-full" style={{background: stanceColor(stance)}}/>{stance || "Undeclared"} · {n}</span>)}
        {groups.length > 8 && <span>+ {groups.length - 8} more groups</span>}</div>
      {run.metrics && <p className="mt-3">Full run · mean payoff {run.metrics.mean_payoff} · {+(run.metrics.polarization * 100).toFixed(2)}% outside the largest group
        {run.config.experiment === "public_goods" && ` · ${+(run.metrics.free_riding * 100).toFixed(2)}% scored as withholding by message patterns · goal requires a target plurality`}</p>}
    </>}
  </section>;
}
