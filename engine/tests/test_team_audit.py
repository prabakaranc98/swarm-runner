"""Exercise stored receipt joins and private recall without model calls."""

import json
import sqlite3
from contextlib import closing

import pytest
from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt
from swarm_lab.harness.recall import prior_results
from swarm_lab.sdk import audit_teamwork


def observation(value="green", action="r", **fields):
    call = ActionCall({"action": "tool", "tool": "measure"}, "turn", action, "anthropic", [], 0, 0, 0)
    result = {"scope": "private", "score": value, "other": "private material", "read_ref": action, **fields}
    return ActionReceipt(call, dict(ok=True, result=result))


def recall(*items, space=400, allowed=("measure",), latest=None):
    return prior_results(items, {"measure": "score"}, allowed=allowed, latest=latest or set(), available=space)


def test_private_result_whole_or_absent():
    item = observation('東京\n"quoted"')
    cue, meta = recall(item)
    assert json.loads(cue.splitlines()[-1])["value"] == '東京\n"quoted"'
    assert meta == [dict(action_id="r", tool="measure", field="score", read_ref="r")]
    assert "private material" not in cue and "東京" not in str(meta)
    assert recall(item, space=len(cue)) == (cue, meta)
    assert recall(item, space=len(cue) - 1) == ("", [])
    assert recall(item, allowed=()) == ("", [])
    assert recall(item, latest={json.dumps(item.outcome, ensure_ascii=False)}) == ("", [])
    assert recall(observation("old"), item) == (cue, meta)
    assert recall(observation(read_ref="forged"))[1][0].get("read_ref") is None


@pytest.mark.parametrize(
    "flags", [{"scope": "shared"}, {"write_id": "stale"}, {"exit_code": 1}, {"skipped": True}]
)
def test_latest_result_supersedes_earlier(flags):
    assert recall(observation(), observation("new", "s", **flags)) == ("", [])
    rejected = observation()
    rejected.outcome["effect_unknown"] = True
    assert recall(rejected) == ("", [])
    rejected.outcome.update(ok=False, effect_unknown=False)
    assert recall(rejected) == ("", [])


def archive(folder):
    # A curator opens a measurement, shares it, and an editor cites it in an exhibit.
    with closing(sqlite3.connect(folder / "runs.sqlite")) as db, db:
        db.executescript("""
            CREATE TABLE runs(id,status,config_json,metrics_json);
            CREATE TABLE teamwork_artifacts(run_id,payload_json);
            CREATE TABLE events(run_id,seq,agent_id,kind,payload_json);
            CREATE TABLE traces(run_id,seq,kind,payload_json);
            """)
        db.execute(
            "INSERT INTO runs VALUES ('s','completed',?,?)",
            (json.dumps(dict(n_agents=2)), json.dumps(dict(task_success=True))),
        )
        db.execute(
            "INSERT INTO teamwork_artifacts VALUES ('s',?)",
            (json.dumps(dict(artifact_versions=[dict(path="exhibit", write_id="w", sha256="digest")])),),
        )

        def event(seq, who, kind, **data):
            db.execute("INSERT INTO events VALUES ('s',?,?,?,?)", (seq, who, kind, json.dumps(data)))

        def trace(seq, kind, **data):
            db.execute("INSERT INTO traces VALUES ('s',?,?,?)", (seq, kind, json.dumps(data)))

        event(1, "a000", "prompt", turn_id="t", input_refs=["r"])
        event(2, "a000", "message", message_id="k", sender="a000", recipients=["a001"], text="private text")
        event(3, "a000", "action", action_id="m", turn_id="t", ok=True, uses=["r"])
        event(4, "a001", "prompt", turn_id="u", message_inputs={"k": "board"}, input_refs=["msg-k"])
        event(5, "a001", "action", action_id="x", turn_id="u", ok=True, uses=["msg-k"])
        trace(
            7, "tool_call", agent_id="a000", tool="measure", ok=True, action_id="r", result={"read_ref": "r"}
        )
        trace(
            8,
            "effect",
            state="returned",
            agent_id="a000",
            action_id="m",
            turn_id="t",
            receipt=dict(ok=True, message_id="k"),
        )
        trace(
            9,
            "file_write",
            agent_id="a001",
            turn_id="u",
            action_id="x",
            scope="shared",
            round=1,
            path="exhibit",
            write_id="w",
            sha256="digest",
            uses=["msg-k"],
        )
        trace(
            10,
            "tool_call",
            agent_id="a000",
            action_id="q",
            tool="fs_read",
            scope="shared",
            ok=True,
            result=dict(read_ref="q", path="exhibit", write_id="old", sha256="digest"),
        )


