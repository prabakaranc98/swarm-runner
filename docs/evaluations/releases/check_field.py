"""Independent offline check of four original Sonnet submissions. Requires NumPy."""
from contextlib import closing
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sqlite3
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine/scripts"))
from verify_mpg import verify


def check(valid, reason):
    if not valid:
        raise ValueError(reason)


def cost(split, key):
    # Independent implementation using each job's prefix completion time.
    scores = []
    for case in range(12):
        rng = random.Random(f"dispatch-v1/{split}/{case}")
        jobs = sorted([(rng.randint(1, 16), rng.randint(1, 9)) for _ in range(10)], key=key)
        scores.append(sum(weight * sum(d for d, _ in jobs[:i+1]) for i, (_, weight) in enumerate(jobs)))
    return round(mean(scores), 3)


def regrade(directory, study, sharing):
    with closing(sqlite3.connect((directory / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        (run, cfg, status, metrics, obs), = db.execute(
            "SELECT id,config_json,status,metrics_json,payload_json FROM runs JOIN teamwork_artifacts ON id=run_id")
        config, result, saved = map(json.loads, (cfg, metrics, obs))
        check(re.fullmatch("[0-9a-f]{32}", run) and config["experiment"] == study and
              config["context_policy"]["share_trials"] == sharing, "Wrong trial")
        models = set(db.execute("""SELECT DISTINCT json_extract(payload_json,'$.provider'),
            json_extract(payload_json,'$.model') FROM events WHERE run_id=? AND kind='reply'""", (run,)))
        check(models == {("anthropic", "claude-sonnet-5-6")}, "Wrong reply model")
        writes = {}
        for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='file_write' ORDER BY seq", (run,)):
            row = json.loads(raw)
            if row.get("scope") == "shared":
                writes[row["path"]] = row

    def read(path, actor=None):
        file = directory / "workspaces" / run / "shared" / path
        check(file.resolve() == file, "Unexpected file link")
        data = file.read_bytes()
        check(sha256(data).hexdigest() == writes[path]["sha256"], "Changed submission")
        check(actor is None or writes[path]["agent_id"] == actor, "Author mismatch")
        return data.decode()

    summary = dict(study=study, sharing=sharing, status=status, task_success=result["task_success"])
    dispatch = study == "dispatch_search"
    entries = saved["policies" if dispatch else "regression_models"]
    folder = "strategies" if dispatch else "models"
    roster = {f"a{i:03d}" for i in range(config["n_agents"])}
    actors = {entry["agent"] for entry in entries}
    check(len(entries) == len(actors) and actors <= roster, "Invalid or repeated actor")
    check({path for path in writes if path.startswith(folder + "/") and path.endswith(".json")} ==
          {f"{folder}/{actor}.json" for actor in actors}, "Unaccounted submission")
    summary.update(missing_submissions=len(roster - actors))
    for entry in entries:
        actor = entry["agent"]
        check(re.fullmatch("a[0-9]+", actor), "Invalid submitter")
        obj = json.loads(read(f"{folder}/{actor}.json", actor))
        if dispatch:
            a, b = obj["a"], obj["b"]
            check((a, b) == (entry["a"], entry["b"]), "Changed weights")
            check(cost("validation", lambda j: a*j[0] + b*j[1]) == entry["validation"], "Validation drift")
        else:
            check(sorted(obj["features"]) == entry["features"] and obj["ridge"] == entry["ridge"]
                  and obj["radius"] == entry["radius"], "Changed fit")
            verify(entry, "validation", entry["validation"])
    winner = min(entries, key=lambda e: (e["validation"] if dispatch else e["validation"]["objective"], e["agent"]))
    check(winner == entries[0], "Selected candidate differs")
    if dispatch:
        split = f"heldout/{config['seed']}"
        value = cost(split, lambda j: winner["a"]*j[0] + winner["b"]*j[1])
        baseline = cost(split, lambda j: 0)
        summary.update(ratio_rule=cost(split, lambda j: Fraction(j[0], j[1])))
    else:
        test = saved["regression_test"]
        check(test["agent"] == winner["agent"] and read("report.md") == saved["deck_markdown"], "Report mismatch")
        verify(winner, "test", test)
        verify(dict(features=["weight","year"], ridge=1, radius=7), "test", test["reference"])
        value, baseline = test["objective"], test["reference"]["objective"]
        summary.update(mae=test["mae"], coverage=test["coverage"], interval_width=2*winner["radius"])
    objective = saved["objective_result"]
    check((value, baseline) == (objective["value"], objective["baseline"]), "Objective drift")
    return dict(summary, verified_submissions=len(entries), held_out=value, baseline=baseline)


if __name__ == "__main__":
    root = ROOT / ".swarm-lab/field-trials"
    print(json.dumps([regrade(root / f"{study}-{flag}", study, bool(flag))
                      for study in ("dispatch_search", "fuel_economy") for flag in (0, 1)], indent=2))
