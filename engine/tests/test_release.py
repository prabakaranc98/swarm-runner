from types import SimpleNamespace

import pytest

from swarm_lab.experiments.collective import cast_vote, tally
from swarm_lab.harness.context import latest_teammate_updates
from swarm_lab.harness.activity import behavior_summary
from swarm_lab.harness.types import TraceEntry


def vote(seq, voter, choice, revision=1, ok=True):
    return TraceEntry(seq=seq, run_id="election", ts="t", kind="tool_call", payload={
        "tool": "cast_vote", "agent_id": voter, "ok": ok, "result": {"revision": revision, "choice": choice},
    })


def test_rule_election_is_independently_replayable():
    rows = [vote(1, "a", "consensus"), vote(2, "b", "majority"), vote(3, "c", "abstain")]
    voters = ["a", "b", "c"]
    assert tally(voters, [])["state"] == "no_quorum"
    assert tally(voters, rows)["state"] == "undecided"
    rows[2] = vote(3, "c", "majority")
    rows += [vote(4, "c", "consensus"), vote(5, "bogus", "majority"), vote(6, "b", "majority", 2)]
    result = tally(voters, rows[::-1])
    assert result["winner"] == "majority" and result["ignored"] == 3
    assert result["counts"] == {"majority": 2, "consensus": 1, "abstain": 0}
    assert tally(voters, [vote(1, "a", "consensus", 2), vote(2, "b", "consensus", ok=False)])["cast"] == 0


@pytest.mark.parametrize("change", [{"revision": True}, {"choice": "tie"}, {"voter": "other"}])
def test_ballot_rejects_invalid_arguments(change):
    with pytest.raises(ValueError):
        cast_vote(space=SimpleNamespace(private={"a"}), agent_id="a",
                  args={"revision": 1, "choice": "majority", **change})


def test_multiple_updates_per_peer_survive_one_activation():
    messages = ["a: draft ready", "a: check sources", "b: acknowledged"]
    new, cursor = latest_teammate_updates(messages)
    assert new == messages
    assert latest_teammate_updates(messages[1:] + ["a: revised"], previous=cursor)[0] == ["a: revised"]


def test_behavior_does_not_credit_reading_as_work_product():
    def event(seq, kind, **fields):
        return TraceEntry(seq=seq, run_id="r", ts="t", kind=kind, payload=fields)
    traces = [
        event(1, "tool_call", tool="fs_read", scope="shared", agent_id="a", ok=True, result={"author": "b"}),
        event(2, "file_write", scope="private", agent_id="a", path="private.md", tool="fs_write"),
        event(3, "file_write", scope="shared", agent_id="b", path="deck.html", tool="marp_render"),
    ]
    stats = behavior_summary(traces, [], {"a", "b"})
    assert stats["peer_reads"] == 1
    assert stats["linked_writes"] == stats["shared_writes"] == 0
    assert stats["last_write"] is None


def test_withholding_keeps_the_clue_out_of_the_broadcast():
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.experiments.runtime import experiment_mock_reply, experiment_parse_reply
    from swarm_lab.harness.agents import build_agents

    config = resolve_run_config(dict(experiment="public_goods", provider="mock", n_agents=8,
                                     incentive="individual", seed=7))
    for agent in build_agents(config):
        text = experiment_mock_reply(agent=agent, config=config, round_index=1, heard=[])
        assert "WITHHOLD" in text and agent.stance.lower() not in text.lower()
        assert experiment_parse_reply(text, config, agent.stance).stance == agent.stance


def test_isolated_profiles_and_unenrolled_agent_rejection(tmp_path):
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.swarm_harness import SwarmHarness
    from swarm_lab.harness.workspace import SwarmSpace
    from swarm_lab.schemas import ChatMessage

    with pytest.raises(ValueError, match="Unknown agent"):
        resolve_run_config({"experiment": "curriculum_2027", "agent_goals": {"a010": "unassigned"}})
    config = resolve_run_config({"experiment": "curriculum_2027", "n_agents": 3,
                                 "agent_goals": {"a000": "budget check", "a001": "verify sources"},
                                 "agent_behavior": {"a002": "invite disagreement"},
                                 "secondary_incentives": dict.fromkeys(["a000", "a001", "a002"], "speak_less")})
    study = get_teamwork_plugin(config.experiment)
    agents = study.build_agents(config)
    swarm = SwarmHarness(SwarmSpace(tmp_path, [a.id for a in agents]), agents, config, study)
    try:
        prompts = [swarm.harness(a.id).with_environment([ChatMessage(role="system", content="Task")])[0].content
                   for a in agents]
        for i, note in enumerate(["budget check", "verify sources", "invite disagreement"]):
            assert [note in prompt for prompt in prompts] == [i == 0, i == 1, i == 2]
        assert all("minimize messages" in prompt for prompt in prompts)
    finally:
        swarm.close()


