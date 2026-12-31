import pytest

from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.collaboration import LocalMessageBoard
from swarm_lab.harness.types import SwarmMessage
from swarm_lab.harness.workspace import SwarmSpace


def message(index, recipients=None):
    return SwarmMessage(id=str(index), run_id="r", round=1, sender="a", recipients=recipients or ["b"], text=f"note {index}")


@pytest.mark.asyncio
async def test_addressed_delivery_is_bounded_and_full_log_is_retained():
    log = []
    board = LocalMessageBoard(["a", "b", "c"], run_id="r", history_limit=2, record=log.append)
    for index in range(4):
        await board.publish(message(index))
    assert await board.inbox("b") == ["a: note 2", "a: note 3"]
    assert await board.inbox("a") == await board.inbox("c") == []
    assert len(log) == 4
    snapshot = await board.inbox("b")
    snapshot.clear()
    assert len(await board.inbox("b")) == 2


@pytest.mark.asyncio
async def test_unknown_recipients_and_persistence_failure_never_partially_deliver():
    log = []
    board = LocalMessageBoard(["a", "b"], run_id="r", history_limit=2, record=log.append)
    with pytest.raises(ValueError):
        await board.publish(message(0, ["b", "missing"]))
    assert log == [] and await board.inbox("b") == []
    foreign = message(1)
    foreign.run_id = "different-run"
    with pytest.raises(ValueError, match="different run"):
        await board.publish(foreign)
    assert log == []

    def broken(_message):
        raise OSError("fixture storage error")

    board = LocalMessageBoard(["a", "b"], run_id="r", history_limit=2, record=broken)
    with pytest.raises(OSError):
        await board.publish(message(0))
    assert await board.inbox("b") == []


@pytest.mark.asyncio
async def test_transport_copies_persisted_messages_and_deduplicates_recipients():
    log = []
    board = LocalMessageBoard(["a", "b"], run_id="r", history_limit=2, record=log.append)
    original = message(0, ["b", "b"])
    assert await board.publish(original) == ["b"]
    original.text = "mutated by caller"
    assert log[0].text == "note 0" and log[0].recipients == ["b"]
    assert await board.inbox("b") == ["a: note 0"]


@pytest.mark.asyncio
async def test_private_journal_survives_a_new_harness_and_permissions_stay_private(tmp_path):
    space = SwarmSpace(tmp_path, ["a", "b"])
    harness = AgentHarness("a", space)
    outcome = await harness.run_tool(round_index=1, tool="memory_write", args={"key": "decision", "value": "use 43 blue pieces"}, live_search=False)
    assert outcome["ok"]
    harness.close()
    fresh = AgentHarness("a", SwarmSpace(tmp_path, ["a", "b"]))
    denied = AgentHarness("b", space, permissions=frozenset())
    try:
        assert "43 blue pieces" in " ".join(fresh.memory_notes([]))
        assert "43 blue pieces" not in " ".join(denied.memory_notes([]))
        result = await denied.run_tool(round_index=1, tool="fs_list", args={}, live_search=False)
        assert result["ok"] is False and "not permitted" in result["error"]
    finally:
        fresh.close()
        denied.close()


@pytest.mark.asyncio
async def test_identical_deliveries_survive_checkpoint_and_fitting():
    from swarm_lab.harness.agent_turn import message_inputs
    from swarm_lab.harness.context import latest_teammate_updates, bound_heard

    def board():
        return LocalMessageBoard(["a", "b", "c"],run_id="r",history_limit=12,record=lambda _: None,
                                 tag_messages=True)
    source = board()
    for i in range(10):
        m = message(i)
        m.text = "Same message"
        m.id = f"{i:032x}"
        await source.publish(m)
    restored = board()
    restored.restore(source.checkpoint())
    heard, _ = latest_teammate_updates(await restored.inbox("b"))
    assert len(heard) == 10
    fitted = bound_heard(heard)
    assert len(message_inputs(fitted, "\n".join(fitted), None)) == 8
    assert message_inputs(fitted, fitted[-1], None) == {f"{9:032x}":"board"}
    assert message_inputs(fitted, f"[ref:msg-{9:032x}]", None) == {}
    assert message_inputs(await restored.inbox("c"), fitted[-1], None) == {}