def test_exact_delivery_chain_and_missing_output(tmp_path):
    archive(tmp_path)
    row = audit_teamwork("s", directory=tmp_path, paths=["exhibit", "absent"])
    saved, absent = row["outputs"]
    assert not saved["peer_readers"] and saved["matches_recorded_version"]
    assert saved["latest"]["inputs"] == [
        dict(sender="a000", message="k", channel="board", cited_reads=[dict(tool="measure", trace=7)])
    ]
    assert absent["latest"] is None and not absent["writes"]
    assert "private text" not in json.dumps(row)
    with pytest.raises(KeyError):
        audit_teamwork("missing", directory=tmp_path)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM events WHERE seq=4",
        "UPDATE events SET agent_id='a000' WHERE seq=4",
        "UPDATE events SET seq=20 WHERE seq=2",
        "UPDATE events SET payload_json=json_set(payload_json,'$.recipients',json_array()) WHERE seq=2",
        "UPDATE events SET payload_json=json_set(payload_json,'$.uses',json_array()) WHERE seq=5",
    ],
)
def test_no_credit_without_delivery_visibility_and_citation(tmp_path, sql):
    archive(tmp_path)
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db, db:
        db.execute(sql)
    assert not audit_teamwork("s", directory=tmp_path)["outputs"][0]["latest"]["inputs"]


def test_missing_source_is_not_inferred(tmp_path):
    archive(tmp_path)
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db, db:
        db.execute("DELETE FROM traces WHERE seq=8")
    result = audit_teamwork("s", directory=tmp_path)
    assert not result["outputs"][0]["latest"]["inputs"][0]["cited_reads"]


