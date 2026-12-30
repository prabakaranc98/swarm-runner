"""Crash accounting, ownership, and cancellation tests. No provider or simulated agent turns."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.harness.store import RunStore
from swarm_lab.harness.study_scheduler import StudyAlreadyOwned, lock_study
from swarm_lab.harness.types import RunConfig, RunRecord
from scripts.interrupted_round import audit, recover_usage
from swarm_lab.harness.manager import RunManager


def test_stop_before_worker_starts_and_after_worker_finishes(tmp_path):
    first = RunStore(tmp_path/"store.sqlite")
    second = RunStore(tmp_path/"store.sqlite")
    try:
        first.create_run(RunRecord(id="queued", config=RunConfig(), status="queued", created_at="t0"))
        second.request_stop("queued")
        assert first.stop_requested("queued")
        assert not first.mark_running("queued", "t1")
        first.update_run("queued", status="stopped")
        second.request_stop("queued")
        assert first.get_run("queued").status == "stopped"
    finally:
        second.close()
        first.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("schedule", ["rounds", "independent"])
async def test_dashboard_stop_preserves_an_ownerless_study(tmp_path, schedule):
    from swarm_lab.harness.study_scheduler import StudyRecoveryError
    from swarm_lab.providers.registry import ProviderRegistry
    dashboard = RunManager(tmp_path / "runs.sqlite", ProviderRegistry())
    try:
        run = RunRecord(id="survey", config=RunConfig(experiment="newsletter", scheduling=schedule),
                        status="running", created_at="t0")
        dashboard.store.create_run(run)
        with lock_study(dashboard.workspace_root / run.id):
            assert dashboard._recovery(run) is None
        with pytest.raises(StudyRecoveryError, match="exited"):
            await dashboard.stop(run.id)
        assert dashboard.get(run.id).status == "running"
        assert dashboard._recovery(run)["available"] is False
    finally:
        dashboard.close()


@pytest.mark.asyncio
async def test_idle_worker_observes_cross_manager_stop(tmp_path):
    store = RunStore(tmp_path/"store.sqlite")
    other = RunStore(tmp_path/"store.sqlite")
    flag = asyncio.Event()
    try:
        store.create_run(RunRecord(id="sleeping", config=RunConfig(), status="running", created_at="t0"))
        from types import SimpleNamespace
        watcher = asyncio.create_task(RunManager._watch_stop(SimpleNamespace(store=store),"sleeping",flag))
        await asyncio.sleep(0)
        other.request_stop("sleeping")
        await asyncio.wait_for(watcher, timeout=2)
        assert flag.is_set()
    finally:
        other.close()
        store.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_INTERRUPTED_ID","").split())
def test_real_crash_accounting_and_lock(tmp_path, run):
    path = Path(os.getenv("SWARM_REPLAY_DB",Path(__file__).resolve().parents[1]/"data/runs.sqlite"))
    db = sqlite3.connect(":memory:")
    original = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        from scripts.trace_evaluation import score_run
        closed = score_run(original, run, [{"metric":"unsettled_dispatches","op":"==","value":0}])
        assert closed["checks"][0]["observed"] == 2
        assert any(item["code"] == "worker_interrupted" for item in closed["findings"])
        settings, = original.execute("SELECT config_json FROM runs WHERE id=?",(run,)).fetchone()
        rows = original.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt' ORDER BY seq",
                                (run,)).fetchall()
        config = RunConfig.model_validate_json(settings)
        assert config.provider != "mock"
        entries = [json.loads(x) for x, in rows]
        with pytest.raises(ValueError, match="Duplicate"):
            recover_usage(config, entries+entries)
        for table in ("runs","events","traces"):
            db.execute(original.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0])
        db.execute("INSERT INTO runs(id,status,config_json,created_at) VALUES (?,?,?,?)",(run,"running",settings,"t0"))
        db.commit()
        with pytest.raises(ValueError,match="Incomplete attempt"):
            audit(db,tmp_path,run)
        db.executemany("INSERT INTO traces(run_id,seq,ts,kind,payload_json) VALUES (?,?,?,?,?)",
                       ((run,n,"t1","model_attempt",x) for n,(x,) in enumerate(rows,1)))
        db.commit()
        dry = audit(db,tmp_path,run)
        assert dry["dispatches"] == 164 and dry["budget"]["unknown_attempts"] == 2
        assert dry["budget"]["cost_unknown"] == .0052044
        assert dry["budget"]["cost_usd"] == .1502237
        db.execute("UPDATE runs SET budget_json=?", (json.dumps({"tokens_used":dry["budget"]["tokens_used"]+1}),))
        db.commit()
        with pytest.raises(ValueError,match="lower"):
            audit(db,tmp_path,run)
        db.execute("UPDATE runs SET budget_json=NULL")
        db.commit()
        with pytest.raises(ValueError, match="Legacy"):
            audit(db,tmp_path,run,close=True)
        with lock_study(tmp_path/run):
            with pytest.raises(StudyAlreadyOwned):
                audit(db,tmp_path,run,close=True,confirmed_legacy=True)
        assert db.execute("SELECT status FROM runs").fetchone()[0] == "running"
        assert audit(db,tmp_path,run,close=True)["budget"] == dry["budget"]
        with pytest.raises(ValueError, match="open round"):
            audit(db,tmp_path,run,close=True)
        assert db.execute("SELECT kind FROM events").fetchall()==[("run_failed",)]
        assert db.execute("SELECT status,stop_reason FROM runs").fetchone()==("failed","worker_interrupted")
    finally:
        original.close()
        db.close()


@pytest.mark.parametrize("run", os.getenv("SWARM_LEGACY_ID","").split())
def test_missing_journal_is_unscored(run):
    from scripts.trace_evaluation import score_run
    path = Path(os.getenv("SWARM_REPLAY_DB",Path(__file__).resolve().parents[1]/"data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        report = score_run(db, run, [{"metric":"unsettled_dispatches","op":"==","value":0}])
        assert report["metrics"]["replies"] > 0
        assert report["checks"][0]["state"] == "unscored"
    finally:
        db.close()
