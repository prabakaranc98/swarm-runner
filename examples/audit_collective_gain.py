"""Recompute outcome, execution and cooperation evidence locally. Never exports agent text."""
import argparse
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

from collective_gain import OUTPUT, assess, matrix, schedule
from swarm_lab.harness.parallel import measure
from swarm_lab.sdk import audit_messages, audit_teamwork


def audit(directory, case, cfg):
    receipt = json.loads((directory / "receipt.json").read_text())
    rid = receipt["run"]
    if receipt["key"] != directory.name or not rid.isalnum():
        raise ValueError("Invalid receipt identity")
    messages = audit_messages(rid, directory=directory)["totals"]
    record = audit_teamwork(rid, directory=directory, paths=[OUTPUT])
    output, = record["outputs"]
    version = output["latest"] or {}
    goals = record["goals"]
    first = (goals["first_answered_system_prompt"] or {}).get("common_goal")
    inputs = version.get("inputs", [])
    sources = {item["sender"] for item in inputs if item.get("sender")}
    sources.update(item["source"]["author"] for item in inputs if item.get("source"))
    sources.discard(version.get("author"))
    path = directory / "workspaces" / rid / "shared" / OUTPUT
    raw = path.read_bytes() if path.is_file() else b""
    if (version or raw) and sha256(raw).hexdigest() != version.get("sha256"):
        raise ValueError(f"Workspace differs from the last recorded write in {directory}")
    grade = assess(matrix(cfg["seed"]), raw)
    with closing(sqlite3.connect((directory / "runs.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        perf = measure(db, rid)
        config, budget, status, stop = db.execute(
            "SELECT config_json,budget_json,status,stop_reason FROM runs WHERE id=?", (rid,)
        ).fetchone()
        config, budget = json.loads(config), json.loads(budget)
        docs = db.execute("SELECT documents_json FROM run_context WHERE run_id=?", (rid,)).fetchone()
        if not docs or json.loads(docs[0]) != cfg["context_documents"]:
            raise ValueError("The evidence or its audience differs")
        for key, value in cfg.items():
            if key in ("context_policy", "context_documents"):
                continue
            if config.get(key) != value:
                raise ValueError(f"Unmatched {key} in {directory}")
        if any(config["context_policy"][k] != v for k, v in cfg["context_policy"].items()):
            raise ValueError("Context policy differs")
        if (receipt["status"], receipt["stop"], receipt["cost"], receipt["unknown"]) != (
            status, stop, budget["cost_usd"], budget["unknown_attempts"]
        ) or receipt.get("cost_unknown", budget["cost_unknown"]) != budget["cost_unknown"]:
            raise ValueError("Receipt differs from database")
        if (budget["bound_violated"] or budget["cost_reserved"] or budget["tokens_reserved"]
                or stop == "provider_bound_violation" or status not in {"completed", "failed", "budget_exhausted"}
                or not 0 <= budget["cost_usd"] <= budget["cost_usd"] + budget["cost_unknown"] <= cfg["budget_usd"]):
            raise ValueError("Unresolved execution or spending limit")
        calls, later = db.execute("""
            SELECT count(*),coalesce(sum(seq > ?),0) FROM traces
            WHERE run_id=? AND kind='model_attempt' AND json_extract(payload_json,'$.state')='dispatch'
            """, (version.get("trace"), rid)).fetchone()
        reported = {model for counts in perf["models"].values() for model in counts}
        if reported != {cfg["model"]}:
            raise ValueError(f"Unexpected reported model {reported}")
    return dict(
        phase=case, cell=directory.name, agents=cfg["n_agents"], policy=directory.name.split("-")[-1],
        stop=stop, grade=grade, verified=int(grade == "pass" and status == "completed"
                                            and record["success"] and output.get("matches_recorded_version") is True),
        cost=budget["cost_usd"], unknown=budget["unknown_attempts"], reserve=budget["cost_unknown"],
        seconds=receipt["seconds"], tokens=budget["tokens_used"], calls=calls,
        after_last_write=later if version else "", peak=perf["peak_calls"], overlaps=perf["same_agent_overlaps"],
        goal_visible=first["exact"] if first and first["expected"] else None,
        prompts_answered=goals["agents_with_answered_prompt"], planners=goals["agents_with_plan_saved"],
        speakers=goals["speakers"], versions=output["writes"], linked_peers=len(sources),
        peer_readers=len(output.get("peer_readers", [])),
        **{k: messages[k] for k in ("messages", "addressed", "prompt_ids", "no_later_prompt",
                                    "cited_deliveries", "tagged_late_after_main", "tagged_late_during_main")},
    )


def rows(root):
    plan = dict(schedule())
    seen = set()
    for name in ("v1", "v2", "completion", "completion-rest"):
        part = root / name
        if not part.exists():
            continue
        phase = "repeat" if name.startswith("completion") else "original"
        for key, cfg in json.loads((part / "plan.json").read_text()).items():
            directory = part / key
            if not directory.exists():
                continue
            if plan[key] != cfg or (phase, key) in seen:
                raise ValueError("Duplicate or unmatched trial")
            seen.add((phase, key))
            yield audit(directory, phase, cfg)
    expected = {("original", k) for k in plan} | {
        ("repeat", k) for k, cfg in plan.items()
        if cfg["seed"] == 953 and cfg["n_agents"] > 1 and cfg["scheduling"] == "independent"
    }
    if seen != expected:
        raise ValueError("Incomplete campaign")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab/collective-gain"))
    result = list(rows(parser.parse_args().root))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(result[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(result)
