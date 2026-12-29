"""Ledger cache keeps authorship, versions, stale writes, and provenance."""

from __future__ import annotations

import json

import pytest

from swarm_lab.harness.observe import _first_writer
from swarm_lab.harness.workspace import SwarmSpace, Workspace


def test_repeated_reads_reuse_parsed_ledger(tmp_path, monkeypatch) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    loads = {"n": 0}
    real_loads = json.loads

    def counted(payload, *args, **kwargs):
        loads["n"] += 1
        return real_loads(payload, *args, **kwargs)

    monkeypatch.setattr("swarm_lab.harness.workspace.json.loads", counted)
    first = workspace.ledger()
    after_first = loads["n"]
    assert after_first >= 1
    assert workspace.ledger() == first
    assert workspace.version("notes/a.md") == 1
    assert workspace.last_author("notes/a.md") == "a000"
    assert "notes/a.md" in workspace.listing_text()
    assert loads["n"] == after_first


def test_returned_ledger_rows_are_copies(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    rows = workspace.ledger()
    rows[0]["agent_id"] = "mutated"
    assert workspace.ledger()[0]["agent_id"] == "a000"
    assert workspace.last_author("notes/a.md") == "a000"


def test_local_write_invalidates_version_and_author(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    assert workspace.version("notes/a.md") == 1
    workspace.write("notes/a.md", "two", agent_id="a001", round_index=2)
    assert workspace.version("notes/a.md") == 2
    assert workspace.last_author("notes/a.md") == "a001"
    assert workspace.last_write("notes/a.md")["agent_id"] == "a001"
    listing = workspace.listing_text()
    assert "author a001, version 2" in listing


def test_second_workspace_sees_external_append(tmp_path) -> None:
    root = tmp_path / "ws"
    writer = Workspace(root)
    reader = Workspace(root)
    writer.write("notes/a.md", "one", agent_id="a000", round_index=1)
    assert reader.version("notes/a.md") == 1
    writer.write("notes/a.md", "two", agent_id="a001", round_index=2)
    assert reader.version("notes/a.md") == 2
    assert reader.last_author("notes/a.md") == "a001"
    assert [row["agent_id"] for row in reader.ledger()] == ["a000", "a001"]


def test_raw_ledger_append_is_visible_without_restart(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    assert workspace.version("notes/a.md") == 1
    extra = {
        "path": "notes/a.md",
        "agent_id": "a009",
        "round": 3,
        "bytes": 3,
        "revision": True,
        "previous_bytes": 3,
    }
    with workspace.ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(extra) + "\n")
    assert workspace.version("notes/a.md") == 2
    assert workspace.last_author("notes/a.md") == "a009"


def test_empty_author_does_not_clear_last_writer(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    blank = {
        "path": "notes/a.md",
        "agent_id": "",
        "round": 2,
        "bytes": 3,
        "revision": True,
        "previous_bytes": 3,
    }
    with workspace.ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(blank) + "\n")
    assert workspace.version("notes/a.md") == 2
    assert workspace.last_author("notes/a.md") == "a000"
    assert "author a000, version 2" in workspace.listing_text()


def test_partial_trailing_line_raises_and_does_not_stick(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    workspace.write("notes/a.md", "one", agent_id="a000", round_index=1)
    with workspace.ledger_path.open("a", encoding="utf-8") as handle:
        handle.write('{"path": "notes/a.md", "agent_id": "a001"')
    with pytest.raises(json.JSONDecodeError):
        workspace.ledger()
    workspace.ledger_path.write_text(
        workspace.ledger_path.read_text(encoding="utf-8").rsplit("\n", 1)[0] + "\n",
        encoding="utf-8",
    )
    assert workspace.version("notes/a.md") == 1
    assert workspace.last_author("notes/a.md") == "a000"


def test_complete_record_without_trailing_newline_still_loads(tmp_path) -> None:
    workspace = Workspace(tmp_path / "ws")
    record = {
        "path": "notes/a.md",
        "agent_id": "a000",
        "round": 1,
        "bytes": 3,
        "revision": False,
        "previous_bytes": 0,
    }
    workspace.ledger_path.write_text(json.dumps(record), encoding="utf-8")
    assert workspace.ledger() == [record]
    assert workspace.version("notes/a.md") == 1


def test_stale_publish_still_names_the_first_author(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.agent("a000").write("notes/n.md", "by a000", agent_id="a000", round_index=1)
    space.agent("a001").write("notes/n.md", "by a001", agent_id="a001", round_index=1)
    first = space.publish("a000", "notes/n.md", round_index=1)
    assert first["agent_id"] == "a000"
    with pytest.raises(ValueError, match="a000"):
        space.publish("a001", "notes/n.md", round_index=1)
    assert space.shared.read("notes/n.md") == "by a000"
    assert space.shared.version("notes/n.md") == 1
    space.mark_seen("a001", "notes/n.md")
    second = space.publish("a001", "notes/n.md", round_index=2)
    assert second["agent_id"] == "a001"
    assert space.shared.last_author("notes/n.md") == "a001"
    assert space.shared.version("notes/n.md") == 2


def test_first_writer_and_provenance_survive_cache(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.shared.write("slides.md", "draft", agent_id="a000", round_index=1)
    space.shared.write("slides.md", "revised", agent_id="a001", round_index=2)
    first = _first_writer(space.shared, "slides.md", space=space)
    assert first is not None
    assert first["agent_id"] == "a000"
    text, provenance = space.shared.read_version("slides.md")
    assert text == "revised"
    last = space.shared.last_write("slides.md")
    assert provenance["sha256"] == last["sha256"]
    assert provenance["write_id"] == last["write_id"]
    other = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    assert other.shared.last_author("slides.md") == "a001"
    assert other.shared.version("slides.md") == 2
    assert [row["agent_id"] for row in other.shared.ledger()] == ["a000", "a001"]