def test_distinguish_proposal_optimality_and_rationale(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from team_assignment import grade

    correct = dict(
        sites=[4, 0, 2, 3, 1],
        worst=7,
        total=27,
        alternative=[1, 0, 2, 3, 4],
        other_worst=13,
        other_total=35,
        reason="The longest trip drops by six minutes.",
    )
    assert grade(json.dumps(correct)) is None
    for bad in (
        dict(total=True),
        dict(other_total=36),
        dict(reason=" "),
        dict(alternative=correct["sites"]),
        dict(sites=correct["alternative"]),
        dict(sites=[1, 2, 0, 4, 4]),
    ):
        assert grade(json.dumps({**correct, **bad}))


def test_peer_file_source_requires_exact_link(tmp_path):
    archive(tmp_path)
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db, db:
        db.execute("""UPDATE traces SET payload_json=json_set(payload_json,'$.result.write_id','w',
             '$.result.author','a001') WHERE seq=10""")
    assert audit_teamwork("s", directory=tmp_path)["outputs"][0]["peer_readers"] == ["a000"]
    with closing(sqlite3.connect(tmp_path / "runs.sqlite")) as db, db:
        db.execute("""UPDATE traces SET payload_json=json_set(payload_json,'$.result.sha256','different')
             WHERE seq=10""")
    assert not audit_teamwork("s", directory=tmp_path)["outputs"][0]["peer_readers"]


def test_recall_does_not_confuse_equal_fields_or_numeric_prefixes():
    first = observation(7, action="measure-1")
    for other in (7, 70):
        other_result = {"ok": True, "result": {"scope": "private", "score": other}, "tool": "distance"}
        text, shown = recall(first, latest={json.dumps(other_result)})
        assert shown and shown[0]["read_ref"] == "measure-1"
        assert json.loads(text.splitlines()[-1])["value"] == 7


def test_retention_uses_only_the_tool_projection():
    action = ActionCall({"action": "tool", "tool": "context_focus"}, "turn", "a", "anthropic", [], 0, 0, 0)
    receipt = ActionReceipt(action, {"tried": action.action, "ok": True,
                                     "result": {"scope": "private", "summary": "retired note"}})
    assert prior_results([receipt], {"context_focus": "summary"}, allowed={"context_focus"},
                         latest=set(), available=600) == ("", [])


def test_legacy_recovery_preserves_disabled_recall():
    from swarm_lab.harness.manager import StudyRecoveryError, _validate_recovery_capabilities
    from swarm_lab.harness.types import RunConfig

    config = RunConfig(scheduling="independent")

    def legacy():
        old = config.model_dump(mode="json")
        old["context_policy"].pop("retain_results")
        return {"config": old}

    _validate_recovery_capabilities(config, legacy())
    active = RunConfig(scheduling="independent", context_policy={"retain_results": {"measure": "score"}})
    with pytest.raises(StudyRecoveryError, match="different run configuration"):
        _validate_recovery_capabilities(active, legacy())
    with pytest.raises(StudyRecoveryError, match="different run configuration"):
        _validate_recovery_capabilities(config, {"config": active.model_dump(mode="json")})


def test_fitted_full_read_leaves_space_for_a_different_observation():
    from swarm_lab.harness.agent_turn import recent_evidence

    def item(tool, ref, **data):
        action = ActionCall({"tool": tool, "args": {}}, "t", ref, "anthropic", [], 0, 0, 0)
        return ActionReceipt(action, dict(ok=True, result=dict(scope="private", **data)))

    doc = item("context_read", "r", content="x" * 200, read_ref="r")
    metric = item("measure", "m", score="y" * 1650)
    fields = {"measure": "score", "context_read": "content"}

    def fit(line):
        return prior_results([metric, doc], fields, allowed=set(fields), latest=set(),
                             available=2200-len(line), excerpts=[line])[1]

    full = recent_evidence([doc], "", excerpt_chars=300)
    assert [row["action_id"] for row in fit(full)] == ["m"]
    assert fit(recent_evidence([doc], "", excerpt_chars=50))[0]["action_id"] == "r"
    assert fit(full.replace('"r"', '"other"'))[0]["action_id"] == "r"


def test_replay_never_treats_an_archive_excerpt_as_a_complete_result(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from replay_results import replay

    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE runs(id, config_json);
            CREATE TABLE traces(run_id, seq, kind, payload_json);
            CREATE TABLE events(run_id, seq, agent_id, kind, payload_json);
            INSERT INTO runs VALUES ('r', '{}');
        """)

        def event(seq, kind, **payload):
            db.execute("INSERT INTO events VALUES ('r', ?, 'member', ?, ?)",
                       (seq, kind, json.dumps(dict(round=1, **payload))))

        for seq, stdout in [(1, "earlier"), (3, "x" * 797 + "..."), (5, "later")]:
            receipt = dict(tool="compute", agent_id="member", action_id=str(seq), turn_id="t",
                           provider="anthropic", uses=[], ok=True, result=dict(scope="private", stdout=stdout))
            db.execute("INSERT INTO traces VALUES ('r', ?, 'tool_call', ?)", (seq, json.dumps(receipt)))
            event(seq, "action", action_id=str(seq))
            event(seq+1, "prompt", messages=[dict(role="user", content="check")])

        summary = replay(db, "r", {"compute": "stdout"})
        assert summary["totals"]["unknown_truncated"] == 1
        assert [item["source_traces"] for item in summary["placements"]] == [[1], [5]]
        config = json.dumps({"context_policy": {"evidence_chars": 0}})
        db.execute("UPDATE runs SET config_json=?", (config,))
        assert not replay(db, "r", {"compute": "stdout"})["placements"]
