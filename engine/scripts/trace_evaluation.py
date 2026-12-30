"""Replay recorded live runs. No provider requests, model text or private file contents."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
import sys

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from swarm_lab.harness.diagnostics import assess, diagnose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="Defaults to all terminal live runs")
    parser.add_argument("--db", type=Path, default=ENGINE / "data/runs.sqlite")
    parser.add_argument("--rules", type=Path, help="JSON array of metric, op, value objects")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--plan", type=Path, help="Also measure current shared files against a study plan")
    parser.add_argument("--workspaces", type=Path, help="Run directories, default next to the database")
    args = parser.parse_args()
    rules = json.loads(args.rules.read_text()) if args.rules else []
    constraints = {}
    if args.plan:
        from swarm_lab.harness.output_constraints import OutputConstraint, check_outputs
        from swarm_lab.experiments.registry import get_teamwork_plugin
        from swarm_lab.harness.workspace import Workspace
        plans = json.loads(args.plan.read_text())
        for plan in plans if isinstance(plans, list) else [plans]:
            study = plan["experiment"]
            sizes = [OutputConstraint.model_validate(rule) for rule in plan.get("output_constraints", [])]
            if constraints.setdefault(study, sizes) != sizes:
                parser.error("Ambiguous output rules for a study")
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("BEGIN")
    rows = db.execute("""SELECT id,status,stop_reason,json_extract(config_json,'$.experiment')
        FROM runs WHERE json_extract(config_json,'$.provider') != 'mock'
        AND status IN ('completed','failed','stopped','budget_exhausted') ORDER BY created_at""").fetchall()
    if set(args.ids) - {row[0] for row in rows}:
        parser.error("Unknown, scripted or unfinished run")
    reports = []
    counts, affected, stops = Counter(), Counter(), Counter()
    for run, status, reason, study in rows:
        if args.ids and run not in args.ids:
            continue
        report = diagnose(db, run)
        checks = assess(report["metrics"], rules)
        if constraints.get(study):
            root = (args.workspaces or args.db.parent / "workspaces").resolve()
            shared = (root / run / "shared").resolve()
            if shared.parent.parent != root or not shared.is_dir():
                parser.error("Missing or invalid shared workspace")
            workspace = Workspace(shared, initialize=False)
            def read(path):
                target = workspace.resolve(path)
                return target.read_text(encoding="utf-8") if target.is_file() else None
            criteria = getattr(get_teamwork_plugin(study), "criteria", {})
            report["current_file_checks"] = check_outputs(criteria, read, constraints[study])
        stops[reason or status] += 1
        for f in report["findings"]:
            key = f'{f["level"]} · {f["layer"]} · {f["code"]}'
            counts[key] += f["count"]
            affected[key] += 1
        reports.append(dict(id=run, study=study, status=status, stop=reason, checks=checks, **report))
    db.close()
    output = {"runs": len(reports), "stops": stops, "findings": [
        {"finding": key, "occurrences": n, "runs": affected[key]} for key, n in counts.most_common()]}
    if not args.summary:
        output["reports"] = reports
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
