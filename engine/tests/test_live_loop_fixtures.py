"""Fixture checks for live-loop failures. No network and no paid calls."""

import json

from swarm_lab.harness.analysis import parse_llm_analysis
from swarm_lab.harness.budget import Budget, token_cost
from swarm_lab.harness.teamwork import parse_turn
from swarm_lab.harness.tools import _clean_search_url, _web_search
from swarm_lab.harness.types import RunConfig


def test_search_decodes_duckduckgo_urls_and_labels_briefing() -> None:
    href = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fai-2026"
    assert _clean_search_url(href) == "https://example.com/ai-2026"
    assert _clean_search_url('/html/" class="header__logo-wrap"') == ""

    def briefing(query: str) -> list[dict[str, str]]:
        return [{"title": "Pack", "snippet": query, "url": "briefing:models-2026"}]

    result = _web_search("AI Act", live_search=True, search_fn=briefing)
    assert result["source"] == "briefing"
    assert "briefing pack" in result["note"]
    assert result["hits"][0]["url"].startswith("briefing:")


def test_cut_off_json_is_an_error_not_speech() -> None:
    turn = parse_turn('{"actions":[{"action":"tool","tool":"fs_write","args":{"path":"slides.md","content":"hello')
    assert turn.get("broken") is True
    assert turn["actions"] == []
    assert turn["speech"] == ""


def test_silent_pass_and_private_prefix() -> None:
    assert parse_turn("ok")["actions"] == [{"action": "pass"}]
    turn = parse_turn('PRIVATE thought.\n{"action":"tool","tool":"fs_list","args":{}}')
    assert turn["reasoning"].startswith("PRIVATE")
    assert turn["speech"] == ""
    assert turn["actions"][0]["tool"] == "fs_list"


def test_dollar_cap_stops_only_when_set() -> None:
    open_budget = Budget(RunConfig(budget_tokens=10_000, budget_usd=0, provider="openai"))
    cost = token_cost("openai", 1000, 1000, "gpt-6-sol")
    assert open_budget.can_spend(100, cost)
    open_budget.record(100, cost, "gpt-6-sol")
    assert open_budget.exhausted is False
    capped = Budget(RunConfig(budget_tokens=10_000, budget_usd=0.0001, provider="openai"))
    assert capped.can_spend(100, cost) is False


def test_live_analysis_reports_parse_failure() -> None:
    try:
        parse_llm_analysis("not json", provider="openai", model="stub", digest={})
    except (ValueError, json.JSONDecodeError):
        return
    raise AssertionError("bad analysis JSON should fail to parse")
