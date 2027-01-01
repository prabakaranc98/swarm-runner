"""The checklist measures available evidence without turning configuration into a pass."""
from contextlib import closing
import json
import sqlite3
import subprocess
import sys

import pytest

from scripts import check_manifest as manifest
from swarm_lab.harness.store import RunStore


def test_manifest_covers_the_catalog_and_test_tree():
    data = json.loads(manifest.MANIFEST.read_text(), object_pairs_hook=manifest.unique)
    manifest.validate(data)
    missing = data["checks"][0]["tests"].pop()
    with pytest.raises(ValueError, match=missing):
        manifest.validate(data)
    data["checks"][0]["tests"].append(missing)
    del data["studies"]["dispatch_search"]
    with pytest.raises(ValueError, match="dispatch_search"):
        manifest.validate(data)
    with pytest.raises(ValueError, match="Duplicate"):
        json.loads('{"study": 1, "study": 2}', object_pairs_hook=manifest.unique)


def test_overlapping_suites_preserve_failure_and_expose_missing_modules(tmp_path):
    first, second = tmp_path / "a.xml", tmp_path / "b.xml"
    first.write_text('<testsuite><testcase classname="tests.test_a" name="x"><skipped/></testcase>'
                     '<testcase classname="tests.test_a" name="y"><error/></testcase>'
                     '<testcase classname="tests.test_a" name="z"><skipped/></testcase></testsuite>')
    second.write_text('<testsuite><testcase classname="tests.test_a" name="x"/>'
                      '<testcase classname="tests.test_a" name="y"/></testsuite>')
    for paths in ([first, second], [second, first]):
        result = manifest.summarize([dict(id="one", tests=["a", "b"])], paths)
        assert result["one"] == dict(passed=1, failed=1, skipped=1, absent=["b"])
    with pytest.raises(ValueError, match="Unmapped"):
        manifest.summarize([], [first])


def test_history_requires_success_and_completion_in_the_same_run(tmp_path):
    path = tmp_path / "runs.sqlite"
    with closing(RunStore(path)):
        pass
    with closing(sqlite3.connect(path)) as db:
        for index, (provider, status, flag) in enumerate([
            ("anthropic", "budget_exceeded", True), ("anthropic", "completed", False),
            ("anthropic", "completed", None), ("mock", "completed", True)
        ]):
            db.execute("INSERT INTO runs(id,status,config_json,created_at,finished_at,metrics_json) "
                       "VALUES(?,?,?,'t','t',?)", (str(index), status,
                       json.dumps(dict(provider=provider, experiment="demo")), json.dumps(dict(task_success=flag))))
        for key, seq, model in [("0", 1, "one"), ("1", 1, "one"), ("1", 2, "two")]:
            db.execute("INSERT INTO events(run_id,seq,kind,ts,payload_json) VALUES(?,?,'reply','t',?)",
                       (key, seq, json.dumps(dict(provider="anthropic", model=model))))
        db.commit()
    study = manifest.inventory([path, path])["studies"]["demo"]
    assert study == dict(runs=3, completed=2, scored=2, passed=1, completed_passes=0)
    measured = manifest.inventory([path], reply_model=("anthropic", "one"))["studies"]["demo"]
    assert measured == dict(study, model_runs=1, model_hits=0)


def test_offline_report_detects_changes_and_prevents_replacing_history(tmp_path):
    output = tmp_path / "run.json"
    cmd = [sys.executable, manifest.__file__, "--out", str(output)]
    subprocess.run(cmd, check=True, capture_output=True)
    original = output.read_bytes()
    report = json.loads(original)
    assert all(item["history"] is None for item in report["studies"].values())
    assert set(report["studies"]["newsletter"]["preview"]) == {"5", "6", "7"}
    assert all(c["absent"] and not c["passed"] for c in report["checks"].values())
    assert output.with_suffix(".md").is_file()
    prior = json.loads(original)
    prior["studies"]["newsletter"]["history"] = {"runs": 1}
    assert list(manifest.compare(report, prior)["studies"]) == ["newsletter"]
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert output.read_bytes() == original


def test_owner_files_and_study_dependencies_are_enforced():
    data = json.loads(manifest.MANIFEST.read_text())
    data["checks"][0]["owns"].append("missing.py")
    with pytest.raises(ValueError, match="missing.py"):
        manifest.validate(data)
    data["checks"][0]["owns"].pop()
    data["studies"]["newsletter"]["gates"] = ["unknown"]
    with pytest.raises(ValueError, match="newsletter"):
        manifest.validate(data)


def test_focused_preview_is_offline_and_live_requires_a_fresh_directory(tmp_path):
    command = [sys.executable, manifest.__file__, "--study", "notice_revision"]
    result = subprocess.run(command + ["--size", "6"], check=True, capture_output=True, text=True, cwd=tmp_path)
    assert all(x in result.stdout for x in ("notice.json", "07-communication", "10-review", '"size": 6'))
    for args in (["--size", "3"], ["--live"], ["--live", "--directory", str(tmp_path)],
                 ["--live", "--directory", str(tmp_path), "--budget-usd", ".42"],
                 ["--budget-usd", "nan"], ["--budget-usd", "0"], ["--test", "--live"]):
        assert subprocess.run(command + args, cwd=tmp_path, capture_output=True).returncode == 2
    assert not list(tmp_path.iterdir())


def test_matched_reward_variant_changes_only_the_declared_setting():
    data = json.loads(manifest.MANIFEST.read_text())
    study = data["studies"]["public_goods"]
    _, a = manifest.focused_plan("public_goods", study, 5, .35)
    _, b = manifest.focused_plan("public_goods", study, 5, .35, "individual")
    assert a["config"]["incentive"] == "shared"
    assert dict(a["config"], incentive="individual") == b["config"]
    assert b["config"]["context_policy"]["explicit_decisions"]
    study["variants"]["higher_cost"] = {"budget_usd": 100}
    with pytest.raises(ValueError, match="variant"):
        manifest.validate(data)
