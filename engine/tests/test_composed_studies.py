"""Real local records are optional. No provider calls or generated agent behavior."""
from contextlib import closing
from graphlib import CycleError
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.harness.store import RunStore
from swarm_lab.sdk import Result
from swarm_lab.workflow import Stage, bind, plan

BASE = dict(experiment="dispatch_search", n_agents=5, provider="openai", model="gpt-6-luna",
            rounds=2, budget_usd=.16)


def test_graph_checks_all_dependencies_and_aggregate_cap():
    a = Stage(BASE)
    b = Stage(BASE, ("a",))
    c = Stage(BASE, ("a","b"))
    assert plan({"c":c,"b":b,"a":a},budget_usd=.48)["order"] == ["a","b","c"]
    with pytest.raises(ValueError, match="Combined"):
        plan({"a":a,"b":b},budget_usd=.2)
    with pytest.raises(ValueError, match="dependencies"):
        plan({"b":b},budget_usd=.2)
    with pytest.raises(CycleError):
        plan({"b":b,"a":Stage(BASE, ("b",))}, budget_usd=.4)
    with pytest.raises(ValueError, match="evidence"):
        bind(Stage(BASE,inputs=lambda _:dict(tool_permissions={})), {})


def recordings():
    if not os.getenv("SWARM_COMPOSITION_DB"):
        pytest.skip("Set SWARM_COMPOSITION_DB to the local study archive")
    db = sqlite3.connect(Path(os.environ["SWARM_COMPOSITION_DB"]).resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory = sqlite3.Row
    return closing(db)


def test_recorded_parent_selection_and_blocking():
    with recordings() as db:
        def result(key):
            row = db.execute("select * from runs where id=?", (key,)).fetchone()
            record = RunStore._row_to_run(None, row)
            raw = db.execute("select payload_json from teamwork_artifacts where run_id=?", (key,)).fetchone()
            return Result(record, {}, json.loads(raw[0]) if raw else {})
        stage = Stage(BASE, ("prior",), lambda p: {"starting_weights":p["prior"].observation["policy_trial"]["weights"]})
        assert bind(stage, {"prior":result("2e0463bce5ad413d8d0c858f9fb2da83")})["starting_weights"] == [1,-1]
        assert bind(stage, {"prior":result("9ee07abcc9eb4b70b2176268084e7f6d")}) is None
        assert bind(stage, {"prior":result("6545c31aa29947b3993f175f0ae35e3e")}) is None


async def test_replay_stops_before_overflow_effect():
    from swarm_lab.harness.agent_turn import (
        ActionCall, ActionReceipt, TurnProfile, TurnRequest, TurnCursor, TurnPersistence, TurnPorts, run_turn,
    )
    with recordings() as db:
        calls = []
        for row in db.execute("""select payload_json from traces where run_id=? and kind='tool_call'
                and json_extract(payload_json,'$.turn_id')='2.a003.4' order by seq""",
                ("4a4d9b81676f45a694671398d393673c",)):
            p = json.loads(row[0])
            calls.append(ActionCall(dict(action="tool",tool=p["tool"],args=p["args"]),
                                    p["turn_id"],p["action_id"],p["provider"],[],0,0,0))
    assert len(calls)==18
    cursor = TurnCursor(step=4,calls=tuple(calls),next_action=13,
        receipts=tuple(ActionReceipt(c,{"ok":True}) for c in calls[:13]),accepted=(),
        prior_heard={}, initial_tool_result=None, feedback=(), missing_reads=(),prior_missing=(),
        last_public="",talk_follow_up=False,work_used=12)
    events = []
    async def observe(kind, payload):
        events.append((kind, payload["error_code"]))
    ports = TurnPorts(None,None,None,None,None,observe,lambda:None,TurnPersistence(None,None,cursor))
    request = TurnRequest("a003",2,"Inspect a design",100,TurnProfile(None))
    assert (await run_turn(request,ports)).status == "step_limit"
    assert events == [("action","step_limit")]


def test_claude_is_explicit_and_pinned():
    from swarm_lab.providers.claude_cli import HAIKU, ClaudeCLIProvider
    from swarm_lab.providers.registry import ProviderRegistry
    from swarm_lab.providers.base import ProviderError
    from swarm_lab.config import Settings
    from swarm_lab.harness.models import provider_for_model
    from swarm_lab.harness.budget import token_cost
    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        ProviderRegistry(Settings(swarm_claude_cli=False, anthropic_api_key=None)).get("anthropic")
    assert provider_for_model(HAIKU, "anthropic") == "anthropic"
    assert token_cost("anthropic", 1000, 1000, HAIKU) == pytest.approx(.006)
    options = dict(BASE, provider="anthropic", model=HAIKU, budget_usd=.55)
    plan({"search":Stage(options)}, budget_usd=.55)
    with pytest.raises(ValueError, match="uniform"):
        plan({"search":Stage(dict(options, model="gpt-6-luna"))}, budget_usd=.55)
    for body in (b"", b"{}", b'{"is_error":true,"result":"no credits"}',
                 b'{"subtype":"success","modelUsage":{"other":{}}}'):
        with pytest.raises(ProviderError):
            ClaudeCLIProvider().parse(body, 0, 0)


def test_sonnet_accounting_and_recorded_parallel_vote():
    from swarm_lab.harness.parallel import measure
    from swarm_lab.harness.budget import token_cost
    from swarm_lab.providers.anthropic_provider import SONNET
    assert token_cost("anthropic", 1000, 1000, SONNET) == pytest.approx(.012)
    key = "67508d30e4ee4eab973c8d52c11abb0d"
    with recordings() as db:
        if not db.execute("select 1 from runs where id=?", (key,)).fetchone():
            pytest.skip("Local Sonnet vote recording unavailable")
        timing = measure(db, key)
        assert timing["peak_calls"] == 5 and not timing["same_agent_overlaps"]
        assert len(timing["models"]) == 5
        assert all(set(models) == {SONNET} for models in timing["models"].values())
        settled = db.execute("""select payload_json from traces where run_id=? and kind='model_attempt'
                         and json_extract(payload_json,'$.state')='settled'""", (key,))
        cost = sum(token_cost("anthropic", p["input_tokens"], p["output_tokens"], SONNET)
                   for p in (json.loads(row[0]) for row in settled))
        recorded = db.execute("select budget_json from runs where id=?", (key,)).fetchone()
        assert cost == pytest.approx(json.loads(recorded[0])["cost_usd"])
