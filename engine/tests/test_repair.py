"""Host contracts and trace replay, without substituting model responses."""
import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness import repair
from swarm_lab.harness.acceptance import peer_tool
from swarm_lab.harness.kit import default_kit


def check(path, state, author, *critics, version=1):
    return dict(path=path, version=version, state=state, author=author, reviews=[
        dict(reviewer=actor, evidence=f"objection by {actor} on v{version}", verdict="changes")
        for actor in critics])


grants = {"fs_read", "fs_write", "peer_check"}
team = {"author": grants, "critic": grants, "another": grants, "observer": {"fs_read"}}


def test_missing_lead_keeps_a_writable_turn_until_someone_delivers():
    from swarm_lab.harness.acceptance import review_batches, review_instructions

    leads = {"train.csv": "another"}
    gate = {"checks": [check("data.tsv", "approved", "author"), check("train.csv", "missing", None, version=0)]}
    speakers = list(team)
    assert review_batches(speakers, gate, team, leads=leads) == [
        ("repair", ["author", "another", "observer"]), ("review", ["critic"])]
    assert "train.csv" in review_instructions("repair", gate, "another", leads=leads)
    assert "train.csv" not in review_instructions("review", gate, "critic", leads=leads)
    assert "draft" not in review_instructions("repair", gate, "observer", leads=leads, grants=team["observer"])
    edits, _ = repair.plan_corrections(gate, team, leads=leads)
    assert list(edits) == ["another"] and "Create missing files" in edits["another"].instruction()
    assert list(repair.plan_corrections(gate, {"critic": grants}, leads=leads)[0]) == ["critic"]
    assert review_batches(speakers, gate, team)[1][1] == ["critic", "another"]
    gate["checks"][1] = check("train.csv", "changes", "critic", "another")
    assert review_batches(speakers, gate, team, leads=leads)[1] == ("review", ["another"])
    assert list(repair.plan_corrections(gate, team, leads=leads)[0]) == ["critic"]


@pytest.mark.parametrize("reverse", (False, True))
def test_lead_priority_is_independent_of_checklist_order(reverse):
    checks = [check("metadata.csv", "changes", "another", "critic"), check("train.csv", "missing", None, version=0)]
    edits, blocked = repair.plan_corrections({"checks": checks[::-1] if reverse else checks}, team,
                                            leads={"train.csv": "another"})
    assert not blocked and set(edits) == {"another"}
    assert {t.path for t in edits["another"].targets} == {"train.csv", "metadata.csv"}


def test_version_routing_respects_grants_and_excludes_approved_files():
    before = {"checks": [check("a","changes","author","critic"), check("b","approved","another")]}
    edits, blocked = repair.plan_corrections(before, team)
    assert not blocked and list(edits) == ["author"]
    assert edits["author"].error("fs_write","shared","a",set()) is None
    for path, scope in [("b","shared"), ("a","private"), ("./a","shared")]:
        assert edits["author"].error("fs_write",scope,path,set())
    assert edits["author"].error("fs_write","shared","a",{"a"})
    after = {"checks":[check("a","needs review","author",version=2), check("b","approved","another")]}
    jobs, blocked = repair.plan_rechecks(before, after, team, edits)
    assert not blocked and list(jobs) == ["critic"]
    assert "objection by critic on v1" in jobs["critic"].instruction()
    kit = default_kit()
    kit.register(peer_tool({"a":"verify"}))
    assert set(jobs["critic"].disabled(kit, grants)) == {"fs_write"}
    assert set(edits["author"].disabled(kit, grants)) == {"peer_check"}
    assert jobs["critic"].error("peer_check","shared","b",set())


def test_existing_dissent_needs_the_original_reviewers_to_reconsider():
    gate = {"checks":[check("one","changes","author","another","critic")]}
    edits, _ = repair.plan_corrections(gate,team)
    jobs, blocked = repair.plan_rechecks(gate,gate,team,edits)
    assert set(jobs) == {"another", "critic"} and not blocked
    jobs, blocked = repair.plan_rechecks(gate,gate,{"author":grants,"new":grants},edits)
    assert not jobs and "one" in blocked
    assert not repair.plan_corrections(gate, {"other":grants})[0]