def test_private_transfer_preserves_recipient_content_and_binds_acceptance(tmp_path):
    from swarm_lab.harness.tools import run_agent_tool
    from swarm_lab.harness.communication_audit import handoff_ack

    space = SwarmSpace(tmp_path, ["a","b"])
    space.agent("a").write("draft.md", "new", agent_id="a",round_index=1)
    space.agent("b").write("draft.md", "mine", agent_id="b",round_index=1)
    receipt = space.handoff_file("a","b","draft.md", round_index=1,handoff_id="transfer")
    target = receipt["path"]
    assert target != "draft.md" and space.agent("b").read("draft.md") == "mine"
    args = dict(handoff_id="transfer",status="accepted",note="Checked the numbers")
    with pytest.raises(ValueError,match="Read the transferred"):
        handoff_ack(space=space,agent_id="b",args=args)
    response = run_agent_tool(space,agent_id="b",round_index=2,tool="fs_read",args={"path":target},live_search=False)
    assert response["result"]["content"] == "new"
    with pytest.raises(ValueError, match="wait for its first page"):
        handoff_ack(space=space,agent_id="b",args=args)
    from swarm_lab.harness.communication_audit import record_transfer_pages
    record_transfer_pages(space, "b", [{**response["result"], "read_ref":"2.b.1.1"}])
    assert handoff_ack(space=space,agent_id="b",args=args)["sha256"] == receipt["sha256"]
    space.agent("b").write(target,"new",agent_id="b",round_index=2)
    with pytest.raises(ValueError,match="changed"):
        handoff_ack(space=space,agent_id="b",args=args)
    for reserved in [".ledger.jsonl","memory/journal.md","agent.sqlite","notes/../agent.sqlite"]:
        with pytest.raises(ValueError):
            space.handoff_file("a","b",reserved,round_index=2)


def test_whole_messages_fit_in_batches_with_original_budget():
    from swarm_lab.harness.context import bound_heard, HEARD_LINES, HEARD_LINE_CHARS
    lines = [f"[ref:msg-{i:032x}] a: " + "q" * 750 for i in range(8)]
    for _ in range(4):
        shown = [line for line in bound_heard(lines) if line.startswith("[ref:msg-")]
        assert shown == lines[-2:]
        assert sum(map(len, shown)) <= HEARD_LINES * HEARD_LINE_CHARS
        lines = lines[:-2]
    assert not lines


def test_delivery_evidence_requires_recipient_turn_and_version():
    import json
    import sqlite3
    from swarm_lab.harness.communication_audit import communication_audit
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE events(run_id,seq INTEGER PRIMARY KEY,agent_id,kind,payload_json)")
    db.execute("CREATE TABLE traces(run_id,seq INTEGER PRIMARY KEY,kind,payload_json)")

    def event(actor, kind, **data):
        db.execute("INSERT INTO events VALUES('r',NULL,?,?,?)", (actor, kind, json.dumps(data)))

    def trace(kind, **data):
        db.execute("INSERT INTO traces VALUES('r',NULL,?,?)", (kind, json.dumps(data)))

    for key in ("x", "y"):
        event("a", "message", message_id=key, tagged=True, recipients=["b", "c"], text="same")
    event("d", "prompt", turn_id="d1", message_inputs={"x": "board"})
    event("b", "prompt", turn_id="b1", message_inputs={"x": "excerpt"})
    event("b", "reply", turn_id="b0")
    event("b", "prompt", turn_id="b2", message_inputs={"x": "inbox"})
    event("b", "reply", turn_id="b2")
    event("b", "prompt", turn_id="b3", message_inputs={"y": "excerpt"})
    event("a", "message", recipients=["b"], text="legacy")
    event("b", "prompt", messages=[{"role": "user", "content": "a: legacy"}])
    trace("file_write", agent_id="b", scope="shared", uses=["msg-x", "msg-y"], turn_id="b2")
    trace("file_write", agent_id="b", scope="private", uses=["msg-y"], turn_id="b3")
    trace("handoff", to_agent="b", handoff_id="h", recipient_write_id="w", sha256="hash")
    trace("tool_call", agent_id="b", tool="fs_read", ok=True,
          result=dict(handoff_id="h", write_id="wrong", sha256="hash"))
    routes = {}
    totals, agents = communication_audit(db, "r", routes=routes)
    assert "d" not in agents and agents["c"]["no_later_prompt"] == 2
    assert totals["prompt_matches"] == 3 and totals["prompt_ids"] == 2
    assert totals["excerpt_only"] == totals["inbox_shown"] == 1
    assert routes["x"]["replied"] == routes["x"]["cited_deliveries"] == 1
    assert routes["y"]["replied"] == routes["y"]["cited_deliveries"] == 0
    assert totals["handoffs_read"] == 0
    trace("tool_call", agent_id="b", tool="fs_read", ok=True,
          result=dict(handoff_id="h", write_id="w", sha256="hash", read_ref="r1"))
    trace("tool_call", agent_id="b", tool="handoff_ack", ok=True,
          result=dict(handoff_id="h", recipient_write_id="w", sha256="hash", status="accepted"))
    trace("file_write", agent_id="b", scope="shared", uses=["r1"])
    totals, _ = communication_audit(db, "r")
    assert totals["verified_handoffs"] == totals["handoffs_accepted"] == totals["handoffs_cited"] == 1
    db.close()