def test_product_3d_requires_geometry_beyond_a_wireframe(tmp_path):
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.workspace import SwarmSpace

    space = SwarmSpace(tmp_path, ["a000"])
    for path, text in [("design.md", "A school lunchbox."), ("lunchbox.html", "<svg></svg>")]:
        space.shared.write(path, text, agent_id="a000", round_index=1)
    assert get_teamwork_plugin("lunchbox_design").required_artifact_report(space)["ok"]
    assert not get_teamwork_plugin("product_3d").required_artifact_report(space)["ok"]


@pytest.mark.parametrize("mode", ["independent", "rounds"])
@pytest.mark.asyncio
async def test_ten_agent_curriculum(tmp_path, mode):
    from swarm_lab.config import Settings
    from swarm_lab.harness.manager import RunManager
    from swarm_lab.providers.registry import ProviderRegistry

    manager = RunManager(tmp_path / "runs.sqlite", ProviderRegistry(Settings(_env_file=None)))
    try:
        run = await manager.start(dict(experiment="curriculum_2027", provider="mock", scheduling=mode, concurrency=2))
        await manager._tasks[run.id]
        replay = manager.replay(run.id, view="dashboard")
        obs = replay["teamwork"]
        assert replay["metrics"]["task_success"]
        assert obs["behavior"]["writers"] == 10 and obs["behavior"]["peer_reads"] > 0
        assert len(obs["artifact_checks"]) == 10 and obs["deck_markdown"].count("Exercise - ") == 10
        assert all(row["met"] for row in obs["artifact_checks"])
    finally:
        manager.close()


def test_policy_audit_is_bounded_and_rejects_spoofing(tmp_path):
    from swarm_lab.experiments.discovery import audit, candidates
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.workspace import SwarmSpace

    for args in ({"a": 1, "b": True}, {"a": 9, "b": 0}, {"a": 1, "b": 2, "split": "test"}):
        with pytest.raises(ValueError):
            audit(args=args)
    with pytest.raises(ValueError):
        resolve_run_config({"experiment": "mobile_planner", "starting_weights": [2, 1]})
    space = SwarmSpace(tmp_path, ["a000", "a001"])
    path = "strategies/a000.json"
    data = '{"a":1,"b":-1,"lesson":"Shorter jobs come first."}'
    space.shared.write(path, data, agent_id="a001", round_index=1)
    assert candidates(space) == []
    space.shared.write(path, data, agent_id="a000", round_index=2)
    assert candidates(space)[0]["agent"] == "a000"
    space.shared.resolve(path).write_text(data + " ")
    assert candidates(space) == []


@pytest.mark.asyncio
async def test_policy_transfer_uses_new_instances_and_keeps_harness_fixed(tmp_path):
    from swarm_lab.config import Settings
    from swarm_lab.harness.manager import RunManager
    from swarm_lab.providers.registry import ProviderRegistry
    from swarm_lab.experiments.discovery import score

    manager = RunManager(tmp_path / "runs.sqlite", ProviderRegistry(Settings(_env_file=None)))
    try:
        prior = (0, 0)
        for seed in (7, 8):
            run = await manager.start(dict(experiment="dispatch_search", seed=seed, n_agents=3,
                                           provider="mock", starting_weights=prior))
            assert run.id in {r["id"] for r in manager.store.active_progress()}
            await manager._tasks[run.id]
            obs = manager.replay(run.id, view="dashboard")["teamwork"]
            assert manager.store.active_progress() == []
            trial = obs["policy_trial"]
            assert len(obs["policies"]) == 3
            assert trial["baseline_cost"] == score(*prior, f"heldout/{seed}")
            assert trial["agent"] == obs["policies"][0]["agent"]
            assert trial["candidate_cost"] == score(*trial["weights"], f"heldout/{seed}")
            prior = tuple(trial["weights"])
    finally:
        manager.close()