def test_missing_files_and_invalidated_dependencies_use_registered_peers():
    before = {"checks":[check("a","missing",None),check("b","approved","critic")]}
    edits, _ = repair.plan_corrections(before,team)
    assert set(edits) == {"author"}
    after = {"checks":[check("a","needs review","author"),check("b","needs review","critic")]}
    jobs, blocked = repair.plan_rechecks(before,after,team,edits)
    assert not blocked and "author" not in jobs and "observer" not in jobs
    assert all(t.path != "b" for t in jobs["critic"].targets)
    assert {t.path for j in jobs.values() for t in j.targets} == {"a","b"}


def test_cycle_cannot_add_turns_or_bypass_review_mode():
    payload = dict(experiment="newsletter", provider="openai", rounds=4, scheduling="rounds", repair_rounds=1)
    with pytest.raises(ValueError, match="staged review"):
        resolve_run_config(payload)
    payload["staged_review"] = True
    assert resolve_run_config(payload).rounds == 4
    with pytest.raises(ValueError, match="earlier rounds"):
        resolve_run_config({**payload, "repair_rounds":3})
    with pytest.raises(ValueError, match="synchronized"):
        resolve_run_config({**payload, "scheduling":"independent"})


def test_replay_separates_assignment_creation_and_independent_recheck():
    from swarm_lab.harness.repair_audit import RepairAudit
    audit = RepairAudit()
    initial = repair.summary({"checks": [check("one", "changes", "maker", "peer"), check("two", "approved", "peer")]})
    audit.event("round_started", None, dict(round=3, repair_cycle=dict(index=1, before=initial, blocked={})))
    for state in ["queued", "started", "finished"]:
        audit.event("agent_turn", "maker", dict(round=3, stage=state, targets=initial[:1], review_stage="correct"))
    audit.trace(2, "file_write", dict(round=3, path="one", agent_id="maker", scope="shared", write_id="new"))
    audit.trace(3, "file_write", dict(round=3, path="one", agent_id="maker", scope="private", write_id="secret"))

    def vote(seq, actor, version, ok=True):
        audit.trace(seq, "tool_call", dict(round=3, agent_id=actor, tool="peer_check", ok=ok, result=dict(
            path="one", verdict="approve", write_id=version, evidence="excluded from audit")))

    vote(1, "peer", "new")
    vote(4, "peer", "old")
    vote(5, "maker", "new")
    vote(6, "peer", "new", False)
    cycles, stats = audit.report(False)
    assert stats["repair_writes"] == 1 and stats["rechecked_revisions"] == 0
    assert len(cycles[0]["files"][0]["turns"]) == 1 and cycles[0]["status"] == "in progress"
    assert audit.report(True)[0][0]["status"] == "interrupted"
    assert "secret" not in str(cycles) and "excluded from audit" not in str(cycles)
    vote(7, "peer", "new")
    assert audit.report(False)[1]["rechecked_revisions"] == 1
    assert audit.report(False)[1]["resolved_targets"] == 0
    final = repair.summary({"checks": [check("one", "approved", "maker", version=2),
                                       check("two", "needs review", "peer")]})
    audit.event("round_ended", None, dict(round=3, repair_result=dict(after=final, blocked={"two":"unavailable"})))
    cycles, stats = audit.report(True)
    assert stats["repair_targets"] == stats["blocked_targets"] == stats["resolved_targets"] == 1
    assert stats["approved_regressions"] == 1 and cycles[0]["status"] == "finished"


def test_revised_files_go_back_to_each_available_critic():
    before = {"checks": [check("work", "changes", "author", "critic", "another")]}
    after = {"checks": [check("work", "needs review", "author", version=2)]}
    jobs, blocked = repair.plan_rechecks(before, after, team, {"author"})
    assert set(jobs) == {"critic", "another"} and not blocked


