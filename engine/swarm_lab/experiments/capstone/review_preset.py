"""Reviewable ten-agent live capstone presets. Dry-run only; this module starts no run."""

from __future__ import annotations

from typing import Any

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.budget import estimate_prompt_tokens, rates_for
from swarm_lab.harness.context import PROMPT_CHARS
from swarm_lab.harness.models import assign_agent_models
from swarm_lab.harness.agents import agent_id
from swarm_lab.providers.bounded import strict_context_bound

# Useful-work schedule: three main rounds to write, inspect, and revise a deck;
# two blog rounds to draft and publish; one mentor critique and one revision.
# Plugin defaults stay 8 main, 4 blog, 2 critiques, and 2 revision rounds.
_SCHEDULE = {
    "experiment": "capstone_roundup",
    "n_agents": 10,
    "seed": 7,
    "rounds": 3,
    "blog_rounds": 2,
    "mentor_enabled": True,
    "mentor_critique_rounds": 1,
    "mentor_revision_rounds": 1,
    "prompt_condition": "implicit",
    "purpose": "work",
    "budget_tokens": 400_000,
    "max_tokens": 2048,
    "model_mix": None,
}

OPENAI_REVIEW_PRESET = {
    **_SCHEDULE,
    "provider": "openai",
    "model": "gpt-4o-2024-08-06",
    "concurrency": 3,
    "budget_usd": 4.0,
}

MISTRAL_REVIEW_PRESET = {
    **_SCHEDULE,
    "provider": "mistral",
    "model": "mistral-small-2603",
    "concurrency": 1,
    "budget_usd": 0.24,
}


def review_presets() -> dict[str, dict[str, Any]]:
    return {
        "openai_gpt4o": dry_run(OPENAI_REVIEW_PRESET),
        "mistral_small_2603": dry_run(MISTRAL_REVIEW_PRESET),
    }


def dry_run(payload: dict[str, Any]) -> dict[str, Any]:
    """Resolve the preset and compute bounds. Does not open a provider or start a run."""
    config = resolve_run_config(payload)
    models = assign_agent_models(config, [agent_id(index) for index in range(config.n_agents)])
    if set(models.values()) != {config.model}:
        raise ValueError("review preset must pin one verified model for every agent")
    turn_output = min(config.max_tokens, 1024)
    mentor_output = max(config.max_tokens, 400)
    turn_bound = strict_context_bound(config.provider, config.model, turn_output)
    mentor_bound = strict_context_bound(config.provider, config.model, mentor_output)
    if turn_bound is None or mentor_bound is None:
        raise ValueError(f"no verified bound for {config.provider}/{config.model}")
    in_rate, out_rate = rates_for(config.provider, config.model)
    blog_rounds = int(config.blog_rounds or 0)
    critiques = int(config.mentor_critique_rounds or 0)
    revisions = int(config.mentor_revision_rounds or 0)
    agent_rounds = config.rounds + blog_rounds + critiques * revisions
    # One call to choose work, and one follow-up so talk does not end the turn.
    modeled_calls = config.n_agents * agent_rounds * 2 + critiques
    ordinary_prompt_tokens = estimate_prompt_tokens(
        [type("M", (), {"content": "x" * 3170})()]
    )
    bounded_prompt_tokens = estimate_prompt_tokens(
        [type("M", (), {"content": "x" * PROMPT_CHARS})()]
    )
    ordinary_output = 256
    ordinary_tokens = modeled_calls * (ordinary_prompt_tokens + ordinary_output)
    bounded_tokens = modeled_calls * (bounded_prompt_tokens + turn_output)
    conservative_usd = round(config.budget_tokens * out_rate, 6)
    return {
        "config": config.model_dump(),
        "models": models,
        "phases": {
            "main": config.rounds,
            "blog": blog_rounds,
            "mentor_critiques": critiques,
            "mentor_revision_rounds": revisions,
        },
        "hard_cap": {
            "budget_tokens": config.budget_tokens,
            "turn_bound_tokens": turn_bound,
            "mentor_bound_tokens": mentor_bound,
            "concurrent_turn_attempts": config.budget_tokens // turn_bound,
            "note": (
                "Each live attempt reserves the verified context bound until usage is reported. "
                "That reservation is not the tokens the call is expected to use."
            ),
        },
        "modeled_throughput": {
            "calls": modeled_calls,
            "ordinary_prompt_chars": 3170,
            "ordinary_prompt_tokens": ordinary_prompt_tokens,
            "ordinary_output_tokens": ordinary_output,
            "ordinary_tokens": ordinary_tokens,
            "ordinary_fits_token_cap": ordinary_tokens <= config.budget_tokens,
            "bounded_prompt_chars": PROMPT_CHARS,
            "bounded_prompt_tokens": bounded_prompt_tokens,
            "bounded_output_tokens": turn_output,
            "bounded_tokens": bounded_tokens,
            "bounded_fits_token_cap": bounded_tokens <= config.budget_tokens,
            "note": (
                "Ordinary throughput uses a 3,170-character opening prompt and 256 output tokens, "
                "with two calls per agent per phase round so talk can still be followed by a tool. "
                "If every call used the 12,000-character prompt bound and the 1,024-token output ceiling, "
                "the same schedule would exceed 400,000 tokens. The hard cap still stops the run."
            ),
        },
        "cost": {
            "input_usd_per_million": round(in_rate * 1_000_000, 4),
            "output_usd_per_million": round(out_rate * 1_000_000, 4),
            "conservative_max_usd": conservative_usd,
            "budget_usd": config.budget_usd,
            "note": (
                "Conservative max bills every token in the 400,000 hard cap at the output rate. "
                + (
                    "The OpenAI request pins service_tier default, so this ceiling is the Standard rate. "
                    if config.provider == "openai"
                    else "Mistral Small 4 has no OpenAI-style service tier; this ceiling uses the posted pay-as-you-go rate. "
                )
                + "budget_usd 0 would disable the dollar cap; this preset sets the dollar cap to that maximum."
            ),
        },
        "started": False,
    }
