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