def test_skill_proposals_require_review_and_agent_grants():
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.experiments.resolve import resolve_run_config
    from swarm_lab.harness.capabilities import resolve_capabilities
    from swarm_lab.harness.skills import propose_skill

    study = get_teamwork_plugin("open_collective")
    agents = ["a000", "a001"]
    config = resolve_run_config({"experiment": study.id, "n_agents": 2})
    before = resolve_capabilities(study, config, agents)
    assert all("propose_skill" not in tools for tools in before.permissions.values())
    args = {"instructions": "Check the shared file before each revision.", "observation": "A stale edit lost work."}
    proposal = propose_skill(agent_id="a000", args=args)
    assert not proposal["activated"] and before.skills["a000"] == ()
    with pytest.raises(ValueError):
        propose_skill(agent_id="a000", args={**args, "permissions": ["python"]})
    trial = resolve_run_config({"experiment": study.id, "n_agents": 2,
                                "trial_skills": {"a001": proposal["instructions"]}})
    after = resolve_capabilities(study, trial, agents)
    assert before.fingerprint() != after.fingerprint()
    assert "skill_read" not in after.permissions["a000"] and "skill_read" in after.permissions["a001"]
    read = after.kit.get("skill_read").handler
    assert read(agent_id="a001", args={"name": "trial"})["version"] == proposal["version"]
    with pytest.raises(ValueError):
        read(agent_id="a000", args={"name": "trial"})
    with pytest.raises(ValueError):
        resolve_run_config({"experiment": study.id, "n_agents": 2, "trial_skills": {"a002": args["instructions"]}})


def test_old_checkpoint_accepts_only_absent_optional_features():
    from swarm_lab.harness.manager import StudyRecoveryError, _validate_recovery_capabilities
    from swarm_lab.harness.types import RunConfig

    config = RunConfig(scheduling="independent")
    old = config.model_dump(mode="json", exclude={"starting_weights", "shared_brief", "trial_skills"})
    checkpoint = {"config": old.copy()}
    _validate_recovery_capabilities(config, checkpoint)
    assert checkpoint["config"] == config.model_dump(mode="json")
    for key, value in [("budget_tokens", 99), ("shared_brief", "change the objective"),
                       ("trial_skills", {"a000": "different instructions"})]:
        with pytest.raises(StudyRecoveryError):
            _validate_recovery_capabilities(config.model_copy(update={key: value}), {"config": old.copy()})


@pytest.mark.parametrize("name", ["startup_studio", "calendar_studio", "newsletter"])
def test_studios_require_live_models(name):
    from swarm_lab.experiments.resolve import resolve_run_config

    with pytest.raises(ValueError, match="live model"):
        resolve_run_config({"experiment": name, "provider": "mock"})


def test_mistral_public_answer_and_assignment_prices():
    from swarm_lab.providers.mistral_provider import answer_text
    from swarm_lab.harness.budget import estimate_cost, token_cost
    from swarm_lab.harness.types import RunConfig

    assert answer_text([{"type": "thinking", "text": "ignored"}, {"type": "text", "text": "first"},
                        SimpleNamespace(type="text", text=" second")]) == "first second"
    assert answer_text(None) == ""
    config = RunConfig(experiment="startup_studio", provider="mistral", n_agents=2, rounds=1,
                       max_tokens=1000, model="mistral-5-0-nano", agent_models={"a001": "mistral-large-latest"})
    cost = estimate_cost(config, config.model)
    assert cost.estimated_usd == pytest.approx(sum(
        token_cost("mistral", 360, 3000, m) for m in [config.model, "mistral-large-latest"]))
    assert token_cost("mistral", 1000000, 1000000, "mistral-5-0-flash") == .81


def test_studio_identity_rejects_different_products():
    from swarm_lab.experiments.studio import identity_check

    files = {"decision.md": "# ReturnReady", "prototype.html": "<title>FixLog</title>"}
    assert not identity_check(files)[0]
    files["prototype.html"] = "<title>ReturnReady — preview</title>"
    assert identity_check(files)[0]


