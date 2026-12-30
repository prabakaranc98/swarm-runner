"""Audit an abandoned synchronized team. Never retry calls or rewrite its submissions."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.registry import is_teamwork_experiment
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.manager import utc_now
from swarm_lab.harness.study_scheduler import lock_study
from swarm_lab.harness.types import RunConfig


def recover_usage(config, attempts):
    """Use the host's reservation once per dispatch. Unknown estimates are separate from reported charges."""
    budget = Budget(config)
    pending = {}
    seen, settled = set(), set()
    for entry in attempts:
        state = entry["state"]
        if state not in ("dispatch", "settled"):
            continue
        key = entry["attempt_id"]
        if state == "dispatch":
            if key in seen:
                raise ValueError("Duplicate dispatch identity")
            seen.add(key)
            pending[key] = entry
        else:
            if key in settled:
                raise ValueError("Duplicate settlement")
            settled.add(key)
            original = pending.pop(key, None)
            if not original or any(entry.get(k) != original.get(k) for k in ("agent_id", "turn_id", "model")):
                raise ValueError("Unmatched settlement")
            if entry["usage"] == "reported":
                budget.record(entry["input_tokens"] + entry["output_tokens"], entry["reported_usd"],
                              entry.get("reported_model") or original["model"])
            else:
                pending[key] = original
            if entry.get("bound_violated"):
                budget.violate_bound()
    budget.unknown_attempts = len(pending)
    budget.tokens_unknown = sum(item["reserved_tokens"] for item in pending.values())
    budget.cost_unknown = round(sum(item["reserved_usd"] for item in pending.values()), 8)
    return budget.snapshot(), len(seen)


def audit(db, workspaces, run, *, close=False, confirmed_legacy=False):
    if not run or Path(run).name != run or run.startswith("."):
        raise ValueError("Invalid identity")
    root = workspaces / run
    if root.is_symlink() or (root / ".study.lock").is_symlink():
        raise ValueError("Invalid ownership directory")
    legacy = not (root / ".study.lock").is_file()
    if legacy and close and not confirmed_legacy:
        raise ValueError("Legacy run has no ownership lock. Independently verify that its worker exited first.")
    with (nullcontext() if legacy else lock_study(root, create=False)), db:
        db.execute("BEGIN IMMEDIATE" if close else "BEGIN")
        row = db.execute("SELECT config_json,status,finished_at,budget_json FROM runs WHERE id=?", (run,)).fetchone()
        if not row or row[1] not in ("running","stopping") or row[2] is not None:
            raise ValueError("Only open round work can be reconciled")
        config = RunConfig.model_validate_json(row[0])
        if config.scheduling != "rounds" or not is_teamwork_experiment(config.experiment):
            raise ValueError("Use study recovery for independent schedules")
        attempts = [json.loads(x[0]) for x in db.execute(
            "SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt' ORDER BY seq", (run,))]
        snapshot, count = recover_usage(config, attempts)
        if config.provider != "mock":
            reported = {e["attempt_id"] for e in attempts if e["state"] == "settled" and e["usage"] == "reported"}
            replies = db.execute("SELECT json_extract(payload_json,'$.attempt_id') FROM events "
                                 "WHERE run_id=? AND kind='reply'", (run,))
            if not count or any(key not in reported for key, in replies):
                raise ValueError("Incomplete attempt journal. Do not replace prior usage.")
        prior = json.loads(row[3] or "{}")
        if any(getattr(snapshot, key) < prior.get(key, 0) for key in
               ("cost_usd", "tokens_used", "cost_unknown", "tokens_unknown", "unknown_attempts")):
            raise ValueError("Recovered usage is lower than recorded usage")
        if prior.get("exhausted"):
            snapshot = snapshot.model_copy(update={"exhausted":True, "reason":prior.get("reason")})
        result = dict(run=run, dispatches=count, legacy=legacy, budget=snapshot.model_dump(), closed=close)
        if close:
            when = utc_now()
            message = "Round worker exited before finalization. Unsettled dispatches retain their estimated reservations."
            db.execute("""UPDATE runs SET status='failed', stop_reason='worker_interrupted',
                       finished_at=?, error=?, budget_json=? WHERE id=?""",
                       (when, message, snapshot.model_dump_json(), run))
            payload = dict(result, status="failed", stop_reason="worker_interrupted", error=message)
            db.execute("""INSERT INTO events(run_id,seq,ts,kind,payload_json)
                        SELECT ?,COALESCE(MAX(seq),0)+1,?,'run_failed',? FROM events WHERE run_id=?""",
                       (run, when, json.dumps(payload), run))
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--close", action="store_true", help="Record an interrupted failure and its usage")
    parser.add_argument("--legacy-worker-verified-exited", action="store_true",
                        help="Only for a pre-lock run whose worker is independently confirmed gone")
    args = parser.parse_args()
    settings = get_settings()
    path = Path(settings.swarm_db_path).resolve()
    root = Path(settings.swarm_workspace_path)
    if not root.is_absolute():
        root = path.parent / "workspaces"
    connection = sqlite3.connect(path.as_uri() + ("?mode=rw" if args.close else "?mode=ro"), uri=True)
    try:
        print(json.dumps(audit(connection, root, args.run, close=args.close,
                               confirmed_legacy=args.legacy_worker_verified_exited), indent=2))
    finally:
        connection.close()
