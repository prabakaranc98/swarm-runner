import Link from "next/link";
import results from "../../../docs/evaluations/mpg-results.json";
import ledger from "../../../docs/evaluations/live-mpg.json";
import slots from "../../../docs/evaluations/live-slots.json";
import parallel from "../../../docs/evaluations/parallel.json";

const stages = ["Initial attempt","Action format","Short batches and turn budget","Shared validation ranking"];

export function ForecastResults({ids}:{ids:Set<string>}) {
  const rows = results.filter(r=>ids.has(r.id));
  if (!rows.length) return null;
  return <section id="forecast" className="min-w-0 scroll-mt-20 rounded-xl border p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="font-semibold">Can ten agents forecast fuel economy?</h2>
      <Link href="/configure?study=fuel_economy" className="text-sm underline">New trial</Link>
    </div>
    <p className="my-2 max-w-3xl text-sm text-muted-foreground">Four runs with the same split, goals and team of Luna, Flash, Nano and Large. The models choose features, regularization and interval width. The host fits ridge regression and tests only the validation leader on 60 later cars.</p>
    <div className="overflow-x-auto">
      <table className="w-full whitespace-nowrap text-left text-sm tabular-nums">
        <thead><tr>{["Runtime changes","Invalid replies","Distinct fits","Submissions","Messages","Team report","Test score","Coverage","Replay"].map(h=>
          <th className="p-2 font-medium" key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map(row=>{
          const r=ledger.runs.find(item=>item.id===row.id);
          return <tr className="border-t" key={row.id}>
            <td className="p-2">{stages[results.indexOf(row)]}</td>
            <td className="p-2">{r?.invalid} / {r?.prompts}</td>
            <td className="p-2">{row.distinct_fits}</td>
            <td className="p-2">{row.models.length}</td>
            <td className="p-2">{r?.messages??0}</td>
            <td className="p-2">{!row.report?"Missing":row.report.split("\n").some(line=>line.trim()==="Selected "+row.models[0]?.agent+" at "+row.models[0]?.validation.objective.toFixed(5))?"Leader named":"Check selection"}</td>
            <td className="p-2">{row.test?.objective.toFixed(3)??"—"}</td>
            <td className="p-2">{row.test?(100*row.test.coverage).toFixed(1)+"%":"—"}</td>
            <td className="p-2"><Link href={"/runs/"+row.id+"#work"} className="underline">Activity</Link> · <Link href={"/runs/"+row.id+"#artifacts"} className="underline">Results</Link></td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p className="mt-2 text-xs text-muted-foreground">Lower score wins. Weight and year reference 6.125. Target coverage 90%. A model can score well even when the team fails to deliver a report. One trial per version and the same test period across trials.</p>
    <div className="mt-4 border-t pt-3">
      <h3 className="font-semibold">Four slots or ten?</h3>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">{slots.runs.filter(r=>ids.has(r.id)).map(r=>{
        const t=parallel.find(a=>a.id===r.id);
        return t && <Link key={r.id} href={"/runs/"+r.id+"#work"} className="rounded-lg bg-muted p-3 text-sm hover:underline">
          <b>{t.peak_calls} concurrent calls · {r.seconds.toFixed(2)} s elapsed</b>
          <p className="text-xs">{(100*t.occupancy).toFixed(1)}% slot use · {t.max_queue_ms<1000?t.max_queue_ms+" ms":(t.max_queue_ms/1000).toFixed(2)+" s"} longest queue · {r.policy_trial.candidate_cost.toFixed(2)} held-out cost</p>
        </Link>;
      })}</div>
      <p className="mt-2 text-xs text-muted-foreground">Separate scheduling problem, same ten-agent mix. Open Parallel execution on a run to inspect each turn.</p>
    </div>
  </section>;
}
