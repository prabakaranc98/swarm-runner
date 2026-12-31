"""Offline checks for the public message audit using only event metadata."""

import json
import sqlite3
from contextlib import closing

import pytest

from swarm_lab.sdk import audit_messages
from swarm_lab.harness.communication_audit import TIMING, communication_audit


@pytest.fixture
def events(tmp_path):
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db:
        db.executescript("""
            CREATE TABLE runs(id);
            INSERT INTO runs VALUES ('study');
            CREATE TABLE events(run_id, seq INTEGER PRIMARY KEY, agent_id, kind, payload_json);
            CREATE TABLE traces(run_id, seq, kind, payload_json);
        """)

        def emit(actor, kind, **payload):
            db.execute("INSERT INTO events VALUES ('study',NULL,?,?,?)",
                       (actor, kind, json.dumps(payload)))
            db.commit()

        yield emit


def test_timing_counts_recipients_and_requires_no_later_prompt(events, tmp_path):
    events("finished", "agent_turn", phase="main", stage="started", round=7)
    events("finished", "agent_turn", phase="main", stage="finished", round=7)
    events("active", "agent_turn", phase="main", stage="resumed", assignment_id="a")
    events("sender", "message", message_id="group", tagged=True, round=1,
           recipients=["finished", "active", "unknown", "later", "active"])
    events("active", "agent_turn", phase="main", stage="finished", assignment_id="a")
    events("later", "prompt", message_inputs={})
    events("sender", "message", message_id="direct", tagged=True, recipients=["active"])
    events("finished", "agent_turn", phase="blog", stage="started", round=1)
    events("sender", "message", recipients=["finished"], text="untagged")

    report = audit_messages("study", directory=tmp_path)
    totals = report["totals"]
    assert totals["no_later_prompt"] == 5  # Four tagged pairs and one legacy pair.
    assert totals["tagged_late_after_main"] == 2
    assert totals["tagged_late_during_main"] == totals["tagged_late_unknown"] == 1
    assert all(report["messages"]["group"][key] == 1 for key in TIMING)
    assert report["messages"]["direct"]["tagged_late_after_main"] == 1
    assert report["agents"]["active"]["tagged_late_during_main"] == 1
    assert not any(report["agents"]["later"][key] for key in TIMING)


@pytest.mark.parametrize("before, after", [
    (("started", 1), None),  # No terminal record.
    (("started", 1), ("finished", 2)),  # Different assignments.
    (("finished", 1), ("started", 2)),  # Between turns.
    (("queued", 1), ("skipped", 1)),
    (("cancelled", 1), None),
])
def test_incomplete_or_between_turn_evidence_is_unknown(events, tmp_path, before, after):
    events("peer", "agent_turn", phase="main", stage=before[0], round=before[1])
    events("sender", "message", message_id="m", tagged=True, recipients=["peer"])
    if after:
        events("peer", "agent_turn", phase="main", stage=after[0], round=after[1])
    totals = audit_messages("study", directory=tmp_path)["totals"]
    assert totals["tagged_late_unknown"] == sum(totals[key] for key in TIMING) == 1


def test_legacy_review_preserves_original_fields(events, tmp_path):
    events("peer", "agent_turn", phase="main", stage="finished", round=1)
    events("sender", "message", message_id="m", tagged=True, recipients=["peer"])
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db:
        routes = {}
        totals, agents = communication_audit(db, "study", routes=routes, legacy_review=True)
    for row in (totals, agents["peer"], routes["m"]):
        assert row["no_later_prompt"] == 1
        assert set(TIMING).isdisjoint(row)


def test_archived_swarm_delivery_timing():
    """Independent of the message text and the outcome grade."""
    import os
    from pathlib import Path
    from collections import Counter

    if not (folder := os.getenv("SWARM_RECHECK_ROOT")):
        pytest.skip("Requires private scheduling archives")
    root = Path(folder).resolve()
    for schedules, expected in [
        (["scheduler-pair/independent", "coordination-recheck/independent-73",
          "coordination-recheck/independent-74"], (97, 18, 4)),
        (["scheduler-pair/rounds", "coordination-recheck/rounds-73",
          "coordination-recheck/rounds-74"], (69, 0, 0)),
        ([f"closing-control/control-{seed}" for seed in (72, 73, 74)], (115, 14, 6)),
        ([f"closing-window/window-{seed}" for seed in (72, 73, 74)], (96, 22, 6)),
    ]:
        total = Counter()
        for schedule in schedules:
            directory = root / schedule
            with closing(sqlite3.connect((directory / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
                [(run_id,)] = db.execute("SELECT id FROM runs")
            row = audit_messages(run_id, directory=directory)["totals"]
            assert row["no_later_prompt"] == sum(row[key] for key in TIMING)
            assert row["tagged_deliveries"] == row["prompt_ids"] + row["no_later_prompt"]
            total.update(row)
        assert (total["addressed"], total["tagged_late_after_main"], total["tagged_late_during_main"]) == expected
        assert total["tagged_late_unknown"] == 0
