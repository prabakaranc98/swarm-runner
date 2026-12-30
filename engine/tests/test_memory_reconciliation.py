"""Memory lifecycle contracts using real file stores and no model calls."""
from swarm_lab.harness.types import AgentState
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace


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