def test_review_order_uses_authorship_grants_and_effects():
    from swarm_lab.harness.acceptance import review_batches, review_restrictions, peer_tool
    from swarm_lab.harness.kit import default_kit
    from swarm_lab.experiments.resolve import resolve_run_config

    roles = {"owner": {"fs_read", "peer_check"}, "peer": {"fs_read", "peer_check"}, "other": {"fs_read"}}
    gate = {"checks": [{"author": "owner"}]}
    assert review_batches(list(roles), gate, roles) == [("repair", ["owner", "other"]), ("review", ["peer"])]
    assert review_batches(["owner"], gate, roles) == [("", ["owner"])]
    assert review_batches(list(roles), {"checks": []}, roles) == [("", list(roles))]
    kit = default_kit()
    kit.register(peer_tool({"output.txt": "test"}))
    assert set(review_restrictions(kit, {"fs_write", "peer_check", "fs_read", "unregistered", "publish"})) == {
        "fs_write", "unregistered", "publish"}
    with pytest.raises(ValueError, match="synchronized"):
        resolve_run_config(dict(experiment="newsletter", scheduling="independent", provider="openai", staged_review=True))


def test_shared_version_errors_have_machine_readable_codes(tmp_path):
    from swarm_lab.harness.tools import run_agent_tool
    from swarm_lab.harness.kit import default_kit
    from swarm_lab.harness.acceptance import peer_tool

    space = SwarmSpace(tmp_path, ["writer", "other"])
    kit = default_kit()
    kit.register(peer_tool({"custom.md": "Verify content"}))

    def invoke(who, tool, **args):
        return run_agent_tool(space, agent_id=who, tool=tool, kit=kit, round_index=1, live_search=False,
                              args=dict(scope="shared", path="custom.md", **args))

    assert invoke("writer", "fs_write", content="one")["ok"]
    assert invoke("other", "fs_write", content="two")["error_code"] == "unread_write_version"
    check = dict(verdict="changes", evidence="The introduction is missing key details.")
    assert invoke("other", "peer_check", **check)["error_code"] == "unread_review_version"
    assert invoke("writer", "peer_check", **check)["error_code"] == "review_requires_peer"
    assert invoke("other", "fs_read")["ok"]
    assert invoke("other", "peer_check", **check)["ok"]


def test_context_projection_removes_stale_data_and_echoes():
    import json
    from swarm_lab.harness.context import change_notice, project_result, ContextPolicy
    from swarm_lab.harness.agent_turn import message_inputs

    rows = [dict(path=p, round=9, agent_id="a") for p in ("x", "y", "x")]
    assert change_notice(rows, limit=1) == "Changed: x v2 by a"
    raw = json.dumps({"ok": True, "tried": {"tool": "fs_read", "args": {"path": "x"}},
                      "result": {"scope": "shared", "path": "x", "content": "obsolete", "write_id": "v1",
                                 "read_ref": "ref1"}})
    projected, dropped = project_result(raw, {"x": "v2"})
    assert dropped and "obsolete" not in projected and "ref1" not in projected
    assert "obsolete" in project_result(raw, {"x": "v1"})[0]
    error = json.dumps({"ok": False, "error": "bad version", "tried": {"tool":"fs_write",
                        "args": {"scope":"shared", "path":"x", "content":"unused"*500}}})
    compact, _ = project_result(error, {})
    assert len(compact) < 200 and "bad version" in compact and "unused" not in compact
    key = "e"*32
    original = json.dumps({"ok":True, "tried":{"tool":"inbox_read"},
                           "result":{"messages":[{"id":key, "from":"a", "text":"read this"}]}})
    projected, _ = project_result(original, {})
    assert message_inputs([], projected, projected) == {key:"inbox"}
    with pytest.raises(ValueError):
        ContextPolicy(message_chars=-1)


