"""Exercise resolution and pricing, then verify admission on real traces when available."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.budget import estimate_cost, token_cost


def dispatch(**options):
    return resolve_run_config(dict(experiment="dispatch_search", provider="openai", model="gpt-6-luna",
                                   n_agents=10, rounds=1, max_tokens=100, **options))


@pytest.mark.parametrize("scheduling", ["independent", "rounds"])
def test_scheduled_agents_drive_reply_estimate(scheduling):
    base = dict(scheduling=scheduling, speak_policy="round_robin", agent_models={"a000":"mistral-large-latest"})
    active = dispatch(**base, agent_max_tokens={"a000":16384})
    inactive = dispatch(**base, agent_max_tokens={"a009":16384})
    assert active.reply_limit("a000") == 16384 and active.reply_limit("a001") == 100
    estimate = estimate_cost(active, active.model)
    assert estimate.estimated_tokens == 3 * (120 + 16384)
    assert estimate.estimated_usd == token_cost("mistral", 360, 3*16384, "mistral-large-latest")
    assert estimate_cost(inactive, inactive.model).estimated_tokens == 3 * (120 + 100)


@pytest.mark.parametrize("limits", [{"a000": 7}, {"a000":16385}, {"unknown":512}])
def test_invalid_limits(limits):
    with pytest.raises(ValueError):
        dispatch(agent_max_tokens=limits)


@pytest.mark.parametrize("budget", [{"budget_tokens":8000}, {"budget_usd":.001}])
def test_impossible_reservation(budget):
    with pytest.raises(ValueError, match="cannot fit"):
        dispatch(agent_max_tokens={"a000":16384}, **budget)


def test_strict_and_social_routes():
    strict = dict(experiment="capstone_roundup", provider="openai")
    assert resolve_run_config(dict(strict, max_tokens=None)).max_tokens == resolve_run_config(strict).max_tokens
    with pytest.raises(ValueError, match="at least 16"):
        resolve_run_config(dict(strict, max_tokens=8, luna_responses=True))
    for override in (dict(max_tokens=4097), dict(agent_max_tokens={"a001":100})):
        with pytest.raises(ValueError, match="Strict roundup"):
            resolve_run_config(dict(strict, **override))
    with pytest.raises(ValueError, match="live teamwork"):
        resolve_run_config(dict(experiment="majority", provider="openai", agent_max_tokens={"a000":8192}))


def test_default_too_large_for_a_scheduled_actor():
    base = dict(experiment="dispatch_search", provider="openai", n_agents=4, max_tokens=16384, budget_tokens=8000)
    for overrides in ({}, {"a000":100}):
        with pytest.raises(ValueError, match="cannot fit"):
            resolve_run_config(dict(base, agent_max_tokens=overrides))
    resolve_run_config(dict(base, agent_max_tokens={"a000":100}, speak_policy="round_robin", rounds=1))


@pytest.mark.parametrize("run", os.getenv("SWARM_REPLY_IDS", "").split())
def test_live_reply_caps(run):
    path = Path(os.getenv("SWARM_REPLAY_DB", Path(__file__).resolve().parents[1] / "data/runs.sqlite"))
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        config = json.loads(db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()[0])
        assert config["provider"] != "mock" and config["agent_max_tokens"]
        seen = set()
        for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='model_attempt'", (run,)):
            p = json.loads(raw)
            if p.get("state") != "settled" or p.get("call") != "turn":
                continue
            who = p["agent_id"]
            limit = config["agent_max_tokens"].get(who, config["max_tokens"])
            assert p["max_output_tokens"] == limit
            assert p["reserved_tokens"] >= limit >= p["output_tokens"]
            seen.add(who)
        assert set(config["agent_max_tokens"]) <= seen
        from swarm_lab.harness.diagnostics import diagnose
        outputs = diagnose(db, run)["output_by_agent"]
        from swarm_lab.harness.parallel import measure
        timeline = measure(db, run)
        assert not timeline["open_calls"]
        longest = timeline["longest_call"]
        assert longest["agent"] in seen and longest["seconds"] > 0
        assert longest["limit"] == config["agent_max_tokens"].get(longest["agent"], config["max_tokens"])
        for actor in seen:
            hits, rejected = db.execute("""SELECT count(*),coalesce(sum(json_extract(payload_json,'$.parse')='invalid'),0)
                FROM events WHERE run_id=? AND agent_id=? AND kind='reply'
                AND lower(json_extract(payload_json,'$.finish_reason')) IN ('length','max_tokens')""", (run, actor)).fetchone()
            assert outputs[actor].get("length_stops", 0) == hits
            assert outputs[actor].get("invalid_at_limit", 0) == rejected
    finally:
        db.close()


@pytest.mark.skipif(os.getenv("SWARM_LIVE_DEADLINE_PROBE") != "1", reason="paid live Mistral probe")
@pytest.mark.asyncio
async def test_live_mistral_deadline(monkeypatch):
    """Opt in explicitly. Sends one short public question, no workspace data."""
    from swarm_lab.harness.budget import Budget
    from swarm_lab.harness.policy import complete_admitted
    from swarm_lab.providers import bounded
    from swarm_lab.providers.base import ProviderError
    from swarm_lab.providers.registry import ProviderRegistry
    from swarm_lab.schemas import ChatMessage

    provider = ProviderRegistry().get("mistral")
    cfg = resolve_run_config(dict(experiment="dispatch_search", provider="mistral",
                                  model="mistral-5-0-nano", max_tokens=128, budget_usd=.01))
    budget = Budget(cfg)
    events = []
    monkeypatch.setattr(bounded, "GENERATE_WALL_CLOCK_S", .05)
    with pytest.raises(ProviderError, match="TimeoutException"):
        await complete_admitted(provider, [ChatMessage(role="user", content="What is the capital of France?")],
                                model=cfg.model, max_tokens=cfg.max_tokens, attempts=2, budget=budget,
                                lock=asyncio.Lock(), provider_name=cfg.provider, attempt_trace=events.append)
    assert [p["state"] for p in events] == ["dispatch","transport_started","transport_failed","settled"]
    assert events[-1]["error"] == "generation_timeout"
    assert budget.tokens_unknown == events[0]["reserved_tokens"] and budget.tokens_reserved == 0
    assert budget.cost_unknown == events[0]["reserved_usd"] > 0
    assert not budget.exhausted and budget.tokens_used == 0