def test_acceptance_requires_read_revision_and_distinct_peers(tmp_path):
    from swarm_lab.harness.acceptance import evaluate, peer_tool
    from swarm_lab.harness.tools import read_handler
    from swarm_lab.harness.workspace import SwarmSpace

    space = SwarmSpace(tmp_path, ["a", "b", "c"])
    path = "artifact.md"
    criteria = {path: "Check evidence"}
    rows = []
    state = lambda: evaluate(criteria, space, rows, {"ok": True})

    def review(who, verdict):
        result = peer_tool(criteria).handler(space=space, agent_id=who, args={
            "path": path, "verdict": verdict, "evidence": "Check receipt for the current version."})
        rows.append(SimpleNamespace(kind="tool_call", payload={
            "tool": "peer_check", "agent_id": who, "ok": True, "result": result}))

    space.shared.write(path, "first", agent_id="a", round_index=1)
    with pytest.raises(ValueError, match="another agent"):
        review("a", "approve")
    with pytest.raises(ValueError, match="fs_read"):
        review("b", "approve")
    for reviewer in ["b", "c"]:
        read_handler(space=space, workspace=space.shared, agent_id=reviewer, args={"path": path})
        review(reviewer, "approve")
    assert not state()["accepted"]
    review("b", "changes")
    space.shared.write(path, "revised", agent_id="a", round_index=2)
    with pytest.raises(ValueError, match="fs_read"):
        review("b", "approve")
    for reviewer in ["b", "c"]:
        read_handler(space=space, workspace=space.shared, agent_id=reviewer, args={"path": path})
        review(reviewer, "approve")
    assert state()["accepted"]
    from swarm_lab.harness.output_constraints import OutputConstraint
    sizes = [OutputConstraint(path=path, unit="words", minimum=2, maximum=3)]
    checked = evaluate(criteria, space, rows, {"ok": True}, constraints=sizes)
    assert not checked["accepted"] and checked["checks"][0]["state"] == "changes"
    assert checked["output_constraints"][0]["observed"] == 1
    assert sizes[0].inspect("two words")["met"]
    assert not sizes[0].inspect("over the maximum length")["met"]
    review("b", "changes")
    assert not state()["accepted"]
    space.shared.write(path, "third", agent_id="a", round_index=3)
    assert not state()["accepted"] and not state()["reviewers"]


def test_firecrawl_never_calls_network_offline():
    from swarm_lab.harness.tools import firecrawl_search, ToolError

    with pytest.raises(ToolError, match="live run"):
        firecrawl_search(args={"query": "calendar"}, live_search=False)


def test_addressed_history_and_ack_preserve_recipient_boundaries(tmp_path):
    from swarm_lab.harness.communication_audit import inbox_read, handoff_ack
    from swarm_lab.harness.workspace import SwarmSpace

    space = SwarmSpace(tmp_path, ["a", "b", "c"])
    space.inbox_page = lambda recipient, offset: [
        SimpleNamespace(id="1", round=1, sender="a", text="project file", recipients=["b"])]
    assert inbox_read(space=space, agent_id="c", args={})["messages"] == []
    assert inbox_read(space=space, agent_id="b", args={})["messages"][0]["id"] == "1"
    with pytest.raises(ValueError):
        inbox_read(space=space, agent_id="c", args={"recipient": "b"})
    space.note_handoff("b", from_agent="a", path="brief.md", excerpt="notes", handoff_id="item")
    payload = {"handoff_id": "item", "note": "Needs a date", "status": "blocked"}
    assert handoff_ack(space=space, agent_id="b", args=payload)["to_agent"] == "a"
    with pytest.raises(ValueError):
        handoff_ack(space=space, agent_id="c", args=payload)


def test_research_receipts_ignore_briefings_and_invented_links():
    from swarm_lab.harness.acceptance import research_receipts

    def result(source, url):
        return SimpleNamespace(kind="tool_call", payload={
            "tool": "web_search", "ok": True,
            "result": {"source": source, "query": "Alternatives", "hits": [{"url": url}]}})
    rows = [result("web", "https://a.example/test"), result("briefing", "https://b.example/")]
    report = research_receipts(rows, "[link](https://a.example/test) https://b.example/ https://c.example/")
    assert report["matched_hosts"] == ["a.example"]
    assert report["memo_urls"] == 3


def test_decision_revision_invalidates_dependent_review(tmp_path):
    from swarm_lab.harness.acceptance import evaluate, peer_tool
    from swarm_lab.harness.tools import read_handler
    from swarm_lab.harness.workspace import SwarmSpace

    from swarm_lab.harness.review_policy import Dependency, ReviewPolicy
    policy = ReviewPolicy(dependencies=(Dependency("decision.md", ("index.html",)),))
    space = SwarmSpace(tmp_path, ["a", "b"])
    criteria = {"decision.md": "decision", "index.html": "landing page"}
    for path in criteria:
        space.shared.write(path, "one", agent_id="a", round_index=1)
        read_handler(space=space, workspace=space.shared, agent_id="b", args={"path": path})
    review = peer_tool(criteria, policy).handler(space=space, agent_id="b", args={
        "path": "index.html", "verdict": "approve", "evidence": "Landing page matches the current name."})
    trace = SimpleNamespace(kind="tool_call", payload={
        "tool": "peer_check", "agent_id": "b", "ok": True, "result": review})
    assert evaluate(criteria, space, [trace], {"ok": True}, policy=policy)["checks"][-1]["state"] == "approved"
    space.shared.write("decision.md", "two", agent_id="a", round_index=2)
    assert "recheck" in evaluate(criteria, space, [trace], {"ok": True}, policy=policy)["checks"][-1]["state"]


