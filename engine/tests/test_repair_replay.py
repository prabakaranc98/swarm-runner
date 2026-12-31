"""Opt-in invariants on existing private live runs. No model calls or synthesized responses."""
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.harness.diagnostics import diagnose


@pytest.mark.parametrize("run", os.getenv("SWARM_REJECTION_IDS", "").split())
def test_pending_rejection_survives_real_reads(run):
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, pending_submission

    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    history, pending = {}, {}
    observed = 0
    try:
        assert db.execute("SELECT json_extract(config_json,'$.provider') FROM runs WHERE id=?", (run,)).fetchone()[0] != "mock"
        for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
            p = json.loads(raw)
            key = p["agent_id"], p["round"]
            call = ActionCall(dict(tool=p["tool"], args=p["args"]), p["turn_id"], p["action_id"],
                              p["provider"], p["uses"], 0, 0, p["latency_ms"])
            receipts = history.setdefault(key, [])
            receipts.append(ActionReceipt(call, p))
            if p.get("error_code") == "output_constraint":
                pending[key] = p
                assert p["error"] not in pending_submission(receipts, p["error"])
            elif key in pending:
                last = pending[key]
                if p["tool"] == "fs_read":
                    assert last["error"] in pending_submission(receipts, raw)
                    observed += 1
                elif p["tool"] == "fs_write" and p["args"].get("path") == last["args"]["path"]:
                    assert last["error"] not in pending_submission(receipts, raw)
                    pending.pop(key)
        assert observed
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_REPLAY_IDS", "").split())
def test_live_repair_traces(run):
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        status, provider, rounds, reserved, ceiling, consumed = db.execute("""
            SELECT status, json_extract(config_json, '$.provider'), json_extract(config_json, '$.rounds'),
                   json_extract(config_json, '$.repair_rounds'), json_extract(config_json, '$.budget_tokens'),
                   json_extract(budget_json, '$.tokens_used') FROM runs WHERE id=?""", (run,)).fetchone()
        assert provider != "mock" and status in ("completed", "failed")
        report = diagnose(db, run)
    finally:
        db.close()
    cycles = report["repair_cycles"]
    assert 0 < len(cycles) <= reserved
    usage = report["usage_by_stage"]
    assert sum(stage["input"] + stage["output"] for stage in usage) == consumed <= ceiling
    assert sum(stage["rejected"] for stage in usage) == report["metrics"]["invalid_replies"]
    for cycle in cycles:
        assert cycle["status"] == "finished"
        assert rounds - reserved < cycle["round"] <= rounds
        editors, reviewers = set(), set()
        writes, checks = [], []
        for item in cycle["files"]:
            assert item["after"] is not None
            tasks = {t["agent"]: t["role"] for t in item["turns"]}
            editors.update(a for a, role in tasks.items() if role == "correct")
            reviewers.update(a for a, role in tasks.items() if role == "recheck")
            assert len(item["writes"]) <= 1
            for write in item["writes"]:
                assert tasks[write["agent"]] == "correct"
                assert item["before"]["state"] in ("missing", "changes")
                assert item["before"]["author"] in (None, write["agent"])
                writes.append(write["seq"])
            for vote in item["checks"]:
                assert tasks[vote["agent"]] == "recheck"
                assert vote["agent"] != item["after"]["author"]
                assert vote["version"] == item["after"]["version"]
                if item["writes"]:
                    assert vote["write_id"] == item["writes"][0]["write_id"]
                checks.append(vote["seq"])
        assert editors.isdisjoint(reviewers)
        if writes and checks:
            assert max(writes) < min(checks)


@pytest.mark.parametrize("run", os.getenv("SWARM_PANEL_IDS", "").split())
def test_live_panel_replay_keeps_the_source_and_verifies_the_quote(run):
    import json
    from swarm_lab.harness.workspace import Workspace
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        cfg, stop, budget = db.execute("SELECT config_json,stop_reason,budget_json FROM runs WHERE id=?", (run,)).fetchone()
        cfg, budget = json.loads(cfg), json.loads(budget)
        origin = cfg["panel_source"]
        assert db.execute("SELECT stop_reason FROM runs WHERE id=?", (origin,)).fetchone()[0] == "review_limit"
        assert stop in ("panel_unresolved","panel_resolved") and cfg["provider"] != "mock"
        root = Path(os.getenv("SWARM_REPLAY_WORKSPACES", path.parent / "workspaces"))
        source = Workspace(root / origin / "shared", initialize=False)
        replay = Workspace(root / run / "shared", initialize=False)
        report = diagnose(db,run)
        assert sum(row["input"] + row["output"] for row in report["usage_by_stage"]) == budget["tokens_used"]
        assert budget["tokens_used"] <= cfg["budget_tokens"]
        assert report["metrics"]["panels"] and not report["metrics"]["shared_writes"]
        receipts, reads, count = {}, {}, 0
        for seq,kind,raw in db.execute("SELECT seq,kind,payload_json FROM traces WHERE run_id=? ORDER BY seq", (run,)):
            t = json.loads(raw)
            actor = t.get("agent_id")
            result = t.get("result") or {}
            if kind == "review_import":
                assert t["source_run"] == origin
                original = json.loads(db.execute("SELECT payload_json FROM traces WHERE run_id=? AND seq=?",
                                                (origin,t["source_seq"])).fetchone()[0])
                assert original["agent_id"] == actor and original["ok"]
                if t["tool"] == "peer_check":
                    assert result == original["result"]
                    receipts[seq] = actor, result
            if kind != "tool_call" or not t.get("ok"):
                continue
            assert t["tool"] in ("fs_list","fs_read","peer_check")
            if t["tool"] == "fs_read":
                reads[actor,t["action_id"]] = result["write_id"], t["turn_id"]
            if t["tool"] == "peer_check":
                panel = result["panel"]
                version, read_turn = reads[actor,panel["read_ref"]]
                assert version == result["write_id"] and read_turn != t["turn_id"]
                text, identity = replay.read_version(result["path"])
                assert (text, identity) == source.read_version(result["path"])
                assert panel["quote"] in text and version == identity["write_id"]
                participants = set(panel["members"])
                assert len(participants) == cfg["dispute_panel_size"] and actor in participants
                assert result["author"] not in participants
                basis = [receipts[number] for number in panel["review_seqs"]]
                assert {r["verdict"] for _,r in basis} == {"changes","approve"}
                assert all(who not in participants and r["write_id"] == version for who,r in basis)
                count += 1
        assert count == report["metrics"]["panel_votes"]
        if stop == "panel_resolved":
            assert report["metrics"]["panels_dismissed"] == report["metrics"]["panels"]
    finally:
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_QUORUM_IDS", "").split())
def test_recorded_quorum_gap_schedules_an_independent_peer(run):
    from swarm_lab.harness.repair import plan_rechecks
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        cfg, raw = db.execute("""SELECT config_json,payload_json FROM runs
            JOIN teamwork_artifacts ON id=run_id WHERE id=?""", (run,)).fetchone()
        config = json.loads(cfg)
        gate = json.loads(raw)["acceptance"]
        assert not gate["accepted"] and all(c["state"] == "approved" for c in gate["checks"])
        assert config["speak_policy"] == "all"
        jobs, blocked = plan_rechecks(gate, gate, {k:set(v) for k,v in config["tool_permissions"].items()}, set())
        assert not blocked and set(jobs).isdisjoint(gate["reviewers"])
        assert len(jobs) == gate["required_reviewers"] - len(gate["reviewers"]) == 1
        assert all(t.author != actor for actor, job in jobs.items() for t in job.targets)
        assert not gate["accepted"]
