"""Memory lifecycle contracts using real file stores and no model calls."""
from swarm_lab.harness.types import AgentState
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace


def test_recent_observations_use_capacity_without_language_ranking():
    from swarm_lab.harness.agents import remember
    from swarm_lab.harness.memory import consolidate_memory, note_memory
    for append in (remember, note_memory):
        agent = AgentState(id="a", role="participant", private_goal="x", incentive="shared", stance="",
                           memory=["summary: original clue"])
        for n, text in enumerate(["review", "meeting", "明日は雨", "résultat corrigé"], 1):
            append(agent, f"round {n}: {text}", 3)
        expected = ["summary: original clue", "round 3: 明日は雨", "round 4: résultat corrigé"]
        assert agent.memory == expected
        consolidate_memory(agent, 3, round_index=4, phase="work")
        assert agent.memory == expected
        append(agent, "next", 1)
        assert agent.memory == expected[:1]


def test_next_prompt_shows_recovery_once_even_after_a_legacy_checkpoint(tmp_path):
    from swarm_lab.harness.agent_harness import AgentHarness
    from swarm_lab.harness.context import summarize_memory
    from swarm_lab.harness.memory import consolidate_memory, record_tool_memory
    agent = AgentState(id="a", role="writer", private_goal="x", incentive="shared", stance="", memory=["clue"])
    harness = AgentHarness("a", SwarmSpace(tmp_path, ["a"]))
    try:
        record_tool_memory(agent, 3, "fs_write", "shared", "label.md", False, 8)
        previous = consolidate_memory(agent, 8, round_index=3, phase="work")
        agent.memory.insert(1, "summary: " + previous["summary"])
        harness.remember(previous["summary"], 3)
        harness.remember("fs_write label.md", 4)
        record_tool_memory(agent, 4, "fs_write", "shared", "label.md", True, 8)
        notes = summarize_memory(harness.memory_notes(agent.memory), limit=3)
        assert notes == ["clue", "round 4: fs_write shared label.md succeeded"]
        assert "failed" in harness.memory_file()
    finally:
        harness.close()


def test_delimited_keys_survive_replacement_rollover_and_focus_digest(tmp_path):
    from swarm_lab.harness.memory import current_note, journal_selection, update_memory_file
    from swarm_lab.harness.self_management import notes_digest
    space = SwarmSpace(tmp_path, ["a"])
    def invoke(tool, **args):
        return run_agent_tool(space, agent_id="a", round_index=1, tool=tool,
                              args=args, live_search=False)["result"]
    north = invoke("memory_write", key="観測: 北", value="晴れ")
    south = invoke("memory_write", key="観測: 南", value="曇り")
    first = invoke("memory_read")["memory"]
    corrected = invoke("memory_write", key="観測: 北", value="雨")
    assert corrected["replaces"] == north["memory_ref"]
    revised = invoke("memory_read")["memory"]
    assert notes_digest(first) != notes_digest(revised)
    for n in range(8):
        journal = update_memory_file(space.agent("a"), "a", str(n) + "x"*950, round_index=n)
    assert "older activity compacted" in journal
    assert notes_digest(journal) == notes_digest(revised)
    notes = journal_selection(journal.splitlines(), 2, explicit_only=True)
    assert len(notes) == 2 and "晴れ" not in str(notes)
    for key, receipt in [("観測: 北", corrected), ("観測: 南", south)]:
        assert current_note(journal, key) in notes
        assert invoke("memory_read", key=key)["memory_refs"] == [receipt["memory_ref"]]


def test_study_prompts_respect_the_selected_memory_window(tmp_path):
    from swarm_lab.experiments.capstone import prompts as capstone
    from swarm_lab.experiments.lunchbox import prompts as lunchbox
    from swarm_lab.experiments.newsletter import Newsletter
    from swarm_lab.harness.agent_harness import AgentHarness
    from swarm_lab.harness.context import summarize_memory
    from swarm_lab.harness.types import RunConfig
    harness = AgentHarness("a", SwarmSpace(tmp_path, ["a"]))
    try:
        config = RunConfig(context_policy={"memory_entries": 8})
        for n in range(9):
            harness.remember(f"topic{n}: memory/journal.md [memory:1.a.{n}.1]", 1)
        notes = summarize_memory(harness.memory_notes(["initial"]), limit=config.context_policy.memory_entries)
        assert len(notes) == 8 and "topic0" not in str(notes)
        agent = Newsletter().build_agents(config)[0]
        for render in (Newsletter().user_prompt, capstone.user_prompt, lunchbox.user_prompt):
            text = render(agent=agent, config=config, round_index=1, heard=[], workspace_listing="",
                          memory_notes=notes, last_tool_result=None)
            assert all(note in text for note in notes)
    finally:
        harness.close()


def test_recovery_updates_one_operation_and_preserves_other_failures():
    from swarm_lab.harness.memory import record_tool_memory, consolidate_memory
    agent = AgentState(id="a", role="participant", private_goal="check", incentive="shared", stance="",
                       memory=["initial clue"])
    for path in ("first.md","other.md"):
        record_tool_memory(agent, 1, "fs_write", "shared", path, False, 8)
    record_tool_memory(agent, 1, "fs_write", "private", "first.md", True, 8)
    record_tool_memory(agent, 1, "peer_check", "shared", "first.md", False, 8)
    record_tool_memory(agent, 2, "fs_write", "shared", "first.md", True, 8)
    summary = consolidate_memory(agent,8,round_index=2,phase="sleep")
    assert agent.memory[0] == "initial clue"
    body = "\n".join(summary["memory"])
    assert "fs_write shared first.md failed" not in body
    assert "fs_write shared first.md succeeded" in summary["summary"]
    assert "fs_write shared other.md failed" in body
    assert "peer_check shared first.md failed" in body