def test_agent_sees_only_own_first_valid_ballot(tmp_path):
    from swarm_lab.harness.store import RunStore
    store = RunStore(tmp_path / "votes.db")
    try:
        for entry in (vote(1, "a", "abstain", ok=False), vote(2, "a", "majority", 2),
                      vote(3, "a", "consensus"), vote(4, "a", "majority")):
            store.append_trace(entry)
        assert store.first_ballot("election", "a") == "consensus"
        assert store.first_ballot("election", "b") is None
        assert store.first_ballot("other", "a") is None
    finally:
        store.close()


def test_roundup_requires_prewrite_sources_and_current_peer():
    from swarm_lab.experiments.capstone.evidence import coverage
    from swarm_lab.experiments.capstone.references import REFERENCES

    def trace(seq, tool, **result):
        return TraceEntry(seq=seq, run_id="r", ts="t", kind="tool_call", payload={
            "agent_id": "a001", "tool": tool, "ok": True, "result": result,
        })
    refs = [next(r for r in REFERENCES if r.id == key) for key in ("standards", "gpt55", "audit", "claude56")]
    identity = {"path": "slides.md", "write_id": "w", "sha256": "abc"}
    write = TraceEntry(seq=10, run_id="r", ts="t", kind="file_write",
                       payload={**identity, "agent_id": "a000", "scope": "shared"})
    md = "\n---\n".join(f"2026 [{r.id}]({r.url})" for r in refs)
    reads = [trace(j+1, "source_reference", reference=vars(r)) for j, r in enumerate(refs)]
    approval = trace(11, "peer_check", **identity, verdict="approve")
    assert all(c["met"] for c in coverage(md, identity, reads + [write, approval]))
    late = trace(12, "source_reference", reference=vars(refs[-1]))
    assert [c["met"] for c in coverage(md, identity, reads[:-1] + [write, approval, late])] == [False, False, True]
    changes = trace(12, "peer_check", **identity, verdict="changes")
    assert not coverage(md, identity, reads + [write, approval, changes])[-1]["met"]
    assert not coverage(md + " [claim](https://made-up.invalid)", identity, reads + [write])[0]["met"]


def test_turn_evidence_keeps_recent_read_ids_within_budget():
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, recent_evidence, visible_refs
    def read(n, path, ok=True):
        action = {"action": "tool", "tool": "fs_read", "args": {"path": path, "scope": "shared"}}
        call = ActionCall(action, "t", n, "mistral", [], 0, 0, 0)
        return ActionReceipt(call, {"ok": ok, "result": {"read_ref": n, "content": "x" * 5000}})
    events = [read("one", "a"), read("two", "a"), read("three", "b"), read("bad", "c", False)]
    retained = recent_evidence(events, '{"read_ref": "three"}', 1100)
    assert len(retained) <= 1100
    assert visible_refs((), retained, retained) == ["two"]
    assert visible_refs((), "clipped", retained) == []


@pytest.mark.parametrize("missing", [None, "", "    ", {"content": "nested"}])
def test_missing_file_content_cannot_replace_another_agents_work(missing):
    from swarm_lab.harness.tools import ToolError, write_handler
    with pytest.raises(ToolError, match="args.content"):
        write_handler(args={"path": "notes/research.md", "content": missing})


def test_newsletter_identical_text_fails_reader_distinction():
    from swarm_lab.experiments.newsletter import evaluate_editions, READERS
    repeated = "Subject - an issue\n" + "same passage " * 42 + "\nReply - what do you think?"
    checks = evaluate_editions({"pitch.md": repeated, **dict.fromkeys(READERS, repeated)})
    assert all(c["met"] for c in checks[:-1])
    assert not checks[-1]["met"]


