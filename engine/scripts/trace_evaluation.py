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


def score_run(db, run, rules):
    report = diagnose(db, run)
    from swarm_lab.harness.goal_audit import goal_audit
    config, goal = db.execute("""SELECT config_json,json_extract(t.payload_json,'$.common_goal')
        FROM runs r LEFT JOIN teamwork_artifacts t ON r.id=t.run_id WHERE r.id=?""", (run,)).fetchone()
    if goal:
        report["coordination"] = goal_audit(db, run, json.loads(config), goal)
        report["metrics"].update({k:v for k,v in report["coordination"].items() if type(v) is int})
    row = db.execute("""SELECT status,budget_json,metrics_json,
        json_extract(t.payload_json, '$.acceptance'), json_extract(t.payload_json, '$.objective_result'),
        json_extract(t.payload_json, '$.contribution_report') FROM runs r
        LEFT JOIN teamwork_artifacts t ON r.id=t.run_id WHERE r.id=?""", (run,)).fetchone()
    budget, result, gate, objective, contributions = [json.loads(raw or "{}") for raw in row[1:]]
    checks = gate.get("checks") or []
    report["metrics"].update(
        completed=int(row[0] == "completed"), task_success=result.get("task_success"),
        estimated_usd=budget.get("cost_usd"), unknown_usd=budget.get("cost_unknown"),
        peer_accepted=gate.get("accepted"),
        objective_passed=objective.get("passed"), objective_value=objective.get("value"),
        objective_baseline=objective.get("baseline"),
        required_contributors=contributions.get("minimum"), verified_contributors=contributions.get("submitted"),
        contributions_met=contributions.get("met"),
        missing_files=sum(c["state"] == "missing" for c in checks) if checks else None,
        approved_files=sum(c["state"] == "approved" for c in checks) if checks else None,
    )
    report["checks"] = assess(report["metrics"], rules)
    return report


def compare(db, baseline, candidate, reports):
    """Describe observed changes. A matched config alone cannot establish causality."""
    configs = [json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
               for run in (baseline,candidate)]
    if configs[0]["experiment"] != configs[1]["experiment"]:
        raise ValueError("Compare runs of the same study")
    before, after = [next(item for item in reports if item["id"] == run) for run in (baseline,candidate)]
    differences = sorted(k for k in set(configs[0]) | set(configs[1]) if configs[0].get(k) != configs[1].get(k))
    changes = []
    for old, new in zip(before["checks"],after["checks"], strict=True):
        changes.append(dict(metric=new["metric"], before=old["observed"], after=new["observed"],
                            previous=old["state"], current=new["state"], op=new["op"], target=new["value"]))
    return dict(baseline=baseline,candidate=candidate,changed_config_fields=differences,changes=changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="Defaults to all terminal live runs")
    parser.add_argument("--db", type=Path, default=ENGINE / "data/runs.sqlite")
    parser.add_argument("--rules", type=Path, help="JSON array of metric, op, value objects")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--compare", action="store_true", help="Compare rule outcomes in baseline and candidate order")
    parser.add_argument("--enforce", action="store_true", help="Exit 1 on failed or unscored checks (candidate only for --compare)")
    parser.add_argument("--plan", type=Path, help="Also measure current shared files against a study plan")
    parser.add_argument("--workspaces", type=Path, help="Run directories, default next to the database")
    args = parser.parse_args()
    rules = json.loads(args.rules.read_text()) if args.rules else []
    if (args.enforce or args.compare) and not rules:
        parser.error("Provide a non-empty --rules file")
    if args.compare and (len(args.ids) != 2 or len(set(args.ids)) != 2):
        parser.error("Specify distinct baseline and candidate IDs")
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
        report = score_run(db, run, rules)
        if constraints.get(study):
            root = (args.workspaces or args.db.parent / "workspaces").resolve()
            shared = root / run / "shared"
            if shared.parent.parent != root or shared.resolve() != shared or not shared.is_dir():
                parser.error("Missing or invalid shared workspace")
            workspace = Workspace(shared, initialize=False)
            def read(path):
                target = workspace.resolve(path)
                if target != shared / path:
                    raise ValueError("Invalid shared submission path")
                return target.read_text(encoding="utf-8") if target.is_file() else None
            criteria = getattr(get_teamwork_plugin(study), "criteria", {})
            report["current_file_checks"] = check_outputs(criteria, read, constraints[study])
        stops[reason or status] += 1
        for f in report["findings"]:
            key = f'{f["level"]} · {f["layer"]} · {f["code"]}'
            counts[key] += f["count"]
            affected[key] += 1
        reports.append(dict(id=run, study=study, status=status, stop=reason, **report))
    output = {"runs": len(reports), "stops": stops, "findings": [
        {"finding": key, "occurrences": n, "runs": affected[key]} for key, n in counts.most_common()]}
    if not args.summary:
        output["reports"] = reports
    if args.compare:
        output["comparison"] = compare(db, *args.ids, reports)
    db.close()
    selected = [report for report in reports if not args.compare or report["id"] == args.ids[-1]]
    if rules:
        output["checks_passed"] = bool(selected) and all(
            c["state"] == "pass" for report in selected for c in report["checks"])
    print(json.dumps(output, indent=2, allow_nan=False))
    if args.enforce and not output["checks_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