def test_decisions_revise_by_key_and_do_not_leak_between_agents(tmp_path):
    space = SwarmSpace(tmp_path, ["a","b"])
    def tool(op, who="a", **args):
        return run_agent_tool(space, agent_id=who, round_index=2, tool=op,
                              args=args, live_search=False)["result"]
    first = tool("memory_write",key="decision:scope",value="old",_action_ref="1.a.1.1")
    update = tool("memory_write",key="decision:scope",value="new",_action_ref="2.a.1.1")
    tool("memory_write",key="decision:time",value="after decision:scope",_action_ref="2.a.2.1")
    assert update["replaces"] == first["memory_ref"]
    assert not tool("memory_read",who="b",key="decision:scope")["value"]
    assert tool("memory_read",key="decision:scope")["memory_refs"] == ["2.a.1.1"]
    from swarm_lab.harness.memory import journal_selection
    lines = tool("memory_read")["memory"].splitlines()
    notes = journal_selection([s for s in lines if s.startswith("- ")],3)
    assert any("scope: new" in s for s in notes)
    assert any("time: after" in s for s in notes)
    assert not any("scope: old" in s for s in notes)


def test_memory_exposure_requires_a_complete_journal_note_in_fitted_prompt():
    from swarm_lab.harness.agent_turn import memory_inputs
    text = "Journal: Round 1: decision: yes [memory:1.a.1.1]"
    assert memory_inputs([text], "Notes\n- "+text) == ["1.a.1.1"]
    assert memory_inputs([text], "Quoted elsewhere [memory:1.a.1.1]") == []
    assert memory_inputs([text], text[:-8]) == []
    assert memory_inputs([], text) == []


def test_fully_delivered_messages_retire_for_one_recipient_only():
    import asyncio
    from swarm_lab.harness.collaboration import LocalMessageBoard
    from swarm_lab.harness.types import SwarmMessage
    log = []
    def board():
        return LocalMessageBoard(["a","b","c"], run_id="r", history_limit=3, tag_messages=True, record=log.append)
    source = board()
    for i in range(3):
        asyncio.run(source.publish(SwarmMessage(id=f"{i:032x}", run_id="r", sender="a", recipients=["b","c"],
                                               round=1, text="repeated body")))
    source.retire("b",{log[0].id:"board", log[1].id:"excerpt", log[2].id:"inbox"})
    restored = board()
    restored.restore(source.checkpoint())
    assert len(log) == 3
    assert len(asyncio.run(restored.inbox("c"))) == 3
    assert asyncio.run(restored.inbox("b")) == [f"[ref:msg-{log[1].id}] a: repeated body"]


def test_delivery_feedback_requires_definite_failure_without_side_effect():
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, failed_delivery
    call = ActionCall(dict(action="handoff", path="notes/a.md", to="b", text="private note"),
                      "t","t.1","openai",[],0,0,0)
    failed = ActionReceipt(call, dict(ok=False,error="missing file"))
    note = failed_delivery([failed])
    assert "missing file" in note and "notes/a.md" in note and "private note" not in note
    for outcome in [dict(ok=True),dict(ok=False,effect_unknown=True),dict(ok=False,delivered_to=["b"])]:
        assert failed_delivery([ActionReceipt(call,outcome)]) is None


def test_legacy_literal_quotes_are_part_of_the_key():
    from swarm_lab.harness.memory import current_note, journal_selection
    lines = ['- Round 1: "北": first [memory:1.a.1.1]', '- Round 2: 北: second [memory:2.a.1.1]']
    assert current_note("\n".join(lines), '"北"') == lines[0]
    assert journal_selection(lines, 2) == lines


def test_speaking_or_hearing_review_words_does_not_assign_agent_traits():
    from swarm_lab.harness.disposition import observe_dispositions
    from swarm_lab.harness.types import RunConfig, SwarmMessage, TraceEntry
    agents = [AgentState(id=name, role="peer", private_goal="x", incentive="shared", stance="")
              for name in ("east", "west")]
    message = SwarmMessage(id="m", run_id="r", round=1, sender="east", recipients=["west"],
                           text="The layout does not need review or handoff.")
    trace = TraceEntry(seq=1, run_id="r", ts="t", kind="interaction",
                       payload={"round": 1, "sender": "east", "recipient": "west", "text": message.text})
    observed = observe_dispositions(agents=agents, config=RunConfig(), prompts={}, traces=[trace], messages=[message])
    assert all(len(row["timeline"]) == 1 and not row["shifted"] for row in observed["agents"])


def test_missing_key_never_returns_an_incidental_reference(tmp_path):
    space = SwarmSpace(tmp_path, ["writer"])

    def invoke(tool, **args):
        return run_agent_tool(space, agent_id="writer", round_index=1, tool=tool,
                              args=args, live_search=False)["result"]

    stored = invoke("memory_write", key="estimate", value="Verify actual before use")
    assert invoke("memory_read", key="ESTIMATE")["memory_refs"] == [stored["memory_ref"]]
    for key in ("actual", "estim", "Journal"):
        read = invoke("memory_read", key=key)
        assert read["value"] is None and read["memory_refs"] == []
    assert "Verify actual" in invoke("memory_read")["memory"]
