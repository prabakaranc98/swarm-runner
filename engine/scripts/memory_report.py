"""Summarize recorded live memory and communication activity without model or journal text."""
from collections import Counter
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from swarm_lab.harness.diagnostics import diagnose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=ENGINE/"data/runs.sqlite")
    parser.add_argument("--through-run", required=True)
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro",uri=True)
    db.execute("BEGIN")
    totals, runs_with = Counter(), Counter()
    fields = ("memory_read","memory_write","summaries","inbox_read","messages","tagged_deliveries",
              "single_tagged","single_full","single_no_later_prompt","prompt_ids","excerpt_only","repeat_board_inputs",
              "cited_deliveries","handoffs_in","acknowledged","verified_handoffs","handoffs_accepted","handoffs_cited")
    runs = []
    for run, in db.execute("""SELECT id FROM runs WHERE status IN ('completed','failed','stopped','budget_exhausted')
                              AND json_extract(config_json,'$.provider')!='mock' ORDER BY created_at,id"""):
        metrics = diagnose(db,run)["metrics"]
        counts = {key:metrics[key] for key in fields}
        counts["acceptance_receipts"] = db.execute("""SELECT count(*) FROM traces WHERE run_id=? AND kind='tool_call'
            AND json_extract(payload_json,'$.tool')='handoff_ack' AND json_extract(payload_json,'$.ok')=1
            AND json_extract(payload_json,'$.result.status')='accepted'""",(run,)).fetchone()[0]
        totals.update(counts)
        runs_with.update(key for key,value in counts.items() if value)
        runs.append(run)
        if run == args.through_run:
            break
    else:
        parser.error("Unknown or unfinished live run")
    db.close()
    print(json.dumps(dict(through_run=runs[-1], runs=len(runs), totals=dict(totals),
                          runs_with={key:runs_with[key] for key in totals}),indent=2))


if __name__ == "__main__":
    main()
