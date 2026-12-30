"""Opt-in invariants on existing private live runs. No model calls or synthesized responses."""
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.harness.diagnostics import diagnose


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