def test_custom_tool_scope_and_missing_file_guidance(tmp_path):
    from swarm_lab.harness.kit import ToolSpec, default_kit
    from swarm_lab.harness.tools import run_agent_tool
    space = SwarmSpace(tmp_path, ["worker", "peer"])
    kit = default_kit()
    kit.register(ToolSpec("inventory", lambda **kw: {"files":kw["workspace"].list_files()},
                          scope="shared", effect="local_read"))
    space.shared.write("input.csv", "a,b", agent_id="peer", round_index=1)
    space.agent("peer").write("secret.csv", "secret", agent_id="peer", round_index=1)

    def call(tool, **args):
        return run_agent_tool(space, agent_id="worker", round_index=1, args=args, kit=kit,
                              tool=tool, live_search=False)

    assert call("inventory")["result"]["files"] == ["input.csv"]
    assert call("inventory", scope="private")["error_code"] == "invalid_scope"
    assert call("fs_read", path="input.csv")["error_code"] == "wrong_workspace"
    assert call("fs_read", path="secret.csv")["error_code"] == "file_missing"
    assert call("fs_write", path="missing", content="no")["error_code"] == "invalid_scope"


def test_trace_rules_correlate_receipts_and_do_not_export_private_text():
    import sqlite3
    import json
    from swarm_lab.harness.diagnostics import assess, diagnose
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE runs(id,status)")
    db.execute("INSERT INTO runs VALUES('r','failed')")
    db.execute("CREATE TABLE events(run_id,seq INTEGER PRIMARY KEY,agent_id,kind,payload_json)")
    db.execute("CREATE TABLE traces(run_id,seq INTEGER PRIMARY KEY,kind,payload_json)")
    db.execute("INSERT INTO events VALUES('r',1,'b','reply',?)", (json.dumps(
        dict(parse="invalid", reason="invalid_json", text="private", turn_id="one")),))
    for kind, payload in [
        ("model_attempt", dict(state="dispatch", attempt_id="a")),
        ("model_attempt", dict(state="settled", attempt_id="a", input_tokens=32, output_tokens=3)),
        ("model_attempt", dict(state="dispatch", attempt_id="b")),
        ("tool_call", dict(tool="custom", error_code="invalid_scope", ok=False, args={"content":"private"})),
        ("file_write", dict(path="file", scope="shared", write_id="v1")),
        ("tool_call", dict(tool="peer_check", ok=True, agent_id="b",
                           result={"verdict":"changes","write_id":"v1","path":"file"})),
        ("file_write", dict(path="file", scope="shared", write_id="v2")),
    ]:
        db.execute("INSERT INTO traces VALUES('r',NULL,?,?)", (kind, json.dumps(payload)))
    report = diagnose(db, "r")
    assert "private" not in json.dumps(report)
    by_code = {finding["code"]: finding["examples"][0] for finding in report["findings"]}
    assert set(by_code) == {"invalid_json", "dispatch_without_settlement", "custom · invalid_scope"}
    assert by_code["invalid_json"]["turn_id"] == "one"
    assert by_code["dispatch_without_settlement"]["seq"] == 3
    checks = assess(report["metrics"], [{"metric":name, "op":"<=", "value":target} for name,target in (
        ("full_delivery_fraction", 1), ("tool_errors", 0), ("mean_input_tokens", 32))])
    assert [c["state"] for c in checks] == ["unscored","fail","pass"]
    with pytest.raises(ValueError):
        assess(report["metrics"], [{"metric":"input_tokens", "op":"import", "value":0}])
    db.close()


def test_token_pacing_reallocates_and_never_approves_spend():
    from swarm_lab.harness.context import turn_allowance, should_yield_tokens
    from swarm_lab.experiments.resolve import resolve_run_config
    assert turn_allowance(9000, 3, 3) == 1000
    assert turn_allowance(7200, 2, 3) == 1200
    assert turn_allowance(700, 1, 2) == 350
    assert turn_allowance(-1, 2, 3) == 0
    assert not should_yield_tokens(None, 900, 2)
    assert not should_yield_tokens(1200, 800, 2)
    assert should_yield_tokens(1199, 800, 2)
    assert should_yield_tokens(1000, 1300, 1)
    with pytest.raises(ValueError, match="synchronized"):
        resolve_run_config(dict(experiment="newsletter", provider="openai", scheduling="independent",
                                context_policy=dict(pace_tokens=True)))


