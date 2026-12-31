"""Structural invariants for panel routing and receipts. No simulated model calls."""
import pytest

from swarm_lab.harness.disputes import decide, plan_panels
from swarm_lab.harness.workspace import Workspace
from swarm_lab.harness.panel_replay import copy_files

grants = {"fs_read", "peer_check", "fs_write"}
people = {a: grants for a in ["editor", "objector", "supporter", "a", "b", "c"]}
people["observer"] = {"fs_read"}
votes = [dict(seq=i, reviewer=who, verdict=vote, evidence="Test passage against the assignment")
         for i, (who, vote) in enumerate([("objector","changes"), ("supporter","approve")], 1)]
target = dict(path="brief", version=4, author="editor", state="changes", reviews=votes, write_id="w4")
gate = {"checks": [target]}


def test_panel_routing_has_no_voter_author_or_prior_worker():
    jobs, blocked = plan_panels(gate, people, {"a"}, 2)
    assert not blocked and set(jobs) == {"b","c"}
    assert jobs["b"].disabled(None, grants) == ("fs_write",)
    assert not plan_panels(gate, people, set(), 0)[0]
    assert plan_panels(gate, people, {"a","b"}, 2)[1]["brief"]
    assert not plan_panels({"checks":[dict(target,reviews=votes[:1])]}, people, set(), 2)[0]
    assert not plan_panels(dict(gate, output_constraints=[dict(path="brief",met=False)]), people, set(), 2)[0]
    assert set(plan_panels(gate, people, set(), 2, dict(a="p",b="p",c="q"))[0]) == {"a","c"}


def test_exact_quote_requires_an_earlier_read():
    job = plan_panels(gate, people, set(), 2)[0]["a"]
    args = dict(quote="an exact passage")
    reads = [("t", "ref", "with an exact passage to check")]
    assert not job.receipt(args, reads, "t")
    assert not job.receipt(args, [], "later")
    assert not job.receipt(dict(quote="some different text"), reads, "later")
    assert job.receipt(args, reads, "later")["read_ref"] == "ref"


def test_panel_requires_distinct_unanimous_decisions_against_the_same_record():
    job = plan_panels(gate, people, set(), 2)[0]["a"]
    receipt = job.receipt(dict(quote="an exact passage"), [("t","r","an exact passage")], "later")
    approve = dict(panel=receipt, verdict="approve", evidence="test result", write_id="w4")
    def state(rows, original=votes, size=2):
        return decide(rows, {v["reviewer"]:v for v in original}, dict(agent_id="editor",write_id="w4"), size, people)
    first = [(3,"a",approve)]
    complete = [*first, (4,"b",approve)]
    assert not state(complete, size=0)
    assert not state([(3, "a", dict(approve, panel={}))])
    assert not state([(3, "a", dict(approve, verdict="abstain"))])
    assert state(complete)["state"] == "dismissed"
    assert state([*first,(4,"a",approve)])["state"] == "incomplete"
    assert state([*first,(4,"b",dict(approve, verdict="changes"))])["state"] == "upheld"
    assert not state(complete, [dict(votes[0],seq=5),votes[1]])
    assert not state([(4,"editor",approve), (5,"objector",approve)])
    assert not state([(4,"a",dict(approve, write_id="w3"))])


def test_replay_excludes_other_files_and_fails_closed_on_modified_content(tmp_path):
    source = Workspace(tmp_path/"source")
    destination = Workspace(tmp_path/"copy")
    source.write("review", "draft", agent_id="editor", round_index=1)
    source.write("notes/other", "other data", agent_id="editor", round_index=1)
    source.write("review", "revision", agent_id="editor", round_index=2)
    copy_files(source, destination, ["review"])
    assert destination.version("review") == 2
    assert destination.read_version("review") == source.read_version("review")
    assert destination.list_files() == ["review"]
    source.resolve("review").write_text("external change")
    with pytest.raises(ValueError, match="changed"):
        copy_files(source, Workspace(tmp_path/"new"), ["review"])


def test_read_bound_selectors_preserve_verbatim_text_and_never_join_lines():
    from swarm_lab.harness.disputes import label_passages
    page = "Heading\n\nA shared “passage” here.\nAnother view of the case."
    job = plan_panels(gate, people, set(), 2)[0]["a"]
    labeled = label_passages(page, "R")
    assert "[R:3] A shared “passage” here." in labeled
    reads = [("first", "R", page)]
    result = job.receipt(dict(passage="R:3"), reads, "second")
    assert result["quote"] == "A shared “passage” here."
    for args in [dict(passage="R:2"),dict(passage="X:3"),dict(passage="R:3", quote="Another view of the case."),
                 dict(quote="A shared ... here."),dict(passage=None)]:
        assert not job.receipt(args, reads, "second")
    assert not job.receipt(dict(passage="R:3"), reads, "first")
    assert "Decide now" in job.instruction(ready=True)


def test_live_panel_configuration_is_bounded_and_opt_in():
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.panel_replay import case_config

    with pytest.raises(ValueError, match="review limit"):
        case_config(None, 2, 90000, 0.2)
    base = dict(experiment="newsletter", n_agents=10, rounds=4, provider="openai", model="gpt-6-luna")
    assert not resolve_run_config(base).dispute_panel_size
    with pytest.raises(ValueError, match="correction rounds"):
        resolve_run_config(dict(base, dispute_panel_size=2))
    full = dict(base, staged_review=True, repair_rounds=1, dispute_panel_size=2)
    assert resolve_run_config(full).dispute_panel_size == 2
    for bad_size in [1, 8, True]:
        with pytest.raises(ValueError):
            resolve_run_config(dict(full, dispute_panel_size=bad_size))
    with pytest.raises(ValueError, match="panel-only"):
        resolve_run_config(dict(full, panel_source="0"*32))
    replay = dict(base, rounds=1, dispute_panel_size=2, panel_source="0"*32)
    assert resolve_run_config(replay).rounds == 1
    for config in (full, replay):
        with pytest.raises(ValueError, match="read evidence"):
            resolve_run_config(dict(config, context_policy={"calls_per_turn": 1}))
        assert resolve_run_config(dict(config, context_policy={"calls_per_turn": 2})).dispute_panel_size == 2
