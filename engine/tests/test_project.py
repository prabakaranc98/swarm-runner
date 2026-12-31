"""Host contracts and optional read-only verification of real provider records."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.discovery import Discovery, SUBMISSION
from swarm_lab.experiments.mpg import SUBMISSION as MPG
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, fitted_pages
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.changes import ChangeRequests
from swarm_lab.harness.context import bound_tool_result, fit_read_page, project_result
from swarm_lab.harness.diagnostics import diagnose
from swarm_lab.harness.project import Project, Trials, match_readers
from swarm_lab.harness.prompt_audit import PromptAudit
from swarm_lab.harness.workspace import SwarmSpace


def settings(**updates):
    return resolve_run_config(dict(experiment="dispatch_search", provider="anthropic", model="claude-sonnet-5-6",
                                   topology="broadcast_board", n_agents=5, rounds=3) | updates)


POLICY = dict(track_changes=True, response_round=True, peer_critique=True, project_board=True)


def test_defaults_and_combinations():
    policy = settings().context_policy
    assert not any((policy.peer_critique, policy.project_board, policy.share_trials))
    assert settings(context_policy=POLICY | dict(share_trials=True)).context_policy.share_trials
    for changes in [dict(rounds=2, context_policy=POLICY), dict(context_policy=dict(peer_critique=True)),
                    dict(scheduling="independent", context_policy=dict(project_board=True)),
                    dict(topology="ring", context_policy=dict(share_trials=True)),
                    dict(experiment="newsletter", context_policy=dict(share_trials=True))]:
        with pytest.raises(ValueError, match="Peer critique|Project policies|Trial sharing"):
            settings(**changes)


def test_trial_projection_filters_repeats_and_private_fields():
    board = Trials(SUBMISSION, capacity=2)
    def check(who, a, ok=True, **extra):
        return board.observe(who, "audit_strategy", dict(ok=ok, result=dict(a=a, b=3, cost=1, **extra)))
    assert not check("one", 1, False)
    assert not check("one", 1, skipped=True)
    assert not board.observe("one", "wrong", {"ok": True, "result": {}})
    assert check("one", 1, text="secret")["attempt"] == 1
    assert check("two", 1)["previous_actor"] == "one"
    assert check("two", 1)["attempt"] == 3
    assert "secret" not in board.notice() and "x3" in board.notice()
    check("one", 2)
    check("two", 3)
    assert board.stats() == dict(measured=5, repeated=2, repeated_after_peer=1, retained=2, evictions=1, omitted=0)
    assert not check("one", float("nan"))
    assert board.omitted == 1
    mpg = Trials(MPG)
    for order, radius in [(["year","weight"], 2), (["weight","year"], 2.0)]:
        mpg.observe("analyst", "fit_mpg", dict(ok=True, result=dict(features=order, radius=radius, ridge=1,
                    validation={"objective": 6, "notes":"hidden"}, test="secret")))
    assert mpg.repeats == 1
    assert "hidden" not in mpg.notice() and "secret" not in mpg.notice()


def test_reroute_and_public_brief(tmp_path):
    assert match_readers({"a": ["r1","r2"], "b": ["r1"]}) == {"r2":"a","r1":"b"}
    roster = [f"a{i:03d}" for i in range(5)]
    space = SwarmSpace(tmp_path, roster)
    cfg = settings(topology="ring", context_policy=POLICY)
    board = Project(cfg, Discovery(), roster)
    grants = {who: {"fs_write", "fs_read"} for who in roster}
    path = "strategies/a000.json"
    space.shared.write(path, "private detail", agent_id="a000", round_index=1)
    space.shared.write("notes.txt", "unrelated", agent_id="a002", round_index=1)
    space.claim("a000", "secret", round_index=1)
    grants["a001"].remove("fs_read")
    board.assign(cfg, space.shared, roster, grants)
    assert list(board.assignments) == ["a004"]
    def brief(final=False, tools=None):
        return board.notices(space, "a004", grants["a004"] if tools is None else tools, space.shared.ledger(), final)
    assert not brief(tools=set())
    assert "critique" in brief() and "a000" in brief()["project"]
    space.changes = ChangeRequests()
    space.changes.requested["a004"] = {path: space.shared.last_write(path)["write_id"]}
    assert "You requested" in brief()["critique"] and "fs_read" not in brief()["critique"]
    assert not any(text in str(brief()) for text in ("private detail","notes.txt","secret"))
    space.shared.write(path, "new", agent_id="a000", round_index=2)
    assert "critique" not in brief() and "recheck" in brief(True)
    board.observed("a004", [space.shared.last_write(path)])
    assert "recheck" not in brief(True) and "page already shown" in brief()["project"]
    assert "page already shown" not in board.notices(space, "a002", grants["a002"], space.shared.ledger(), True)["project"]
    space.shared.resolve(path).write_text("outside edit")
    assert "recheck" not in brief(True)
    board.assign(cfg, space.shared, roster, grants)
    assert not board.assignments


async def test_focus_reconciles_only_meaningful_changes(tmp_path):
    space = SwarmSpace(tmp_path, ["a", "b"])
    agent = AgentHarness("a", space, kit=study_kit(Discovery(), enable_wait=False),
                         permissions=frozenset({"context_focus", "fs_read", "memory_write"}))
    async def tool(name, **args):
        return await agent.run_tool(round_index=1, tool=name, args=args, live_search=False)
    try:
        path = "route.csv"
        version = space.shared.write(path, "north", agent_id="b", round_index=1)["write_id"]
        params = dict(summary="superseded", recent=0, sources=[path])
        assert (await tool("fs_read", scope="shared", path=path))["ok"]
        assert not (await tool("context_focus", _prior_reads={path:version}, **params))["ok"]
        agent._prior_reads = {path: version}
        assert (await tool("memory_write", key="route", value="north"))["ok"]
        receipt = await tool("context_focus", **params)
        assert receipt["ok"] and "superseded" not in str(receipt)
        agent.remember("routine", 2)
        assert "superseded" in str(agent.memory_notes([]))
        assert (await tool("memory_write", key="route", value="south"))["ok"]
        notes = str(agent.memory_notes([]))
        assert "superseded" not in notes and "south" in notes and agent.store.focus() is None
        assert (await tool("context_focus", **params))["ok"]
        space.shared.write(path, "other", agent_id="b", round_index=2)
        assert "superseded" not in str(agent.memory_notes([]))
        assert agent.store.focus() is None
        legacy = json.dumps(dict(tool="context_focus", ok=True, result=params))
        assert "superseded" not in project_result(legacy, {})[0]
    finally:
        agent.close()


def test_long_read_acquires_a_complete_page_receipt():
    body = '東京"\n' * 1000
    result = dict(path="exhibit.md", scope="shared", write_id="v2", read_ref="ref", content=body)
    outcome = dict(ok=True, tried=dict(tool="fs_read"), result=result)
    page = fit_read_page(outcome, 50)
    assert page["result"]["next_offset"] == 50 + len(page["result"]["content"])
    assert body.startswith(page["result"]["content"])
    action = ActionCall({"tool": "fs_read", "args": {"offset":50}}, "turn", "ref", "anthropic", [], 0, 0, 0)
    projected = project_result(json.dumps(page), {"exhibit.md": "v2"})
    fitted = bound_tool_result(projected[0], durable="trace")
    receipt = ActionReceipt(action, page)
    assert fitted_pages([receipt], [projected], fitted)[0]["offset"] == 50
    assert not fitted_pages([receipt], [projected], projected[0][:-1])
    assert not fitted_pages([receipt], [project_result(json.dumps(page), {"exhibit.md":"new"})], fitted)


def test_unseen_latest_revision_is_a_gap():
    audit = PromptAudit()
    job = dict(path="exhibit.md", write_id="first")
    audit.event(None, "round_started", {"critique_assignments":{"curator":job}})
    audit.event("curator", "prompt", dict(turn_id="t1", project_inputs={"critique":True}, shared_pages=[job]))
    for version in ("second", "third"):
        audit.trace(1, "file_write", dict(scope="shared", path="exhibit.md", write_id=version))
    audit.event("curator", "prompt", dict(turn_id="t2", shared_pages=[job | dict(write_id="second")]))
    metrics, _ = audit.report()
    assert metrics["critique_opened"] == metrics["critique_changed"] == 1
    assert metrics["critique_reopened"] == 0


@pytest.mark.skipif(not os.getenv("SWARM_PROJECT_DB"), reason="optional live critique archive")
def test_live_sonnet_assignment():
    path = Path(os.environ["SWARM_PROJECT_DB"]).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        metrics = diagnose(db, "01cd03d1fcc6459f8f483cbcf7c1db97")["metrics"]
        assert metrics["project_sections"] == metrics["project_sections_shown"] == 71
        assert metrics["critique_assigned"] == metrics["critique_shown"] == metrics["critique_opened"] == 1
        assert metrics["critique_changed"] == metrics["critique_reopened"] == 1
        assert metrics["metered"] == 66 and metrics["repeated_reads"] >= 4
        requests = db.execute("""SELECT json_extract(payload_json, '$.message_id') FROM events
            WHERE run_id=? AND kind='message' AND json_extract(payload_json, '$.change.kind')='request'""",
            ("01cd03d1fcc6459f8f483cbcf7c1db97",)).fetchall()
        writes = db.execute("""SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'
            AND json_extract(payload_json, '$.tool')='fs_write' ORDER BY seq""",
            ("01cd03d1fcc6459f8f483cbcf7c1db97",)).fetchall()
        assert len(requests) == len(writes) == 2
        revision = json.loads(writes[-1][0])
        assert {"msg-" + key for (key,) in requests} <= set(revision["uses"])
        assert json.loads(revision["args"]["content"])["cost"] == 192


@pytest.mark.parametrize("mode", ["self", "team", "neighbors"])
def test_previous_round_never_sees_current_results_and_grants_are_respected(mode, tmp_path):
    cfg = settings(context_policy=dict(trial_snapshot=mode))
    actors = [f"a{i:03d}" for i in range(5)]
    space = SwarmSpace(tmp_path, actors)
    project = Project(cfg, Discovery(), actors)
    board = project.trials

    def visible(grants=("audit_strategy",)):
        rows = []
        text = project.notices(space, "a000", set(grants), [], False, trial_rows=rows)
        return text.get("trials", ""), [who for who, _ in rows]

    board.begin_round(cfg, actors, 1)
    for who, score in (("a000", 88), ("a001", 55), ("a000", 77)):
        board.observe(who, "audit_strategy", dict(ok=True, result=dict(a=1, b=2, cost=score, secret=91234)))
    assert visible() == ("", [])
    board.begin_round(cfg, actors, 2)
    text, shown = visible()
    assert "77" in text and "88" not in text and "91234" not in text
    assert ("55" in text) == (mode != "self")
    assert shown == (["a000"] if mode == "self" else ["a000", "a001"])
    assert visible([]) == ("", [])
    assert board.stats()["repeated_after_peer"] == 2
    board.observe("a001", "audit_strategy", dict(ok=True, result=dict(a=1, b=2, cost=44)))
    assert visible() == (text, shown)
    board.begin_round(cfg, actors, 3)
    assert "77" not in visible()[0] and ("44" in visible()[0]) == (mode != "self")
    with pytest.raises(ValueError, match="consecutive"):
        board.begin_round(cfg, actors, 3)


@pytest.mark.parametrize("topology", ["random_pairs", "ring", "small_world"])
def test_snapshot_routes_use_the_production_round(topology):
    from swarm_lab.harness.topologies import neighbor_map
    cfg = settings(topology=topology, n_agents=7, context_policy=dict(trial_snapshot="neighbors"))
    graph = neighbor_map(cfg, 1)
    board = Trials(SUBMISSION, mode="neighbors")
    board.begin_round(cfg, graph, 1)
    for i, actor in enumerate(graph):
        board.observe(actor, "audit_strategy", dict(ok=True, result=dict(a=i, b=1, cost=5)))
    board.begin_round(cfg, graph, 2)
    for actor in graph:
        sources = {source for source, peers in graph.items() if actor in peers} | {actor}
        assert set(board.frozen.view(actor)) == sources
        assert {owner for owner, _ in board.render(actor)[1]} <= sources


def test_private_route_result_survives_other_writers_and_evictions():
    from types import SimpleNamespace
    rule = SimpleNamespace(evidence_tool="route", trial_projection=lambda r: (
        {"route": r["route"]}, {"delay": r["delay"]}))
    actors = ["north", "south"]
    board = Trials(rule, capacity=1, mode="self")
    board.begin_round(None, actors, 1)
    for who, route, delay in (("north", "B", 5), ("south", "B", 8), ("south", "C", 7)):
        board.observe(who, "route", dict(ok=True, result=dict(route=route, delay=delay, note="confidential")))
    board.begin_round(None, actors, 2)
    assert board.stats()["evictions"] == 1
    assert board.frozen.view("north") == {"north": {"params": {"route": "B"}, "metric": {"delay": 5}}}
    assert "south" not in board.render("north")[0]


@pytest.mark.parametrize("options", [
    dict(rounds=1), dict(topology="ring"), dict(scheduling="independent"),
    dict(experiment="newsletter"), dict(context_policy=dict(share_trials=True, trial_snapshot="self")),
    dict(context_policy=dict(trial_snapshot="invalid")),
])
def test_trial_snapshot_rejects_invalid_combinations(options):
    with pytest.raises(ValueError, match="Trial snapshot|Team snapshot|Project policies|immediate trial|trial_snapshot"):
        settings(**(dict(context_policy=dict(trial_snapshot="team")) | options))


def test_bounded_broadcast_projection_prioritizes_owner_and_rotates():
    actors = [f"a{i:03d}" for i in range(1000)]
    board = Trials(SUBMISSION, mode="team")
    board.begin_round(None, actors, 1)
    for i, actor in enumerate(actors):
        board.observe(actor, "audit_strategy", dict(ok=True, result=dict(a=1, b=0, cost=i)))
    board.begin_round(None, actors, 2)
    exposed = set()
    for actor in actors:
        text, rows = board.render(actor)
        assert len(text) <= 620 and rows[0][0] == actor
        exposed.update(a for a, _ in rows[1:])
    assert exposed == set(actors)


def test_trial_inputs_count_distinct_exposure_separately_from_prompt_repeats():
    audit = PromptAudit()
    for i, rows in enumerate(([], ["owner", "peer"], ["peer"], ["peer"])):
        audit.event("owner", "prompt", dict(turn_id=f"turn-{i}", round=2 if i < 3 else 3, trial_inputs=rows))
    counts, _ = audit.report()
    assert counts["trial_prompts"] == 4
    assert counts["trial_rows_shown"] == 4 and counts["peer_trial_rows_shown"] == 3
    assert counts["distinct_peer_trials_shown"] == 2