def test_output_checks_are_limited_to_declared_artifacts():
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.output_constraints import OutputConstraint, check_outputs
    rule = dict(unit="lines", path="../other.md", minimum=1, maximum=20)
    with pytest.raises(ValueError, match="declared"):
        resolve_run_config(dict(experiment="newsletter", provider="openai", output_constraints=[rule]))
    with pytest.raises(ValueError, match="declared"):
        check_outputs({"ok.md": "test"}, lambda _: pytest.fail("read unexpected path"), [OutputConstraint(**rule)])
    with pytest.raises(ValueError, match="Minimum"):
        OutputConstraint(**{**rule, "maximum":2, "minimum":3})


def test_journal_compaction_preserves_explicit_corrections_over_repeated_activity():
    from swarm_lab.harness.memory import _compact_journal, journal_selection, JOURNAL_LIMIT

    text = "# Memory for a\n\n## Journal\n- Round 1: decision: old [memory:1.a.1.1]\n"
    text += "- Round 2: decision: revised [memory:2.a.1.1]\n"
    text += "".join(f"- Round {i}: fs_read abc.md\n" for i in range(3, 103))
    text += "".join(f"- Round {i}: fs_list {'x'*900}\n" for i in range(103, 130))
    compact = _compact_journal(text)
    assert len(compact) <= JOURNAL_LIMIT and "decision: old" not in compact
    notes = journal_selection([s for s in compact.splitlines() if s.startswith("- ")], 2)
    assert len(notes) == 2 and "decision: revised" in notes[-1]
    assert compact.count("fs_read abc.md") == 1


def test_estimate_exposes_assignments_without_starting_a_run(tmp_path):
    from swarm_lab.harness.models import mixed_ten
    from swarm_lab.harness.manager import RunManager
    from swarm_lab.providers.registry import ProviderRegistry
    manager = RunManager(tmp_path / "runs.sqlite", ProviderRegistry())
    try:
        result = manager.estimate(dict(experiment="newsletter", n_agents=10, provider="openai",
                                       agent_models=mixed_ten(), rounds=4, scheduling="rounds",
                                       staged_review=True, context_policy={"pace_tokens":True}))
        assert result["model_counts"] == {"gpt-6-luna":4, "mistral-large-latest":1,
                                          "mistral-5-0-flash":3, "mistral-5-0-nano":2}
        assert result["recent_usage"] is None and manager.store.list_runs() == []
    finally:
        manager.close()


def test_addressed_updates_dropped_by_prompt_fitting_remain_pending():
    from swarm_lab.harness.agent_turn import delivered_cursor, message_inputs
    from swarm_lab.harness.context import latest_teammate_updates, bound_heard
    lines = [f"[ref:msg-{i:032x}] peer: update {i}" for i in range(11)]
    pending, current = latest_teammate_updates(lines)
    fitted = bound_heard(pending)
    shown = message_inputs(fitted, "\n".join(fitted[-3:]), None)
    seen = delivered_cursor(current, pending, shown)
    remaining, current = latest_teammate_updates(lines, previous=seen)
    assert remaining == lines[:-3]
    shown = message_inputs(remaining, "\n".join(remaining), None)
    seen = delivered_cursor(current, remaining, shown)
    assert latest_teammate_updates(lines, previous=seen)[0] == []


def test_legacy_inbox_receipts_require_visible_entries_and_valid_tool_names():
    import json
    from swarm_lab.harness.agent_turn import message_inputs, supplied_refs
    from swarm_lab.harness.teamwork import parse_turn
    key = "1"*32
    item = {"id":key,"text":"closes at noon"}
    raw = json.dumps(dict(ok=True, tried={"tool":"inbox_read"}, result={"messages":[item]}))
    assert message_inputs([], json.dumps(item), raw) == {key:"inbox"}
    assert not message_inputs([], "truncated", raw)
    assert supplied_refs(["msg-"+key,"msg-unseen"], ["msg-"+key]) == ["msg-"+key]
    batch = [{"action":"tool","tool":"fs_list","args":{}}]*12
    for bad in ({"tool":["fs_list"]}, {"tool":"fs_read","args":["x"]}, {"action":["tool"]}):
        rejected = parse_turn(json.dumps({"actions":batch + [dict({"action":"tool"}, **bad)]}))
        assert rejected["broken"] and rejected["actions"] == []
