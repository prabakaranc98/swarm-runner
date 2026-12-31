from __future__ import annotations

import random
from typing import Any

from swarm_lab.harness.types import RunConfig

# Exact Sol id from the OpenAI model docs. Luna is the lab's existing cheap OpenAI model.
LUNA_MODEL = "gpt-6-luna"
SOL_MODEL = "gpt-6-sol"
SUPPORTED_OPENAI_MODELS = (LUNA_MODEL, SOL_MODEL, "gpt-6.2-sol")


MISTRAL_MODEL = "mistral-small-latest"
MIXES = {
    "luna_sol": (("gpt-6-luna", 8), ("gpt-6-sol", 2)),
    "luna_sol_mistral": (("gpt-6-luna", 7), ("gpt-6-sol", 2), (MISTRAL_MODEL, 1)),
}


def mixed_ten() -> dict[str, str]:
    """Fixed assignments for matched studies across both providers."""
    return {f"a{j:03d}": ("mistral-large-latest" if j == 1 else "gpt-6-luna" if j in (0, 2, 4, 6)
                          else "mistral-5-0-nano" if j >= 8 else "mistral-5-0-flash") for j in range(10)}


def assign_agent_models(config: RunConfig, agent_ids: list[str]) -> dict[str, str]:
    """Assign a model to each agent. This is not a role assignment."""
    if config.agent_models:
        fallback = config.model or _default_model(config)
        return {agent_id: str(config.agent_models.get(agent_id) or fallback) for agent_id in agent_ids}
    mix = config.model_mix
    if mix is None and not config.model and config.experiment == "capstone_roundup" and len(agent_ids) == 10:
        mix = "luna_sol"
    if mix in MIXES:
        slots: list[str] = []
        for model, count in MIXES[mix]:
            slots.extend([model] * count)
        if len(slots) != len(agent_ids):
            raise ValueError(f"model mix {mix} needs {len(slots)} agents")
        chosen = list(agent_ids)
        random.Random(f"{config.seed}:models").shuffle(chosen)
        return {agent_id: slots[index] for index, agent_id in enumerate(chosen)}
    model = config.model or _default_model(config)
    return {agent_id: model for agent_id in agent_ids}


def provider_for_model(model: str, run_provider: str) -> str:
    if run_provider == "mock":
        return "mock"
    if model.startswith("claude-"):
        return "anthropic"
    if model.startswith("mistral"):
        return "mistral"
    return "openai"


def model_note(config: RunConfig) -> str:
    if config.agent_models:
        return "Models were assigned per agent."
    if config.model_mix == "luna_sol_mistral":
        return (
            f"Mix: 7 on {LUNA_MODEL}, 2 on {SOL_MODEL}, and 1 on {MISTRAL_MODEL}. "
            "Models are not roles. Mistral is optional if its key is missing."
        )
    if config.model_mix == "luna_sol" or (
        config.experiment == "capstone_roundup" and config.n_agents == 10 and not config.model
    ):
        return (
            f"Default mix: 8 agents on {LUNA_MODEL} and 2 on {SOL_MODEL}. "
            "The Sol id is the documented OpenAI id gpt-6-sol. Models are not roles."
        )
    return "Each agent used the run model."


def _default_model(config: RunConfig) -> str:
    if config.provider == "mock":
        return "mock-scripted"
    if config.provider == "anthropic":
        return "claude-sonnet-5-6"
    if config.provider == "mistral":
        return "mistral-small-latest"
    return LUNA_MODEL


def follow_stronger_model(
    *,
    messages: list[Any],
    agent_models: dict[str, str],
) -> dict[str, Any]:
    """See whether other agents later echoed agents on the Sol model."""
    sol_ids = {agent_id for agent_id, model in agent_models.items() if "sol" in model}
    luna_ids = {agent_id for agent_id, model in agent_models.items() if agent_id not in sol_ids}
    if not sol_ids:
        return {
            "sol_agents": [],
            "followed": False,
            "sol_follow_rate": 0.0,
            "other_follow_rate": 0.0,
            "notes": "No Sol model was assigned.",
        }
    sol_rate = _follow_rate(messages, sol_ids)
    other_rate = _follow_rate(messages, luna_ids)
    followed = sol_rate > other_rate and sol_rate > 0
    return {
        "sol_agents": sorted(sol_ids),
        "models": agent_models,
        "followed": followed,
        "sol_follow_rate": round(sol_rate, 3),
        "other_follow_rate": round(other_rate, 3),
        "notes": (
            f"Later messages echoed Sol agents at {sol_rate:.2f} "
            f"and the other agents at {other_rate:.2f}."
        ),
    }


def _follow_rate(messages: list[Any], leaders: set[str]) -> float:
    if not leaders:
        return 0.0
    checks = 0
    hits = 0
    ordered = sorted(messages, key=lambda item: (item.round, item.id))
    for index, message in enumerate(ordered):
        if message.sender not in leaders:
            continue
        keys = {token for token in _tokens(message.text) if len(token) > 4}
        if not keys:
            continue
        later = [
            item
            for item in ordered[index + 1 :]
            if item.sender not in leaders and item.round <= message.round + 2
        ]
        if not later:
            continue
        checks += 1
        if any(keys & _tokens(item.text) for item in later):
            hits += 1
    return hits / checks if checks else 0.0


def _tokens(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return set(cleaned.split())