@pytest.mark.parametrize("unit,text,count", [("words","one two three",3), ("characters","ab🌏",3), ("lines","a\nb\nc",3)])
def test_proposed_submission_uses_the_same_configured_gate(unit, text, count):
    from swarm_lab.harness.output_constraints import OutputConstraint, submission_error
    rule = OutputConstraint(path="result", unit=unit, minimum=1, maximum=count-1)
    assert not rule.inspect(text)["met"]
    assert f"{count} {unit}" in submission_error("result", text, [rule])
    assert submission_error("elsewhere", text, [rule]) is None
    assert submission_error("result", "a", [rule]) is None


def test_invalid_mixed_batch_cannot_execute_partial_effects_and_tool_hint_uses_grants():
    from swarm_lab.harness.agent_turn import parse_actions
    batch = '{"actions":[{"action":"say","text":"done"},{"action":"custom_inspect"}]}'
    assert parse_actions(batch)["reason"] == "unsupported_action"
    rejected = parse_actions(batch, tools=frozenset({"custom_inspect"}))
    assert rejected["reason"] == "bare_tool" and not rejected["actions"]
    assert parse_actions('{"actions":[null,{"action":"pass"}]}')["reason"] == "invalid_action"


def test_alternating_pages_are_distinguished_by_version_and_offset():
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, repeated_reads
    def read(ref, path, version, offset=0):
        call = ActionCall(dict(tool="fs_read",args=dict(offset=offset)), "t", ref, "mistral", [], 0, 0, 0)
        return ActionReceipt(call, dict(ok=True, result=dict(write_id=version,scope="shared",path=path)))
    events = [read("a","one","old"),read("b","two","2"),read("c","one","old"),
              read("d","two","2",12000),read("e","one","new"),read("f","two","2")]
    assert repeated_reads(events, {"one":"new","two":"2"}) == {"f"}


def test_stale_nested_write_and_redundant_verdict_text_stay_out_of_context():
    import json
    from swarm_lab.harness.context import project_result
    receipt = dict(scope="shared",path="result",write_id="gone")
    raw = json.dumps(dict(ok=True, tool="fs_write", result={"wrote":receipt}))
    assert project_result(raw, {"result":"current"})[1]
    raw = json.dumps(dict(ok=True, tool="peer_check", result=dict(**receipt, verdict="changes", evidence="repeated text")))
    shown, stale = project_result(raw, {"result":"gone"})
    assert not stale and "changes" in shown and "repeated text" not in shown


@pytest.mark.parametrize("limit", [1, 2, 8])
def test_memory_never_summarizes_a_summary_or_evicts_the_seed(limit):
    from swarm_lab.harness.types import AgentState
    from swarm_lab.harness.memory import consolidate_memory, note_memory
    agent = AgentState(id="a", role="participant", private_goal="goal", incentive="shared", stance="",
                       memory=["private clue is 7"])
    for n in range(40):
        note_memory(agent, f"round {n} review " + "x"*1600, limit)
        result = consolidate_memory(agent, limit, round_index=n, phase="work")
        assert len(agent.memory) <= limit and agent.memory[0] == "private clue is 7"
        assert "summary:" not in result["summary"] and len(result["summary"]) < 700
        if limit >= 2:
            assert agent.memory[-1].startswith(f"round {n} review")


