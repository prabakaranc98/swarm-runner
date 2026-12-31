"""Read-only SDK campaign view. Only directories explicitly indexed by the operator."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from swarm_lab.harness.outputs import _safe_name
from swarm_lab.harness.parallel import measure
from swarm_lab.harness.study_scheduler import lock_study, StudyAlreadyOwned
from swarm_lab.harness.workspace import Workspace


def shared_files(folder, paths):
    shared = folder / "shared"
    if shared.resolve() != shared or (shared / ".ledger.jsonl").is_symlink():
        return []
    workspace = Workspace(shared, initialize=False)
    files = []
    for name in paths:
        if not _safe_name(name):
            continue
        try:
            path = workspace.resolve(name)
            row = workspace.last_write(name)
            if not row or path != shared / name or path.stat().st_size > 64000:
                continue
            text, identity = workspace.read_version(name)
            if identity.get("write_id") and identity["write_id"] == row.get("write_id"):
                files.append(dict(path=name, text=text, author=row["agent_id"], write_id=identity["write_id"]))
        except (ValueError, FileNotFoundError, OSError):
            continue
    return files


def coordination(db, run, config, show_board, files=()):
    from swarm_lab.harness.communication_audit import communication_audit
    routes = {}
    totals, _ = communication_audit(db, run, routes=routes)
    updates, tasks = [], {}
    versions = {file["path"]: (file["write_id"], file["author"]) for file in files}
    by_round = {}
    for (raw,) in db.execute("SELECT payload_json FROM events WHERE run_id=? AND kind='message' ORDER BY seq", (run,)):
        msg = json.loads(raw)
        if not msg.get("recipients") or not msg.get("message_id"):
            continue
        route = routes.get(msg.get("message_id"), {})
        if route:
            bucket = by_round.setdefault(msg["round"], dict(addressed=0, late=0, shown=0))
            bucket["addressed"] += route["addressed"]
            bucket["late"] += route["no_later_prompt"]
            bucket["shown"] += route["prompt_ids"] - route["excerpt_only"]
        if (show_board and config["topology"] == "broadcast_board" and config["n_agents"] > 2
                and len(set(msg["recipients"])) == config["n_agents"]-1):
            updates.append(dict(sender=msg["sender"], text=msg["text"], tick=msg["round"],
                                full=route.get("prompt_ids",0)-route.get("excerpt_only",0),
                                addressed=len(msg["recipients"]), cited=route.get("cited_deliveries",0)))
    for (raw,) in db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'
              AND json_extract(payload_json,'$.tool')='work_update' ORDER BY seq""", (run,)):
        event = json.loads(raw)
        result = event.get("result") or {}
        if (event.get("ok") and (item := result.get("work_item"))
                and item["revision"] > tasks.get(item["id"], {}).get("revision", 0)):
            tasks[item["id"]] = {k:item.get(k) for k in ("id","state","owner","revision","suggested_peer")}
            artifact = item.get("artifact") or {}
            if item["state"] == "done" and artifact.get("path") in versions:
                tasks[item["id"]]["current"] = versions[artifact["path"]] == (artifact.get("write_id"), item["owner"])
            if show_board:
                tasks[item["id"]]["title"] = item.get("title")
                tasks[item["id"]]["path"] = (item.get("artifact") or {}).get("path") or item.get("target_path")
    return dict(by_round=by_round, messages=totals["messages"], addressed=totals["addressed"],
                tagged=totals["tagged_deliveries"], shown=totals["prompt_ids"]-totals["excerpt_only"],
                late=totals["no_later_prompt"], cited=totals["cited_deliveries"], broadcasts=updates[-80:],
                tasks=list(tasks.values())[:80], handoffs=totals["handoffs_in"])


