"""Pure contract checks plus optional offline audits of live, mixed-provider runs."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_turn import (
    ActionCall, ActionReceipt, ContextSnapshot, Contribution, parse_actions, reserve_submission,
)
from swarm_lab.harness.change_audit import ChangeAudit
from swarm_lab.harness.changes import ChangeRequests
from swarm_lab.harness.manager import _validate_recovery_capabilities
from swarm_lab.harness.workspace import Workspace
from swarm_lab.sdk import audit_messages


def test_decision_requires_named_peer_and_valid_disposition():
    base = {"action": "say", "text": "Please check this section", "to": "writer"}
    for extra in [{"decision": "declined"}, {"change_path": "report.md"}]:
        payload = {**base, **extra}
        assert parse_actions(json.dumps(payload))["actions"] == [payload]
        del payload["to"]
        assert parse_actions(json.dumps(payload))["broken"]
    for extra in [{"change_path": "draft", "decision": "accepted"}, {"decision": "maybe"}]:
        assert parse_actions(json.dumps({**base, **extra}))["broken"]


@pytest.mark.parametrize("decision", ["blocked", "declined", "accepted"])
def test_identity_and_duplicate_protection_survive_restart(tmp_path, decision):
    space = Workspace(tmp_path)
    first = space.write("survey.tsv", "county\tcount", agent_id="owner", round_index=1)
    board = ChangeRequests()
    request = {"change_path": "survey.tsv"}
    with pytest.raises(ValueError, match="Read a page"):
        board.prepare(space, "reader", "owner", request, [])
    board.observed("reader", [first])
    with pytest.raises(ValueError, match="current shared file author"):
        board.prepare(space, "reader", "someone_else", request, [])
    receipt = board.prepare(space, "reader", "owner", request, [])
    board.delivered("key", "reader", "owner", "Missing response counts", receipt)
    assert not board.reminders("someone_else", space)
    action = {"decision": decision}
    for actor, peer, refs in [("other", "reader", ["msg-key"]), ("owner", "reader", []),
                              ("owner", "other", ["msg-key"])]:
        with pytest.raises(ValueError):
            board.prepare(space, actor, peer, action, refs)
    answer = board.prepare(space, "owner", "reader", action, ["msg-key"])
    board.delivered("reply", "owner", "reader", "Checked", answer)
    restored = ChangeRequests(json.loads(json.dumps(board.checkpoint())))
    assert bool(restored.reminders("owner", space)) == (decision == "accepted")
    with pytest.raises(ValueError, match="already requested"):
        restored.prepare(space, "reader", "owner", request, [])
    next_write = space.write("survey.tsv", "county\tcount", agent_id="owner", round_index=2)
    assert not restored.reminders("owner", space)
    with pytest.raises(ValueError, match="changed"):
        restored.prepare(space, "reader", "owner", request, [])
    restored.observed("reader", [next_write])
    assert restored.prepare(space, "reader", "owner", request, [])["version"] == 2


def test_direct_recall_is_scoped_and_checkpointed():
    board = ChangeRequests()
    for i in range(12):
        board.remember(str(i), f"source{i}", "owner", f"row{i}")
    board.remember("new", "source4", "owner", "replacement")
    restored = ChangeRequests(json.loads(json.dumps(board.checkpoint())))
    saved = restored.context("owner")
    assert not restored.context("reader")
    assert len(saved) == 8 and saved[0][0] == "new" and "4" not in dict(saved)


def test_final_slots_preserve_read_access_for_changed_or_partial_versions():
    target = Contribution("survey.tsv", "", "Review", "invalid")
    snapshot = ContextSnapshot([], "", shared_versions={"survey.tsv": "new"}, contribution=target)
    action = ActionCall({"tool": "fs_read", "args": {}}, "turn", "read", "mistral", [], 0, 0, 0)
    read = dict(path="survey.tsv", write_id="new", scope="shared")

    def receipt(**changes):
        return ActionReceipt(action, dict(ok=True, result=read | changes))

    assert not reserve_submission(snapshot, [], 2)
    assert not reserve_submission(snapshot, [receipt()], 3)
    for wrong in (dict(write_id="old"), dict(scope="private"), dict(next_offset=150), dict(path="other")):
        assert not reserve_submission(snapshot, [receipt(**wrong)], 1)
    assert reserve_submission(snapshot, [receipt()], 1)
    assert not reserve_submission(ContextSnapshot([], ""), [receipt()], 1)


def test_intervening_unidentified_render_breaks_a_citation_chain():
    audit = ChangeAudit()
    audit.message("key", {"recipients": ["author"], "sender": "peer",
                          "change": {"kind": "request", "path": "slide.htm", "base": "a", "version": 1}})
    audit.write(1, dict(path="slide.htm", write_id="a", sha256="first"), [])
    audit.write(2, dict(path="slide.htm"), [])
    audit.write(3, dict(path="slide.htm", agent_id="author", turn_id="3", write_id="b", sha256="last"), ["key"])
    audit.write(4, dict(path="slide.htm"), [])
    route = {}
    audit.attach("key", route)
    assert route["change"]["state"] == "superseded"
    assert not route["writes"][0]["latest"]
    assert route["writes"][0]["version"] == 3


def test_validate_writer_and_legacy_recovery():
    base = dict(experiment="dispatch_search", n_agents=4, provider="mistral", rounds=2, final_writer="a000")
    assert resolve_run_config(base).final_writer == "a000"
    for extra in [dict(scheduling="independent"), dict(experiment="newsletter"),
                  dict(tool_permissions={"a000": ["fs_read"]}), dict(speak_policy="round_robin")]:
        with pytest.raises(ValueError, match="[Ff]inal writer"):
            resolve_run_config(base | extra)
    config = resolve_run_config(base | dict(scheduling="independent", final_writer=None))
    old = config.model_dump(mode="json")
    old.pop("final_writer")
    old["context_policy"].pop("track_changes")
    _validate_recovery_capabilities(config, {"config": old})


@pytest.mark.skipif(not os.getenv("SWARM_CHANGE_DB"), reason="Requires recorded procurement trials")
def test_actual_corrections_and_late_delivery():
    path = Path(os.environ["SWARM_CHANGE_DB"])
    runs = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for run, config, stop in db.execute("""SELECT id,config_json,stop_reason FROM runs
                WHERE status IN ('completed','failed') AND json_extract(config_json,'$.experiment')='market_order'"""):
            record = audit_messages(run, directory=path.parent)
            cases = [x for x in record["messages"].values() if x.get("change")]
            runs.extend(cases)
            if json.loads(config).get("final_writer") and stop != "provider_error":
                events = [(seq, who, json.loads(raw)) for seq, who, raw in db.execute(
                    "SELECT seq,agent_id,payload_json FROM events WHERE run_id=? AND kind='agent_turn'", (run,))]
                last = json.loads(config)["rounds"]
                final = [(s, a, d["stage"]) for s, a, d in events if d["round"] == last]
                if final:
                    writer = next(s for s, a, stage in final if a == "a000" and stage == "started")
                    assert {a for s, a, stage in final if s < writer and stage == "finished"} == {"a001", "a002"}
    assert any(c["no_later_prompt"] and c["change"]["state"] == "open" for c in runs)
    revised = [c for c in runs if c["change"]["state"] == "revised"]
    assert revised and all(c["prompt_ids"] and c["cited_deliveries"] for c in revised)
    assert any(w["latest"] for c in revised for w in c["writes"])
    assert any(not w["latest"] for c in revised for w in c["writes"])


@pytest.mark.skipif(not os.getenv("SWARM_CHANGE_DB"), reason="Requires a recorded last-message opportunity")
def test_delivery_after_last_tool_is_metered_and_cannot_call_more_tools():
    path = Path(os.environ["SWARM_CHANGE_DB"])
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        deliveries = db.execute("""SELECT run_id,agent_id,json_extract(payload_json,'$.turn_id')
            FROM events WHERE kind='prompt' AND json_extract(payload_json,'$.delivery_only')=1""").fetchall()
        assert deliveries
        for run, agent, turn in deliveries:
            actions = db.execute("""SELECT payload_json FROM events WHERE run_id=? AND agent_id=?
                AND json_extract(payload_json,'$.turn_id')=? AND kind='action'""", (run, agent, turn)).fetchall()
            assert all(json.loads(raw)["tried"]["action"] in ("say", "pass") for raw, in actions)
            assert db.execute("""SELECT count(*) FROM traces WHERE run_id=? AND kind='model_attempt'
                AND json_extract(payload_json,'$.turn_id')=? AND json_extract(payload_json,'$.state')='settled'""",
                (run, turn)).fetchone()[0] == 1


def test_response_round_validation_and_sparse_schedules():
    base = dict(experiment="dispatch_search", provider="anthropic", model="claude-sonnet-5-6",
                n_agents=5, rounds=2, context_policy={"track_changes":True, "response_round":True})
    cfg = resolve_run_config(base)
    assert cfg.context_policy.response_round
    for override in (dict(scheduling="independent"), dict(rounds=1), dict(final_writer="a000"),
                     dict(speak_policy="round_robin"), dict(experiment="newsletter"),
                     dict(context_policy={"response_round":True})):
        with pytest.raises(ValueError, match="Response round"):
            resolve_run_config(base | override)


def test_response_slots_preserve_roster_and_invalidate_replaced_files(tmp_path):
    shared = Workspace(tmp_path)
    board = ChangeRequests()
    roster = ["critic", "author", "other", "peer"]
    for who in ("other", "author"):
        path = who + ".txt"
        row = shared.write(path, "draft", agent_id=who, round_index=1)
        board.observed("critic", [row])
        change = board.prepare(shared, "critic", who, {"change_path":path}, [])
        board.delivered(who, "critic", who, "Check this", change)
    board.delivered("ack", "author", "critic", "Checking",
                    {"kind":"decision", "decision":"accepted", "request":"author"})
    assert board.response_batches(roster, shared) == (["author","other"], ["critic","peer"])
    shared.write("other.txt", "new", agent_id="other", round_index=2)
    assert board.response_batches(roster, shared) == (["author"], ["critic","other","peer"])
    assert board.has_pending(shared)
    shared.resolve("author.txt").write_text("untracked replacement")
    assert board.response_batches(roster, shared) == ([], roster)
    assert not board.has_pending(shared)
    assert board.response_batches(roster, shared) == ([], roster)


def test_request_fit_preserves_task_and_bounds():
    from swarm_lab.harness.agent_turn import fit_for_requests, REQUEST_PREFIX
    from swarm_lab.harness.context import ContextPolicy, prompt_chars
    from swarm_lab.schemas import ChatMessage
    policy = ContextPolicy(track_changes=True, response_round=True)
    messages = [ChatMessage(role="system",content="Goal"),ChatMessage(role="user", content="Task "+ "x"*5000)]
    request = (("key", "fix the totals"),)
    fitted, _, reserved = fit_for_requests(messages, None, keep=["Task"], limit=1500,
                                           requests=request, policy=policy)
    assert reserved == len(REQUEST_PREFIX) + len(request[0][1])
    assert "Task" in fitted[1].content and prompt_chars(fitted) + reserved <= 1500
    tiny = [messages[0],ChatMessage(role="user",content="Task")]
    fitted, _, reserved = fit_for_requests(tiny, None, keep=["Task"], limit=9, requests=request, policy=policy)
    assert not reserved and fitted == tiny


def test_change_audit_matches_full_exposure_to_the_right_reply():
    audit = ChangeAudit()
    audit.message("m", dict(sender="peer", recipients=["author"],
        change=dict(kind="request", path="draft", base="w", version=1)))
    audit.prompt("author", dict(turn_id="1", message_inputs={"m":"excerpt"}, deferred_requests=["m"]))
    audit.reply("author", dict(turn_id="1"))
    audit.prompt("author", dict(turn_id="2", message_inputs={"m":"request"}, change_requests=["m"]))
    audit.reply("other", dict(turn_id="2"))
    route = {"prompt_ids":1, "replied":1}
    audit.attach("m", route)
    assert route["change"]["exposure"] == "no_reply"
    audit.reply("author", dict(turn_id="2"))
    audit.attach("m", route)
    assert route["change"]["first_full_reply"] == "2"
    assert route["change"]["reminder_prompts"] == route["change"]["deferred_prompts"] == 1


@pytest.mark.skipif(not os.getenv("SWARM_CHANGE_DB"), reason="Needs saved requests and matching shared ledgers")
def test_recorded_pending_correction_gets_first_batch_before_deadline():
    path = Path(os.environ["SWARM_CHANGE_DB"])
    detected = 0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        for run, raw in db.execute("SELECT id,config_json FROM runs WHERE status='failed'"):
            config = json.loads(raw)
            roster = list(config["tool_permissions"])
            board = ChangeRequests()
            shared = Workspace(path.parent/"workspaces"/run/"shared", initialize=False)
            for raw_message, in db.execute("""SELECT payload_json FROM events WHERE run_id=? AND kind='message'
                    AND json_extract(payload_json,'$.round') < ? ORDER BY seq""", (run,config["rounds"])):
                msg = json.loads(raw_message)
                change = msg.get("change")
                if change:
                    board.delivered(msg["message_id"], msg["sender"], msg["recipients"][0], msg["text"], change)
            owners, others = board.response_batches(roster, shared)
            if owners:
                detected += 1
                assert all(board.reminders(who, shared) for who in owners)
                assert set(owners).isdisjoint(others) and sorted(owners+others) == sorted(roster)
    assert detected
