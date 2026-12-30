import Link from "next/link";
import campaign from "../../../docs/evaluations/live-release.json";

export function ExperimentResults({ ids }: {ids: Set<string>}) {
  const trials = campaign.runs.filter(row=>row.policy_trial && ids.has(row.id));
  if (!trials.length) return null;
  return <section className="min-w-0 rounded-xl border p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="font-semibold">Does more work improve the solution?</h2>
      <Link className="text-sm underline" href="/configure?study=dispatch_search">New scheduling trial</Link>
    </div>
    <p className="my-2 max-w-3xl text-sm text-muted-foreground">Release study · GPT-6 Luna · seed 7 · lower scheduling cost wins. Each team submitted policies independently. A fixed evaluator selected the best validation score and tested that policy on the same 12 unseen job sets.</p>
    <div className="overflow-x-auto">
      <table className="w-full whitespace-nowrap text-left text-sm tabular-nums">
        <thead><tr>{["Run", "Agents", "Steps", "Schedule", "Calls", "Tokens", "Time", "Held-out cost", "vs baseline"].map(h=>
          <th key={h} className="px-2 py-2 font-medium">{h}</th>)}</tr></thead>
        <tbody>{trials.map(row=>{
          const trial=row.policy_trial!;
          const delta=100*(trial.candidate_cost/trial.baseline_cost-1);
          return <tr className="border-t" key={row.id}>
            <td className="p-2"><Link className="font-mono underline" href={"/runs/"+row.id+"#work"}>{row.id.slice(0,8)}</Link></td>
            <td className="p-2">{row.n}</td><td className="p-2">{row.steps}</td>
            <td className="p-2">{row.schedule}</td>
            <td className="p-2">{Object.values(row.attempts).reduce<number>((a,b)=>a+(b??0),0)}</td>
            <td className="p-2">{row.tokens.toLocaleString()}</td>
            <td className="p-2">{row.seconds?.toFixed(1)} s</td>
            <td className="p-2">{trial.candidate_cost.toFixed(1)}</td>
            <td className={delta < 0 ? "p-2 font-medium text-teal-800" : "p-2 font-medium text-amber-800"}>{delta>0?"+":""}{delta.toFixed(1)}%</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p className="mt-2 text-xs text-muted-foreground">Baseline 2,307. One run per condition with unequal token use. These teams sent zero messages. Parallel exploration can produce a better candidate without any collective decision.</p>
  </section>;
}
