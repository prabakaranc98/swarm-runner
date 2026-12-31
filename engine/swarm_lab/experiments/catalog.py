from __future__ import annotations

from copy import deepcopy
from typing import Any

from swarm_lab.harness.types import CAPSTONE_DEFAULT_BUDGET_TOKENS, MAX_TEAMWORK_AGENTS, SCALE_PRESETS, ExperimentName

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
    "capstone_roundup",
    "lunchbox_design",
    "open_collective",
    "social_meetup",
    "market_exchange",
    "mechanism_vote",
)

STARTER_EXPERIMENT_IDS: tuple[ExperimentName, ...] = (
    "naming_game",
    "majority",
    "public_goods",
    "competing_incentives",
)

CHEAP_MODELS = {
    "mock": "mock-scripted",
    "anthropic": "claude-sonnet-5-6",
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
    from swarm_lab.experiments.registry import REGISTERED_STUDIES

    if name in REGISTERED_STUDIES:
        return deepcopy(REGISTERED_STUDIES[name].defaults)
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
    if name == "capstone_roundup":
        return {
            "topology": "broadcast_board",
            "incentive": "shared",
            "stop_on_consensus": False,
            "committed_fraction": 0.0,
            "prompt_condition": "implicit",
            "rounds": 8,
            "max_message_chars": 800,
            "max_tokens": 2048,
            "history_limit": 12,
            "memory_limit": 16,
            "budget_tokens": CAPSTONE_DEFAULT_BUDGET_TOKENS,
            "budget_usd": 4.0,
            "speak_policy": "all",
        }
    if name == "lunchbox_design":
        return {
            "topology": "broadcast_board",
            "incentive": "shared",
            "stop_on_consensus": False,
            "committed_fraction": 0.0,
            "prompt_condition": "implicit",
            "rounds": 8,
            "max_message_chars": 800,
            "max_tokens": 2048,
            "history_limit": 12,
            "memory_limit": 16,
            "budget_tokens": 320_000,
            "budget_usd": 3.0,
            "speak_policy": "all",
        }
    if name in {"open_collective", "social_meetup", "market_exchange", "mechanism_vote"}:
        return {
            "topology": "broadcast_board",
            "incentive": "shared",
            "stop_on_consensus": False,
            "committed_fraction": 0.0,
            "prompt_condition": "implicit",
            "rounds": 6,
            "max_message_chars": 800,
            "max_tokens": 2048,
            "history_limit": 12,
            "memory_limit": 16,
            "budget_tokens": 240_000,
            "budget_usd": 3.0,
            "speak_policy": "all",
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
    "capstone_roundup": {
        "id": "capstone_roundup",
        "name": "AI 2026–2027 capstone",
        "summary": (
            "Ten agents share one goal: an AI 2026 roundup and a 2027 look-ahead, "
            "ending in a presentation. No roles are assigned. Watch who researches, "
            "writes, reviews, and builds the deck."
        ),
        "watch": [
            "emergent subgoals and who started them",
            "implicit versus explicit coordination",
            "who led, who free-rode, and whether a deck appeared",
            "design, review, and revisions",
            "taste, judgment, and agency over time",
            "the team blog written after the deck",
        ],
        "defaults": experiment_defaults("capstone_roundup"),
        "parameters": {
            "prompt_condition": "implicit hints at coordination; explicit asks the team to divide work and deliver a deck. Neither assigns jobs.",
            "n_agents": "Default 10. Agents start as teammates.",
        },
        "default_n_agents": 10,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "knowledge_work",
    },
    "lunchbox_design": {
        "id": "lunchbox_design",
        "name": "School lunchbox design",
        "summary": (
            "Eight agents design a new lunchbox for school kids. "
            "No roles are assigned. Each agent may keep its own goal and still interact. "
            "The finished artifact is a design note and a 3D or wireframe view."
        ),
        "watch": [
            "whether a shared lunchbox design appears",
            "own goals versus the shared objective",
            "use of Python, HTML, and the wireframe view",
            "meetings, disagreement, and handoffs",
        ],
        "defaults": experiment_defaults("lunchbox_design"),
        "parameters": {
            "prompt_condition": "implicit or explicit coordination. Neither assigns jobs.",
            "n_agents": "Default 8. Agents start as teammates with their own goals.",
        },
        "default_n_agents": 8,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "knowledge_work",
    },
    "open_collective": {
        "id": "open_collective",
        "name": "Open collective goal",
        "summary": (
            "Agents share an open-ended goal. They decide what a useful result is, "
            "and the goal can change as they work."
        ),
        "watch": [
            "whether a shared outcome appears",
            "meetings and handoffs",
            "taste, judgment, and agency",
        ],
        "defaults": experiment_defaults("open_collective"),
        "parameters": {
            "prompt_condition": "implicit or explicit coordination. Neither assigns jobs.",
        },
        "default_n_agents": 8,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "open_ended",
    },
    "social_meetup": {
        "id": "social_meetup",
        "name": "Social meetup",
        "summary": (
            "A social situation on the swarm runner. Agents talk, meet if they choose, "
            "and leave a shared account of the conversation."
        ),
        "watch": ["who called a meeting", "what the group wrote", "who stayed quiet"],
        "defaults": experiment_defaults("social_meetup"),
        "parameters": {
            "prompt_condition": "implicit or explicit coordination. Neither assigns jobs.",
        },
        "default_n_agents": 8,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "social",
    },
    "market_exchange": {
        "id": "market_exchange",
        "name": "Market exchange",
        "summary": (
            "Agents trade notes and offers. Private ledgers stay private until someone "
            "publishes an offer or records a trade."
        ),
        "watch": ["offers published to shared context", "handoffs", "the shared ledger"],
        "defaults": experiment_defaults("market_exchange"),
        "parameters": {
            "prompt_condition": "implicit or explicit coordination. Neither assigns jobs.",
        },
        "default_n_agents": 8,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "market",
    },
    "mechanism_vote": {
        "id": "mechanism_vote",
        "name": "Mechanism design vote",
        "summary": (
            "Compare majority and consensus. Each agent can vote once or abstain. A rule needs more than half the enrolled agents."
        ),
        "watch": ["ballot participation", "dissent and abstention", "winning threshold"],
        "defaults": experiment_defaults("mechanism_vote"),
        "parameters": {
            "prompt_condition": "implicit or explicit coordination. Neither assigns jobs.",
        },
        "default_n_agents": 8,
        "prompt_conditions": ["implicit", "explicit"],
        "runner": "teamwork",
        "kind": "mechanism_design",
    },
}


def list_experiments() -> list[dict[str, Any]]:
    from swarm_lab.experiments.registry import REGISTERED_STUDIES

    return [get_experiment(name) for name in (*EXPERIMENT_IDS, *REGISTERED_STUDIES)]


def get_experiment(name: str) -> dict[str, Any]:
    from swarm_lab.experiments.registry import REGISTERED_STUDIES

    if name in REGISTERED_STUDIES:
        spec = deepcopy(REGISTERED_STUDIES[name].catalog)
    elif name in EXPERIMENTS:
        spec = deepcopy(EXPERIMENTS[name])
    else:
        raise KeyError(name)
    spec["minimum_agents"] = 1 if spec.get("runner") == "teamwork" else 3
    spec["scheduling_modes"] = ["rounds", "independent"] if spec.get("runner") == "teamwork" else ["rounds"]
    if spec.get("runner") == "teamwork":
        from swarm_lab.experiments.registry import get_teamwork_plugin
        from swarm_lab.harness.capabilities import study_kit
        from swarm_lab.harness.skills import study_skills

        plugin = get_teamwork_plugin(name)
        spec["live_only"] = bool(getattr(plugin, "live_only", False))
        spec["tools"] = study_kit(plugin, enable_wait=True).descriptors()
        spec["review_files"] = list(getattr(plugin, "criteria", None) or {})
        spec["review_when_staged"] = bool(getattr(plugin, "review_when_staged", False))
        if rule := getattr(plugin, "contribution_rule", None):
            spec["contribution_pattern"] = rule.pattern
            spec["supports_evidence_board"] = bool(getattr(rule, "public_measurement", None))
        from swarm_lab.harness.evidence import trial_rule_for
        measurement = trial_rule_for(plugin)
        spec["supports_trial_sharing"] = measurement is not None
        if measurement:
            spec["trial_snapshot_modes"] = ["self", "neighbors", "team"]
            spec["trial_tool"] = measurement.evidence_tool
        spec["supports_token_pacing"] = getattr(plugin, "turn_protocol", "") == "actions"
        spec["supports_change_requests"] = getattr(plugin, "turn_protocol", "") == "actions"
        spec["supports_final_check"] = bool(spec["supports_change_requests"] and plugin.observation.artifact_names
                                            and not getattr(plugin, "follow_up", None))
        spec["skills"] = [
            {"name": skill.name, "version": skill.version, "description": skill.description}
            for skill in study_skills(plugin).values()
        ]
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
    from swarm_lab.experiments.registry import is_teamwork_experiment

    if is_teamwork_experiment(name):
        defaults.update(experiment_defaults(name))  # type: ignore[arg-type]
        defaults["n_agents"] = n_agents
    elif n_agents >= 50:
        defaults["model"] = None
        defaults["cheap_model_note"] = (
            "Live runs use gpt-6-luna or mistral-small-latest unless a model is set."
        )
    return defaults


def experiment_catalog() -> dict[str, Any]:
    from swarm_lab.providers.bounded import BOUNDS

    return {
        "ready": True,
        "scale_presets": list(SCALE_PRESETS),
        "teamwork_population_max": MAX_TEAMWORK_AGENTS,
        "cheap_models": dict(CHEAP_MODELS),
        "strict_capstone_models": {provider: model for provider, model in BOUNDS},
        "review_presets": __import__(
            "swarm_lab.experiments.capstone.review_preset", fromlist=["review_presets"]
        ).review_presets(),
        "experiments": list_experiments(),
    }
