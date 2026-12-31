"""Test trace semantics without launching models."""
from types import SimpleNamespace

from swarm_lab.harness.trace import record_stance_changes
from swarm_lab.harness.types import SwarmMessage


def test_stance_exposure_excludes_late_wrong_and_unaddressed_messages():
    rows = []
    trace = SimpleNamespace(add=lambda kind, data: rows.append((kind, data)))
    def message(key, step, sender, stance="b", to="a000"):
        return SwarmMessage(id=key, run_id="r", round=step, sender=sender,
                            recipients=[to], text=stance, stance=stance)
    heard = [message("one", 1, "a001"), message("two", 2, "a002"),
             message("late", 3, "a003"), message("wrong", 2, "a004", "c"),
             message("other", 2, "a005", to="a003")]
    agent = SimpleNamespace(id="a000", stance="b")
    for inbox in [heard, heard[2:]]:
        record_stance_changes(trace, round_index=3, agents=[agent], stances_before={"a000":"a"},
                              heard={"a000":inbox})
    assert [kind for kind, _ in rows] == ["interaction", "interaction"]
    assert [m["message_id"] for m in rows[0][1]["prior_matches"]] == ["one", "two"]
    assert rows[1][1]["prior_matches"] == []
    assert all(r["kind"] == "stance_change" and "sender" not in r for _,r in rows)


def test_end_of_sentence_does_not_decide_a_mixed_stance():
    from swarm_lab.harness.policy import infer_stance

    def infer(text):
        return infer_stance(text, vocabulary=["alpha", "beta"], fallback="beta")

    assert infer("We're all beta. Our neighbor is pushing alpha.") == "beta"
    assert infer("Two positions, alpha or beta.") == infer("Two positions, beta or alpha.")
    assert infer("I'm switching to alpha. Others are still beta.") == "alpha"