def test_tool_shaped_direct_message_keeps_recipient():
    from swarm_lab.harness.agent_turn import parse_actions
    data = parse_actions('{"action":"tool","tool":"say","args":{"to":"a002","text":"read the correction"}}')
    assert data["actions"] == [{"action": "say", "to": "a002", "text": "read the correction"}]
    unexpected = parse_actions('{"action":"tool","tool":"say","args":{"recipient":"a003","text":"private"}}')
    assert unexpected["reason"] == "invalid_message"
    assert parse_actions('{"action":"say","message":"draft ready"}')["actions"][0]["text"] == "draft ready"
    assert parse_actions('{"action":"say","args":{"to":"a001","text":"hello"}}')["actions"][0]["to"] == "a001"
    assert parse_actions('{"action":"say","to":"a003","args":{"to":"a001","text":"hello"}}')["broken"]


def test_messages_checked_at_send_time_and_summary_refreshes(tmp_path):
    from swarm_lab.harness.store import RunStore
    from swarm_lab.harness.types import SwarmEvent

    store = RunStore(tmp_path / "audit.db")
    try:
        assert store.participation("r", 2, None, None)["communication"]["messages"] == 0
        def event(seq, kind, **payload):
            store.append_trace(TraceEntry(seq=seq, run_id="r", ts="t", kind=kind, payload=payload))
        def say(seq, text):
            payload = dict(message_id=str(seq), sender="a000", recipients=["a001"], text=text)
            event(seq, "communication", **payload)
            store.append_event(SwarmEvent(run_id="r", seq=seq, ts="t", kind="message", agent_id="a000", payload=payload))
        event(1, "file_write", path="notes/a.md", scope="private", bytes=10)
        say(2, "I wrote notes/a.md")
        event(3, "file_write", path="notes/a.md", scope="shared", bytes=10)
        say(4, "Published notes/a.md for review.")
        say(5, "Published notes/a.md for review.")
        say(6, "…")
        flags = store.message_flags("r")
        assert "No earlier shared write" in flags["2"][0] and "4" not in flags
        assert flags["5"] == ["Repeated text"] and flags["6"] == ["No words delivered"]
        assert store.participation("r", 2, None, None)["communication"]["messages"] == 4
    finally:
        store.close()


def test_storyboard_renderer_limits_and_visibility():
    from swarm_lab.experiments.storyboard import render, svg
    cast = "A\nbox 2 2 8 8 1\ndot 3 4 2\ndot 5 6 3\ndot 7 7 2\ndot 6 4 3\n"
    cast += cast.replace("A", "B").replace("8 8 1", "8 8 4")
    scene = "caption <script>test</script>\nbox 0 0 96 64 8\nline 1 2 3 4 B\nstamp A 10 20 1"
    _, rows = render(cast, scene)
    assert len(rows) == 64 and len(rows[0]) == 96 and rows[24][13] == "2"
    assert "script" not in svg(rows)
    with pytest.raises(ValueError, match="hidden"):
        render(cast, scene+"\nbox 0 0 96 64 0")
    with pytest.raises(ValueError, match="Invalid"):
        render(cast, scene+"\nbox 0 0 999999 64 0")