def test_temporary_assignment_replaces_standing_goal_only_in_this_prompt(tmp_path):
    from swarm_lab.harness.agent_harness import AgentHarness, SwarmSpace
    from swarm_lab.harness.types import AgentState
    from swarm_lab.experiments.newsletter import Newsletter
    from swarm_lab.schemas import ChatMessage

    config = resolve_run_config(dict(experiment="newsletter", provider="openai", rounds=4))
    actor = AgentState(id="a002", role="writer", private_goal="Write the original brief", incentive="shared", stance="")
    job = repair.Assignment("recheck", (repair.Target("other", 2, "peer", "needs review", ()),))
    harness = AgentHarness(actor.id, SwarmSpace(tmp_path, [actor.id, "peer"]))
    try:
        harness.goal_note = "Your own goal: " + actor.private_goal
        harness.profile_notes = ("Keep everything local", harness.goal_note)
        system = Newsletter().system_prompt(job.prompt_agent(actor), config)
        prompt = harness.with_environment([ChatMessage(role="system", content=system)],
                                          assignment=job.goal(), actions=True)[0].content
        assert job.goal() in prompt and "Write the original brief" not in prompt
        assert "Keep everything local" in prompt and actor.private_goal == "Write the original brief"
        assert actor.private_goal in harness.with_environment([ChatMessage(role="system", content="Work")])[0].content
        assert "other" in job.error("peer_check","shared","wrong",set())
    finally:
        harness.close()


def test_tool_shorthand_only_wraps_exact_granted_envelopes():
    import json
    from swarm_lab.harness.agent_turn import parse_actions
    tools = frozenset({"inspect_local"})
    item = dict(action="inspect_local", args=dict(path="work",scope="shared"), uses=["a"])
    def parse(raw):
        return parse_actions(json.dumps(raw), tools=tools, shorthand=True)
    assert not parse_actions(json.dumps(item))["actions"]
    assert parse(item) == {"actions":[dict(item, action="tool", tool="inspect_local")], "shorthand":["inspect_local"]}
    for override in (dict(action="ungranted"), dict(tool="different"), dict(to="wrong"), dict(args=None)):
        assert parse({**item, **override})["broken"]


def test_review_excerpt_keeps_both_ends_without_guessing_missing_evidence():
    import json
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, evidence_excerpt, recent_evidence
    text = "Opening" + "x"*900 + "Closing"
    for cap in (0,1,12,20,21,22,350,1000):
        assert len(evidence_excerpt(text,cap)) <= cap
    call = ActionCall(dict(tool="fs_read",args={"path":"file"}), "t","id","openai",[],0,0,0)
    receipt = ActionReceipt(call, dict(ok=True,result=dict(read_ref="id",content=text)))
    output = recent_evidence([receipt], "", limit=550, excerpt_chars=350)
    assert len(output) <= 550
    result = json.loads(output)["result"]
    assert result["excerpt"].startswith("Opening") and result["excerpt"].endswith("Closing")
    assert result["partial"] and result["page_chars"] == len(text) and "middle omitted" in result["excerpt"]


def test_quorum_after_revision_and_reserve_after_silence():
    row = dict(check("draft", "needs review", "author", version=2), write_id="new")
    gate = dict(checks=[row], required_reviewers=2, reviewers=[])
    people = dict(team, spare=grants)
    primary, _ = repair.plan_rechecks(gate, gate, people, {"author"})
    assert len(primary) == 2 and not (set(primary) & {"author", "observer"})
    voted = next(iter(primary))
    row.update(state="approved", reviews=[dict(reviewer=voted, verdict="approve")])
    gate["reviewers"] = [voted]
    reserve = repair.plan_uncovered(gate, people, set(primary) | {"author"}, primary)
    assert len(reserve) == 1 and set(reserve).isdisjoint(primary)
    # A fresh cycle must also recover a gate with all files approved but too few people.
    more, _ = repair.plan_rechecks(gate, gate, people, set())
    assert len(more) == 1 and not ({voted, "author"} & set(more))
    gate["reviewers"].extend(more)
    assert not repair.plan_rechecks(gate, gate, people, set())[0]


def test_quorum_never_replaces_a_dissenting_peer():
    row = dict(check("draft", "changes", "author", "critic"), write_id="old")
    gate = dict(checks=[row], required_reviewers=2, reviewers=[])
    jobs, _ = repair.plan_rechecks(gate, gate, team, {"author"})
    assert set(jobs) == {"critic"}
    assert not repair.plan_uncovered(gate, team, {"author", "critic"}, jobs)
