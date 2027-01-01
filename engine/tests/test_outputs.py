"""Exercise the output reader against real workspaces without running any model."""
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from swarm_lab.harness.outputs import collect_outputs, output_zip
from swarm_lab.harness.workspace import Workspace


def submit(workspace, name, body):
    return workspace.write(name, body, agent_id="observer", round_index=1)


def inventory(root, names, saved=None):
    spec = SimpleNamespace(artifact_names=names)
    return collect_outputs(root, "survey", SimpleNamespace(observation=spec), saved)


def test_archive_preserves_subdirectories_and_excludes_non_outputs_and_changed_content(tmp_path):
    root = tmp_path / "survey"
    space = Workspace(root / "shared")
    private = Workspace(root / "agents" / "observer")
    submit(private, "report.md", "personal")
    submit(space, "scratch.md", "unfinished")
    submit(space, "compiled/tables.csv", "sample,μg\r\n34,3\r\n")
    submit(space, "notes.md", "checkpoint")
    (space.root / "notes.md").write_text("modified outside the ledger")
    (space.root / "copy.md").symlink_to(private.root / "report.md")
    names = ("compiled/tables.csv", "notes.md", "copy.md", "unused.md", "../agents/observer/report.md",
             ".ledger.jsonl", "/etc/hosts", "bad\\name.txt")
    outputs = inventory(tmp_path, names)
    assert [f["state"] for f in outputs["files"]] == ["saved", "unavailable"]
    assert "personal" not in str(outputs)
    with ZipFile(BytesIO(output_zip(outputs["files"]))) as bundle:
        assert bundle.namelist() == ["compiled/tables.csv"]
        assert bundle.read(bundle.namelist()[0]) == (space.root / "compiled/tables.csv").read_bytes()
    with pytest.raises(ValueError):
        collect_outputs(tmp_path, "../survey", None, None)


def test_work_is_distinct_from_acceptance_and_dependency_change_invalidates_review(tmp_path):
    space = Workspace(tmp_path / "survey" / "shared")
    names = ("sample.csv", "analysis.md")
    writes = [submit(space, path, "a") for path in names]
    checks = [dict(path=w["path"], state="approved", write_id=w["write_id"]) for w in writes]
    checks[1]["dependencies"] = [dict(path=names[0], version=1)]
    saved = dict(acceptance=dict(accepted=True, checks=checks))
    result = inventory(tmp_path, names, saved)
    assert result["accepted"]
    assert not inventory(tmp_path, names)["accepted"]
    submit(space, names[0], "a")
    changed = inventory(tmp_path, names, saved)
    assert not changed["accepted"] and result["snapshot"] != changed["snapshot"]
    assert [f["state"] for f in changed["files"]] == ["changed", "recheck dependencies"]
    checks[0].pop("write_id")
    assert inventory(tmp_path, names, saved)["files"][0]["state"] == "saved"


def test_missing_workspace_and_untrusted_directory(tmp_path):
    saved = dict(acceptance=dict(checks=[dict(path="report.md", state="missing")]))
    assert inventory(tmp_path, ("report.md",), saved)["files"][0]["state"] == "missing"
    assert not (tmp_path / "survey").exists()
    (tmp_path / "survey").mkdir()
    (tmp_path / "survey" / "shared").symlink_to(Path(tmp_path))
    with pytest.raises(ValueError):
        inventory(tmp_path, ("report.md",))


def test_final_review_is_pinned_even_when_replacement_bytes_match(tmp_path):
    space = Workspace(tmp_path / "survey" / "shared")
    row = submit(space, "notice.txt", "Open at noon")
    item = dict(path=row["path"], write_id=row["write_id"], reviewer="other", verdict="approve", quote="noon")
    saved = dict(final_checks=dict(items=[item], approved=True, valid=True))
    report = inventory(tmp_path, ["notice.txt"], saved)
    assert report["accepted"] and report["files"][0]["reviews"][0]["evidence"] == "noon"
    submit(space, "notice.txt", "Open at noon")
    changed = inventory(tmp_path, ["notice.txt"], saved)
    assert not changed["accepted"] and changed["files"][0]["state"] == "changed"
    assert "reviews" not in changed["files"][0]