def test_parallel_measurement_counts_invocations_and_closes_failed_retries():
    import json
    import sqlite3
    from contextlib import closing
    from swarm_lab.harness.parallel import measure

    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE runs(id, config_json);
            INSERT INTO runs VALUES('trace', '{"concurrency":2,"scheduling":"rounds"}');
            CREATE TABLE traces(run_id, seq INTEGER PRIMARY KEY, ts, kind, payload_json);
        """)

        def event(second, actor, kind, **payload):
            db.execute("INSERT INTO traces VALUES('trace',NULL,?,?,?)", (
                f"2026-12-30T00:00:{second:02d}+00:00", kind, json.dumps(dict(agent_id=actor, **payload))))

        assert measure(db, "missing") is None
        assert measure(db, "trace")["occupancy"] is None
        for actor in ("a000", "a001"):
            event(0, actor, "agent_turn", stage="started", round=1, queue_ms=30)
        event(1, "a000", "model_attempt", state="dispatch", reservation_kind="estimated", attempt_id="r1")
        event(1, "a000", "model_attempt", state="transport_started", attempt_id="r1", invocation=1)
        event(2, "a001", "model_attempt", state="dispatch", reservation_kind="verified", attempt_id="r2")
        event(3, "a000", "model_attempt", state="transport_failed", attempt_id="r1", invocation=1)
        event(4, "a000", "model_attempt", state="transport_started", attempt_id="r1", invocation=2)
        event(5, "a001", "model_attempt", state="settled", reservation_kind="verified", attempt_id="r2")
        event(5, "a001", "agent_turn", stage="finished", round=1)
        event(6, "a000", "model_attempt", state="transport_returned", attempt_id="r1", invocation=2)
        event(7, "a000", "agent_turn", stage="finished", round=1)
        report = measure(db, "trace")
        assert report["peak_calls"] == report["peak_turns"] == 2
        assert report["seconds_by_active_calls"] == {0: 2, 1: 3, 2: 2}
        assert report["failed_calls"] == 1
        assert report["turns_open"] == report["unmatched_transports"] == report["same_agent_overlaps"] == 0
        assert report["occupancy"] == round(12 / 14, 4)
        assert report["median_queue_ms"] == 30


def test_action_contract_without_any_review_notice(tmp_path):
    from swarm_lab.harness.agent_harness import AgentHarness
    from swarm_lab.harness.agent_turn import parse_actions
    from swarm_lab.harness.workspace import SwarmSpace
    from swarm_lab.schemas import ChatMessage
    import json

    space = SwarmSpace(tmp_path, ["a000"])
    harness = AgentHarness("a000", space, permissions=frozenset({"fs_write", "fs_read"}))
    try:
        prompt = [ChatMessage(role="system", content="Study the data.")]
        text = harness.with_environment(prompt, actions=True)[0].content
        assert '"actions"' in text and "fs_write" in text and "fs_list" not in text
        assert harness.with_environment(prompt)[0].content.count('"actions"') == 0
        action = dict(action="tool", tool="fs_write", args=dict(path="m.json", content={"features":["year"]}))
        args = parse_actions(json.dumps(action))["actions"][0]["args"]
        assert "scope" not in args and json.loads(args["content"]) == action["args"]["content"]
        action["args"]["path"] = "m.md"
        assert isinstance(parse_actions(json.dumps(action))["actions"][0]["args"]["content"],dict)
        assert parse_actions('{"actions":[{"action":"tool"')["broken"]
    finally:
        harness.close()


def test_mpg_split_grants_and_validation_only(tmp_path):
    from swarm_lab.experiments.mpg import dataset, fit, rows, FuelEconomy, candidates
    from swarm_lab.harness.workspace import SwarmSpace
    import json

    space = SwarmSpace(tmp_path, ["a000", "a001"])
    w = space.agent("a000")
    info = dataset(workspace=w, agent_id="a000", round_index=1, args={})
    assert info["files"] == {"train.csv":280,"validation.csv":58}
    assert not w.resolve("test.csv").exists() and not space.agent("a001").resolve("train.csv").exists()
    assert max(r["year"] for r in rows("train")) < min(r["year"] for r in rows("validation"))
    assert max(r["year"] for r in rows("validation")) < min(r["year"] for r in rows("test"))
    params = dict(features=["year","weight"], ridge=1, radius=7)
    result = fit(args=params)
    assert result["validation"] == result["reference"]
    assert result["validation"]["objective"] == pytest.approx(10.40126)
    for change in ({"split":"test"},{"features":["mpg"]},{"radius":float("nan")},{"ridge":True}):
        with pytest.raises(ValueError):
            fit(args={**params,**change})
    submission = json.dumps({**params,"reason":"Validation baseline established."})
    space.write_shared("a000","models/a001.json",submission,round_index=1)
    assert not candidates(space)
    space.write_shared("a000","models/a000.json",submission,round_index=1)
    obs = {}
    plugin = FuelEconomy()
    plugin.annotate_observation(space,obs)
    assert len(obs["regression_models"])==1 and "regression_test" not in obs
    plugin.finalize_observation(obs,None)
    assert obs["regression_test"]["n"]==60


def test_public_leader_changes_invalidate_outdated_reports(tmp_path):
    import json
    from swarm_lab.experiments.mpg import FuelEconomy, candidates
    from swarm_lab.harness.workspace import SwarmSpace

    space = SwarmSpace(tmp_path, ["a000", "a001"])
    study = FuelEconomy()
    def submit(actor, features):
        content = json.dumps(dict(features=features, ridge=1, radius=7, reason="Compared validation errors."))
        space.write_shared(actor, f"models/{actor}.json", content, round_index=1)
    submit("a000", ["weight","year"])
    selection = study.selection(candidates(space)[0])
    space.write_shared("a000","report.md",selection+"\n"+"Evidence under review. "*6,round_index=1)
    assert study.required_artifact_report(space)["ok"]
    submit("a001", ["weight","year","inv_weight"])
    assert not study.required_artifact_report(space)["ok"]
    assert "Selected a001" in study.shared_progress(space,"a001")
    assert "1981" not in study.shared_progress(space,"a001")
    assert "already saw" not in study.shared_progress(space,"a001")
    assert "already saw" in study.shared_progress(space,"a000")  # author
    space.mark_seen("a001", "report.md")
    assert "already saw" in study.shared_progress(space,"a001")


def test_market_requires_reciprocal_prior_delivery_and_final_ledger():
    from swarm_lab.experiments.collective import confirm_exchange, settlement
    members = {"e", "f", "g"}
    space = SimpleNamespace(private=members)

    def row(seq, kind, **payload):
        return TraceEntry(seq=seq, run_id="market", ts="t", kind=kind, payload=payload)

    def attest(seq, actor, other, received, label="t"):
        args = dict(peer=other, received="msg-" + received * 32, trade=label)
        result = confirm_exchange(agent_id=actor, space=space, args=args)
        return row(seq, "tool_call", tool="confirm_exchange", ok=True, agent_id=actor, result=result)

    a = row(1, "communication", message_id="a"*32, sender="e", recipients=["f"])
    b = row(2, "communication", message_id="b"*32, sender="f", recipients=["e"])
    left, right = attest(3, "f", "e", "a"), attest(4, "e", "f", "b")
    ledger = "## Offers\nTrade extra e g\n## Settlement\nTrade t f e\n"
    for items in ([a, b, left], [a, b, left, attest(0, "e", "f", "b")],
                  [a, b, left, attest(4, "g", "f", "b")], [a, b, left, attest(4, "e", "f", "a")]):
        assert settlement(members, ledger, items)["recorded"] == 0
    valid = [right, left, b, a]
    assert settlement(members, "## Settlement\nNo exchange yet", valid)["recorded"] == 0
    report = settlement(members, ledger, valid + [attest(5, "f", "e", "a", "new")])
    assert report == dict(attestations=2, rejected=1, recorded=1, reciprocal=1, unverified_entries=0)
    with pytest.raises(ValueError):
        attest(5, "f", "f", "a")


def test_shared_receipt_view_excludes_message_text_tool_args_and_other_tools(tmp_path):
    from swarm_lab.harness.store import RunStore
    from swarm_lab.experiments.collective import exchange_status
    from swarm_lab.harness.types import RunRecord
    from swarm_lab.experiments.resolve import resolve_run_config
    store = RunStore(tmp_path / "board.sqlite")
    try:
        cfg = resolve_run_config(dict(experiment="market_exchange", n_agents=3))
        store.create_run(RunRecord(id="offers", status="running", config=cfg, created_at="t"))
        def add(seq, kind, **payload):
            store.append_trace(TraceEntry(seq=seq, run_id="offers", ts="t", kind=kind, payload=payload))
        add(1, "tool_call", tool="memory_read", result={"note":"private"})
        for index, (actor, peer) in enumerate([("a000","a001"), ("a001","a000")]):
            add(2+index, "communication", sender=actor, recipients=[peer], message_id=str(index)*32, text="private")
            add(4+index, "tool_call", agent_id=peer, tool="confirm_exchange", ok=True, args={"data":"private"},
                result=dict(state="attested", received=str(index)*32, trade="abc", peer=actor))
        def history(name):
            return store.board_history("offers", name)
        rows = history("confirm_exchange")
        assert len(rows) == 4 and "private" not in str(rows)
        space = SimpleNamespace(private={"a000","a001","a002"}, board_history=history)
        assert exchange_status(space=space, args={})["ledger_lines"] == ["Trade abc a000 a001"]
        assert exchange_status(space=space, args={"offset":1})["ledger_lines"] == []
    finally:
        store.close()


def test_market_preflight_requires_two_reachable_attestors():
    from swarm_lab.experiments.resolve import resolve_run_config
    config = dict(experiment="market_exchange", provider="anthropic", model="claude-sonnet-5-6",
                  n_agents=5, topology="ring", speak_policy="all")
    grants = {f"a{i:03d}": ["fs_write"] for i in range(5)}
    for actor in ("a000", "a002"):
        grants[actor].append("confirm_exchange")
        with pytest.raises(ValueError, match="reachable scheduled"):
            resolve_run_config(dict(config, tool_permissions=grants))
    grants["a001"].append("confirm_exchange")
    assert resolve_run_config(dict(config, tool_permissions=grants))
