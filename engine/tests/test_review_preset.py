"""Dry-run the reviewable live capstone presets. No network and no run start."""

import pytest

from swarm_lab.experiments.capstone.prompts import system_prompt
from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.experiments.capstone.review_preset import (
    MISTRAL_REVIEW_PRESET,
    OPENAI_REVIEW_PRESET,
    dry_run,
)
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.context import CUSTOM_NOTE_CHARS, PROMPT_CHARS, fit_messages
from swarm_lab.schemas import ChatMessage


def test_default_capstone_config_does_not_substitute_the_review_model() -> None:
    config = resolve_run_config({"experiment": "capstone_roundup", "provider": "openai", "n_agents": 10})
    assert config.model is None
    assert config.rounds == 8
    assert config.blog_rounds is None
    assert config.mentor_critique_rounds is None
    assert config.budget_tokens == 2_000_000
    assert config.budget_usd == 4.0
    assert config.purpose == "experiment"


def test_openai_review_preset_dry_run_separates_bound_from_throughput() -> None:
    report = dry_run(OPENAI_REVIEW_PRESET)
    assert report["started"] is False
    assert report["config"]["model"] == "gpt-4o-2024-08-06"
    assert set(report["models"].values()) == {"gpt-4o-2024-08-06"}
    assert report["phases"] == {
        "main": 3,
        "blog": 2,
        "mentor_critiques": 1,
        "mentor_revision_rounds": 1,
    }
    assert report["hard_cap"]["turn_bound_tokens"] == 130_048
    assert report["hard_cap"]["mentor_bound_tokens"] == 130_048
    assert report["hard_cap"]["concurrent_turn_attempts"] == 3
    assert report["modeled_throughput"]["ordinary_fits_token_cap"] is True
    assert report["modeled_throughput"]["bounded_fits_token_cap"] is False
    assert report["cost"]["input_usd_per_million"] == 2.5
    assert report["cost"]["output_usd_per_million"] == 10.0
    assert report["cost"]["conservative_max_usd"] == 4.0
    assert report["config"]["purpose"] == "work"
    assert report["config"]["budget_usd"] == 4.0
    assert "Standard rate" in report["cost"]["note"]


def test_mistral_review_preset_keeps_the_same_phases() -> None:
    report = dry_run(MISTRAL_REVIEW_PRESET)
    assert report["started"] is False
    assert report["config"]["model"] == "mistral-small-2603"
    assert report["phases"]["blog"] == 2
    assert report["hard_cap"]["turn_bound_tokens"] == 262_144
    assert report["hard_cap"]["concurrent_turn_attempts"] == 1
    assert report["config"]["concurrency"] == 1
    assert report["modeled_throughput"]["ordinary_fits_token_cap"] is True
    assert report["cost"]["conservative_max_usd"] == 0.24
    assert report["config"]["budget_usd"] == 0.24
    assert "pay-as-you-go" in report["cost"]["note"]


def test_oversized_custom_note_is_rejected_without_shortening() -> None:
    text = "Keep the investor slide sourced. " + ("x" * 15_000)
    with pytest.raises(ValueError, match="was not shortened"):
        resolve_run_config({
            "experiment": "capstone_roundup",
            "provider": "openai",
            "agent_behavior": {"a000": text},
        })
    with pytest.raises(ValueError, match="was not shortened"):
        resolve_run_config({
            "experiment": "capstone_roundup",
            "provider": "mock",
            "agent_goals": {"a001": text},
        })


def test_accepted_custom_note_stays_in_the_bounded_prompt() -> None:
    goal = "Keep the investor implication next to its source."
    behavior = "Inspect the deck after each shared write."
    config = resolve_run_config({
        "experiment": "capstone_roundup",
        "provider": "openai",
        "model": "gpt-4o-2024-08-06",
        "n_agents": 3,
        "agent_goals": {"a000": goal},
        "agent_behavior": {"a000": behavior},
    })
    assert len(goal) <= CUSTOM_NOTE_CHARS and len(behavior) <= CUSTOM_NOTE_CHARS
    agent = CapstonePlugin().build_agents(config)[0]
    agent.private_goal = goal
    agent.model = config.model
    system = system_prompt(agent, config)
    assert goal in system and behavior in system
    messages = fit_messages(
        [
            ChatMessage(role="system", content=system),
            ChatMessage(role="user", content="Goal: shared team goal\nChanged: none\n" + ("detail " * 4000)),
        ],
        keep=["Goal: shared team goal", "Changed: none", "Shared objective:"],
    )
    blob = "\n".join(item.content for item in messages)
    assert sum(len(item.content) for item in messages) <= PROMPT_CHARS
    assert goal in blob and behavior in blob
    assert "Shared objective:" in blob
    assert "Goal: shared team goal" in blob
    assert "Changed: none" in blob