def activity(db, folder, paths, show_board=False):
    db.execute("BEGIN")
    row = db.execute("SELECT id,status,stop_reason,config_json,metrics_json FROM runs").fetchone()
    if not row:
        return {"status":"starting"}
    run, status, reason, raw, metrics = row
    if not re.fullmatch("[a-f0-9]{32}", run):
        raise ValueError("Invalid run key")
    root = folder / "workspaces" / run
    if root.resolve() != root:
        raise ValueError("Invalid workspace")
    if status in ("running", "stopping"):
        try:
            with lock_study(root, create=False):
                status = "interrupted"
        except (FileNotFoundError, StudyAlreadyOwned):
            pass
    from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
    from swarm_lab.harness.exploration import Exploration
    cfg = json.loads(raw)
    study = cfg["experiment"]
    rule = getattr(get_teamwork_plugin(study), "contribution_rule", None) if is_teamwork_experiment(study) else None
    exploration = Exploration(rule, paths)
    timing = measure(db, run)
    pending, spent, settled, turns = {}, 0., 0, Counter()
    tools, failures = Counter(), Counter()
    tick = 0
    actions = []
    for seq, kind, data in db.execute("""SELECT seq,kind,payload_json FROM traces WHERE run_id=?
                      AND kind IN ('model_attempt','tool_call','agent_turn','communication','file_write') ORDER BY seq""", (run,)):
        e = json.loads(data)
        tick = max(tick, e.get("round",0))
        exploration.observe(kind, e)
        actor = e.get("agent_id") or e.get("sender")
        label = None
        if kind == "communication":
            label = "Sent message"
        elif kind == "file_write" and e.get("scope") == "shared":
            label = "Published " + (e["path"] if e["path"] in paths else "shared file")
        if kind == "tool_call":
            label = e["tool"]
            if label == "work_update" and e.get("ok"):
                result = e.get("result") or {}
                if item := result.get("work_item"):
                    label = f'{result["operation"]} #{item["id"]} · v{item["revision"]}'
            if not e.get("ok"):
                label += " failed"
            tools[e["tool"]] += 1
            failures[e["tool"]] += int(not e.get("ok"))
        elif kind == "model_attempt":
            key = actor, e.get("attempt_id")
            if e["state"] == "dispatch":
                pending[key] = e.get("reserved_usd") or 0
            if e["state"] == "settled":
                if e.get("reported_usd") is not None:
                    spent += e["reported_usd"]
                    pending.pop(key, None)
                settled += 1
                turns[actor] += 1
        if actor and label and len(actions) < 500:
            actions.append(dict(seq=seq, actor=actor, tick=e.get("round", 0), label=label))
    for actor, count in db.execute("""SELECT agent_id, count(*) FROM events WHERE run_id=?
                AND kind='reply' AND json_extract(payload_json,'$.reason')='truncated' GROUP BY agent_id""", (run,)):
        failures[f"{actor} reply truncated"] = count
    calls = {f"a{i:03d}": turns[f"a{i:03d}"] for i in range(cfg["n_agents"])}
    for actor, count in db.execute("""SELECT agent_id, count(*) FROM events WHERE run_id=? AND kind='reply'
            AND json_extract(payload_json,'$.reason')='invalid_json' GROUP BY agent_id""", (run,)):
        failures[f"{actor} invalid JSON"] = count
    obs = db.execute("SELECT payload_json FROM teamwork_artifacts WHERE run_id=?", (run,)).fetchone()
    obs = json.loads(obs[0]) if obs else {}
    files = shared_files(root, paths)
    review = obs.get("final_checks")
    recovery = folder / "recheck.jsonl"
    if recovery.is_file() and not recovery.is_symlink():
        for line in recovery.read_text().splitlines():
            event = json.loads(line)
            if event.get("kind") == "result" and event["run"] == run:
                review = event["report"]
                spent += event["budget"]["cost_usd"]
    if review:
        for job in review["items"]:
            if not any(f["path"] == job["path"] and f["write_id"] == job["write_id"] for f in files):
                job["verdict"] = "unverified"
                review["approved"] = False
    delivery = coordination(db, run, cfg, show_board, files)
    progress = exploration.report(files, obs)
    measured = sum(r.get("tests", 0) for r in progress["rounds"])
    peer_rows = prompt_rows = 0
    for actor, raw in db.execute("""SELECT agent_id,json_extract(payload_json,'$.trial_inputs')
            FROM events WHERE run_id=? AND kind='prompt'
            AND json_type(payload_json,'$.trial_inputs')='array'""", (run,)):
        sources = json.loads(raw)
        prompt_rows += len(sources)
        peer_rows += sum(source != actor for source in sources)
    progress.update(prompt_rows=prompt_rows, peer_rows=peer_rows)
    policy = cfg.get("context_policy") or {}
    return dict(exploration=progress, study=study, scheduling=cfg.get("scheduling"),
                final_barrier=policy.get("final_barrier", False), calls_per_turn=policy.get("calls_per_turn"),
                settlement=obs.get("settlement"), share_trials=bool(cfg.get("context_policy", {}).get("share_trials")),
                trial_snapshot=cfg.get("context_policy", {}).get("trial_snapshot"),
                coordination=delivery, timeline=timing["timeline"], actions=actions,
                occupancy=timing["occupancy"], id=run, status=status, stop=reason, tick=tick, rounds=cfg["rounds"], agents=cfg["n_agents"],
                model=cfg["model"], calls=settled, by_agent=calls, cost=round(spent,6),
                pending=len(pending), reserved=round(sum(pending.values()),6),
                peak=timing["peak_calls"], overlap=timing["same_agent_overlaps"], seconds=timing["seconds"],
                tools=tools, failures=+failures, messages=delivery["messages"],
                measured=measured, repeated=measured-progress["settings"], objective=obs.get("objective_result"),
                goal=json.loads(metrics or "{}").get("task_success") if status == "completed" else None, review=review,
                separate_review=bool(review and recovery.exists()), files=files)


def campaigns(root: Path):
    root = root.resolve()
    index = root / "campaign-index.json"
    if not index.exists() or index.is_symlink():
        return []
    result = []
    for spec in json.loads(index.read_text()):
        group = {"name":spec["name"],"directory":spec["directory"],"rows":[]}
        for key, paths in spec["runs"].items():
            folder = root / spec["directory"] / key
            path = folder / "runs.sqlite"
            if path.resolve() != path or root not in path.parents:
                continue
            details = {"status":"queued"}
            if path.exists():
                try:
                    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.2)) as db:
                        details = activity(db, folder, paths, spec.get("show_board") is True)
                except (sqlite3.Error, OSError, ValueError, KeyError):
                    details = {"status":"unavailable"}
            group["rows"].append(dict(name=key, **details))
        result.append(group)
    return result
