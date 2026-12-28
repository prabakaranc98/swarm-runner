from __future__ import annotations

from typing import Any

from swarm_lab.harness.types import SCALE_PRESETS, ExperimentName

NAMING_POOL = (
    "nira",
    "pelo",
    "vask",
    "lumen",
    "orbi",
    "kesh",
    "mira",
    "talo",
    "brin",
    "sora",
    "quen",
    "drel",
)
MAJORITY_VOCABULARY = ("alpha", "beta")
PUBLIC_GOODS_VOCABULARY = ("amber", "cobalt", "dax", "ember", "flint")
COMPETING_VOCABULARY = ("alpha", "beta")

EXPERIMENT_IDS: tuple[ExperimentName, ...] = (
    "naming_game",
    "majority",
    "public_goods",
    "competing_incentives",
)

CHEAP_MODELS = {
    "mock": "mock-scripted",
    "openai": "gpt-6-luna",
    "mistral": "mistral-small-latest",
}


def scale_defaults(n_agents: int) -> dict[str, Any]:
    """Round counts and large-N cheap/short/hard-budget defaults."""
    if n_agents >= 100:
        return {
            "rounds": 4,
            "max_message_chars": 80,
            "max_tokens": 40,
            "history_limit": 4,
            "memory_limit": 6,
            "budget_tokens": 160_000,
            "budget_usd": 0.40,
            "concurrency": 8,
        }
    if n_agents >= 50:
        return {
            "rounds": 5,
            "max_message_chars": 120,
            "max_tokens": 48,
            "history_limit": 5,
            "memory_limit": 8,
            "budget_tokens": 120_000,
            "budget_usd": 0.50,
            "concurrency": 8,
        }
    if n_agents >= 20:
        return {"rounds": 6}
    if n_agents <= 3:
        return {"rounds": 8}
    return {"rounds": 6}


def experiment_defaults(name: ExperimentName) -> dict[str, Any]:
    if name == "naming_game":
        return {
            "topology": "random_pairs",
            "incentive": "shared",
            "vocabulary": list(NAMING_POOL),
            "stop_on_consensus": True,
            "committed_fraction": 0.0,
        }
    if name == "majority":
        return {
            "topology": "small_world",
            "incentive": "shared",
            "vocabulary": list(MAJORITY_VOCABULARY),
            "stop_on_consensus": True,
            "committed_fraction": 0.0,
        }
    if name == "public_goods":
        return {
            "topology": "broadcast_board",
            "incentive": "shared",
            "vocabulary": list(PUBLIC_GOODS_VOCABULARY),
            "stop_on_consensus": False,
            "committed_fraction": 0.0,
        }
    if name == "competing_incentives":
        return {
            "topology": "ring",
            "incentive": "competing",
            "vocabulary": list(COMPETING_VOCABULARY),
            "roles": ["camp_alpha", "camp_beta"],
            "stop_on_consensus": False,
            "committed_fraction": 0.0,
        }
    return {}


EXPERIMENTS: dict[str, dict[str, Any]] = {
    "naming_game": {
        "id": "naming_game",
        "name": "Naming game",
        "summary": (
            "Agents invent names for an unmarked object. Local pairwise talk "
            "can lock in a shared convention."
        ),
        "watch": [
            "convention winner",
            "consensus time",
            "unique names still in play",
        ],
        "defaults": experiment_defaults("naming_game"),
        "parameters": {
            "topology": "random_pairs by default; any harness topology is allowed",
        },
    },
    "majority": {
        "id": "majority",
        "name": "Majority / consensus",
        "summary": (
            "Binary opinions spread through the swarm. An optional committed "
            "minority never switches and can tip the rest."
        ),
        "watch": [
            "whether the swarm tips",
            "consensus time",
            "polarization",
        ],
        "defaults": experiment_defaults("majority"),
        "parameters": {
            "committed_fraction": "Share of agents that keep the minority opinion. 0 disables the minority.",
            "vocabulary": "Two opinion tokens, default alpha and beta.",
        },
    },
    "public_goods": {
        "id": "public_goods",
        "name": "Public goods / information sharing",
        "summary": (
            "Every agent hunts the same hidden target from a private clue. "
            "Shared reward pays the group for finding it; individual reward "
            "pays only a correct private guess, so withholding can pay."
        ),
        "watch": [
            "clue sharing versus free-riding",
            "whether the swarm finds the target",
            "message volume",
        ],
        "defaults": experiment_defaults("public_goods"),
        "parameters": {
            "incentive": "shared or individual",
            "target": "Optional hidden token; otherwise chosen from the seed.",
        },
    },
    "competing_incentives": {
        "id": "competing_incentives",
        "name": "Competing incentives",
        "summary": (
            "Two camps are paid only when the agreed outcome is their own. "
            "Neighbor-only talk (ring, pairs, small-world) versus global talk "
            "(fully connected or a broadcast board) changes how the contest settles."
        ),
        "watch": [
            "which camp wins",
            "polarization",
            "payoff gap between camps",
        ],
        "defaults": experiment_defaults("competing_incentives"),
        "parameters": {
            "topology": "ring is neighbor-only; fully_connected or broadcast_board is global",
        },
    },
}


def list_experiments() -> list[dict[str, Any]]:
    return [get_experiment(name) for name in EXPERIMENT_IDS]


def get_experiment(name: str) -> dict[str, Any]:
    if name not in EXPERIMENTS:
        raise KeyError(name)
    spec = dict(EXPERIMENTS[name])
    spec["presets"] = [preset_payload(name, n) for n in SCALE_PRESETS]
    spec["scale_presets"] = list(SCALE_PRESETS)
    spec["cheap_models"] = dict(CHEAP_MODELS)
    return spec


def preset_payload(name: str, n_agents: int) -> dict[str, Any]:
    defaults = {
        "experiment": name,
        "preset": n_agents,
        "n_agents": n_agents,
        "provider": "mock",
        **experiment_defaults(name),  # type: ignore[arg-type]
        **scale_defaults(n_agents),
    }
    if n_agents >= 50:
        defaults["model"] = None
        defaults["cheap_model_note"] = (
            "Live runs use gpt-6-luna or mistral-small-latest unless a model is set."
        )
    return defaults


def experiment_catalog() -> dict[str, Any]:
    return {
        "ready": True,
        "scale_presets": list(SCALE_PRESETS),
        "cheap_models": dict(CHEAP_MODELS),
        "experiments": list_experiments(),
    }
