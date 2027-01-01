"""Audit local records from the revision and comparison studies. No model calls."""
import argparse
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

from audit_collective_gain import audit
from revision_study import OUTPUT, grade
from selection_study import SEEDS, select
from swarm_lab.harness.parallel import measure


def notice(directory, key, run_id, receipt, tools, writes):
    changes = [t for t in tools if t["tool"] == "latest_notice" and t["ok"]]
    if any(t["agent_id"] != "a000" for t in changes):
        raise ValueError("Private grant violated")
    versions = [w for w in writes if w["path"] == OUTPUT and w["scope"] == "shared"]
    previous = {w["write_id"] for w in versions}
    if any(t["result"]["reviewed_write"] not in previous for t in changes):
        raise ValueError("Unknown draft in correction")
    last = versions[-1] if versions else {}
    output = directory / "workspaces" / run_id / "shared" / OUTPUT
    raw = output.read_bytes() if output.exists() else None
    if (sha256(raw).hexdigest() if raw is not None else None) != last.get("sha256"):
        raise ValueError(f"Changed output in {key}")
    check, = receipt["checks"]["items"]
    correct = grade(raw) is None
    approved = bool(correct and receipt["checks"]["approved"] and check["verdict"] == "approve"
                    and check["write_id"] == last["write_id"] and check["reviewer"] != last["agent_id"]
                    and check["quote"] in raw.decode())
    if approved != (receipt["status"] == "completed"):
        raise ValueError(f"Approval mismatch in {key}")
    return dict(file_pass=int(correct), version_approved=int(approved), corrections=len(changes),
                last_author=last.get("agent_id"), reviewer=check.get("reviewer"),
                writers=len({w["agent_id"] for w in versions}), versions=len(versions),
                cited_messages=sum(str(ref).startswith("msg-") for ref in last.get("uses", [])))


def inspect(directory, group, cfg):
    receipt = json.loads((directory / "receipt.json").read_text())
    key = directory.name
    rid = receipt.get("run") or receipt["run_id"]
    if not rid.isalnum() or receipt.get("key", key) != key:
        raise ValueError("Unmatched identity")
    with closing(sqlite3.connect((directory / "runs.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        config, budget, status, stop = db.execute(
            "SELECT config_json,budget_json,status,stop_reason FROM runs WHERE id=?", (rid,)).fetchone()
        config, budget = json.loads(config), json.loads(budget)
        if (status, stop, budget["cost_usd"], budget["unknown_attempts"]) != (
                receipt["status"], receipt["stop"], receipt["cost"], receipt["unknown"]):
            raise ValueError("Receipt does not match the run")
        if (any(config[k] != cfg[k] for k in ("model", "provider", "n_agents", "experiment", "budget_usd"))
                or budget["cost_reserved"] or budget["bound_violated"]
                or budget["cost_usd"] + budget["cost_unknown"] > cfg["budget_usd"]):
            raise ValueError("Check configuration and outstanding reservations")
        def read(table, kind):
            return [json.loads(v) for v, in db.execute(
                f"SELECT payload_json FROM {table} WHERE run_id=? AND kind=? ORDER BY seq", (rid, kind))]
        replies = [r for r in read("events", "reply") if not r.get("turn_failed")]
        if not replies or any((r.get("provider"), r.get("model")) != (cfg["provider"], cfg["model"])
                              for r in replies):
            raise ValueError(f"Unmatched reply model for {key}")
        tools, writes = read("traces", "tool_call"), read("traces", "file_write")
        prompts = read("events", "prompt")
        perf = measure(db, rid)
        result = dict(group=group, cell=key, agents=cfg["n_agents"], status=status, stop=stop,
                      cost=receipt["cost"], unknown=receipt["unknown"], reserve=budget["cost_unknown"],
                      held_total=cfg["budget_usd"] if receipt["unknown"] else receipt["cost"],
                      peak=perf["peak_calls"], overlaps=perf["same_agent_overlaps"], replies=len(replies),
                      invalid_json=sum(r.get("reason") == "invalid_json" for r in replies),
                      explicit=sum(r.get("decision_source") == "explicit" for r in replies),
                      invalid_decisions=sum(r.get("decision_source") == "invalid_decision" for r in replies),
                      messages=len(read("events", "message")), tool_calls=len(tools),
                      tool_errors=sum(not t["ok"] for t in tools),
                      draft_prompts=sum(bool(p.get("rejected_draft")) for p in prompts),
                      cited_messages="", file_pass="", version_approved="", corrections="", last_author="",
                      reviewer="", writers="", versions="", selected="", task_flag=receipt.get("task_success"))
    if group in ("selection", "repeats"):
        a = audit(directory, group, cfg)
        result.update(file_pass=int(a["grade"] == "pass"), versions=a["versions"], task_flag=a["verified"])
    elif group in ("notice", "clarified"):
        result.update(notice(directory, key, rid, receipt, tools, writes))
    return result


def rows(root):
    for group in ("repeats", "selection", "notice", "clarified"):
        part = root / group
        cells = json.loads((part / "plan.json").read_text())
        selected = set()
        if group == "selection":
            for seed in SEEDS:
                proposals = []
                for index in range(5):
                    folder = part / f"{seed}-candidate{index}"
                    rid = json.loads((folder / "receipt.json").read_text())["run"]
                    if not rid.isalnum():
                        raise ValueError("Invalid receipt")
                    output = folder / "workspaces" / rid / "shared" / "dispatch.json"
                    proposals.append(output.read_bytes() if output.is_file() else b"")
                selected.add(f"{seed}-candidate{select(proposals)}")
        for key, cfg in cells.items():
            row = inspect(part / key, group, cfg)
            if group == "selection" and "-candidate" in key:
                row["selected"] = int(key in selected)
            yield row
    for folder in sorted((root / "focused").iterdir()):
        yield inspect(folder, "focused", json.loads((folder / "plan.json").read_text()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    records = list(rows(parser.parse_args().root))
    writer = csv.DictWriter(sys.stdout, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
