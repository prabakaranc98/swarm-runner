from __future__ import annotations

import random
from typing import Any

from pydantic import BaseModel, Field

from swarm_lab.experiments.catalog import EXPERIMENT_IDS, experiment_defaults, scale_defaults
from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment, teamwork_default_n
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.evidence import trial_rule_for
from swarm_lab.harness.context_documents import ContextDocument, ContextPack, MAX_CONTEXT_DOCUMENTS
from swarm_lab.harness.skills import study_skills
from swarm_lab.harness.review_policy import active_criteria
from swarm_lab.harness.types import (
    CAPSTONE_TOKEN_CAP,
    MAX_SOCIAL_AGENTS,
    MAX_TEAMWORK_AGENTS,
    ReplyLimit,
    SCALE_PRESETS,
    ExperimentName,
    IncentiveKind,
    RunConfig,
    ScalePreset,
    LabPurpose,
    PromptCondition,
    SpeakPolicy,
    SchedulingMode,
    TurnLead,
    TopologyName,
)
from swarm_lab.harness.context import ContextPolicy
from swarm_lab.harness.output_constraints import OutputConstraint
from swarm_lab.schemas import ProviderName

LARGE_N_FIELDS = (
    "rounds",
    "max_message_chars",
    "max_tokens",
    "history_limit",
    "memory_limit",
    "budget_tokens",
    "budget_usd",
    "concurrency",
)


class StartRunRequest(BaseModel):
    experiment: ExperimentName | None = None
    preset: ScalePreset | None = None
    n_agents: int | None = Field(default=None, ge=1, le=MAX_TEAMWORK_AGENTS)
    topology: TopologyName | None = None
    incentive: IncentiveKind | None = None
    provider: ProviderName | None = None
    model: str | None = None
    seed: int | None = None
    rounds: int | None = Field(default=None, ge=1, le=200)
    max_message_chars: int | None = Field(default=None, ge=16, le=2000)
    history_limit: int | None = Field(default=None, ge=1, le=40)
    memory_limit: int | None = Field(default=None, ge=1, le=80)
    concurrency: int | None = Field(default=None, ge=1, le=32)
    scheduling: SchedulingMode | None = None
    max_turn_lead: TurnLead | None = None
    share_search_results: bool = Field(default=True, strict=True)
    budget_tokens: int | None = Field(default=None, ge=1)
    budget_usd: float | None = Field(default=None, ge=0)
    speak_policy: SpeakPolicy | None = None
    speak_fraction: float | None = Field(default=None, gt=0, le=1)
    stop_on_consensus: bool | None = None
    vocabulary: list[str] | None = None
    roles: list[str] | None = None
    max_tokens: ReplyLimit | None = None
    agent_max_tokens: dict[str, ReplyLimit] = Field(default_factory=dict, max_length=MAX_TEAMWORK_AGENTS)
    retry_attempts: int | None = Field(default=None, ge=1, le=8)
    committed_fraction: float | None = Field(default=None, ge=0.0, le=0.49)
    target: str | None = None
    prompt_condition: PromptCondition | None = None
    purpose: LabPurpose | None = None
    agent_models: dict[str, str] | None = None
    model_mix: str | None = None
    luna_responses: bool = False
    mentor_enabled: bool | None = None
    lead_id: str | None = None
    secondary_incentives: dict[str, str] | None = None
    trial_skills: dict[str, str] | None = None
    starting_weights: tuple[int, int] | None = None
    shared_brief: str | None = Field(default=None, max_length=1200)
    agent_goals: dict[str, str] | None = None
    agent_behavior: dict[str, str] | None = None
    context_policy: ContextPolicy = Field(default_factory=ContextPolicy)
    output_constraints: list[OutputConstraint] = Field(default_factory=list, max_length=64)
    file_leads: dict[str, str] = Field(default_factory=dict, max_length=64)
    final_writer: str | None = Field(default=None, min_length=1, max_length=80)
    min_contributors: int | None = Field(default=None, ge=1, strict=True)
    staged_review: bool = False
    panel_source: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    dispute_panel_size: int = Field(default=0, ge=0, le=1000, strict=True)
    repair_rounds: int = Field(default=0, ge=0, le=198)
    require_roundup_evidence: bool = False
    blog_rounds: int | None = Field(default=None, ge=1, le=8)
    mentor_critique_rounds: int | None = Field(default=None, ge=1, le=4)
    mentor_revision_rounds: int | None = Field(default=None, ge=1, le=4)
    tool_permissions: dict[str, list[str]] | None = None
    agent_skills: dict[str, list[str]] | None = None
    context_documents: list[ContextDocument] = Field(default_factory=list, max_length=MAX_CONTEXT_DOCUMENTS)


def resolve_run_config(payload: StartRunRequest | RunConfig | dict[str, Any]) -> RunConfig:
    request = as_run_request(payload)
    provided = request.model_dump(exclude_unset=True, exclude={"context_documents"})
    if request.max_tokens is None:
        provided.pop("max_tokens", None)
    experiment: ExperimentName = request.experiment or "generic"

    if experiment != "generic" and experiment not in EXPERIMENT_IDS and not is_teamwork_experiment(experiment):
        raise ValueError(f"unknown experiment: {experiment}")

    if request.starting_weights is not None and (
        experiment != "dispatch_search" or any(abs(w) > 8 for w in request.starting_weights)
    ):
        raise ValueError("Starting weights require dispatch_search and two integers from -8 to 8")
    if request.agent_models and not is_teamwork_experiment(experiment):
        raise ValueError("Per-agent models require a teamwork study")
    if request.scheduling == "independent" and not is_teamwork_experiment(experiment):
        raise ValueError("independent scheduling requires a teamwork study; social studies use synchronized rounds")

    if request.preset is not None and request.preset not in SCALE_PRESETS:
        raise ValueError(f"preset must be one of {list(SCALE_PRESETS)}")
    if (
        request.preset is not None
        and request.n_agents is not None
        and request.preset != request.n_agents
    ):
        raise ValueError("preset and n_agents must match when both are set")

    default_n = teamwork_default_n(experiment) if is_teamwork_experiment(experiment) else 8
    n_agents = request.n_agents or request.preset or default_n
    if not is_teamwork_experiment(experiment):
        if request.shared_brief or request.trial_skills:
            raise ValueError("Work briefs and trial skills require a teamwork study")
        if request.context_documents:
            raise ValueError("Run context documents require a teamwork study")
        if n_agents < 3:
            raise ValueError("Social experiments require at least three agents")
        if n_agents > MAX_SOCIAL_AGENTS:
            raise ValueError(f"Social experiments support up to {MAX_SOCIAL_AGENTS} agents")
    merged: dict[str, Any] = RunConfig().model_dump()
    merged["experiment"] = experiment
    merged["n_agents"] = n_agents
    if request.preset is not None:
        merged["preset"] = request.preset
    elif n_agents in SCALE_PRESETS and experiment != "generic":
        merged["preset"] = n_agents

    if experiment != "generic":
        merged.update(experiment_defaults(experiment))
        if not is_teamwork_experiment(experiment):
            for key, value in scale_defaults(n_agents).items():
                if key not in provided:
                    merged[key] = value
            if n_agents >= 50 and "model" not in provided:
                merged["model"] = None
        elif "n_agents" not in provided and request.preset is None:
            merged["n_agents"] = default_n
            n_agents = default_n

    for key, value in provided.items():
        if key in {"experiment", "preset"}:
            continue
        merged[key] = value

    merged["n_agents"] = n_agents
    merged["experiment"] = experiment
    if request.agent_max_tokens and (not is_teamwork_experiment(experiment) or merged["provider"] == "mock"):
        raise ValueError("Per-agent reply limits require a live teamwork study")
    if experiment == "capstone_roundup" and merged["provider"] != "mock":
        from swarm_lab.providers.luna_responses import MIN_OUTPUT, LAB_MAX_OUTPUT
        if request.agent_max_tokens or merged["max_tokens"] > LAB_MAX_OUTPUT:
            raise ValueError("Strict roundup runs use one verified reply limit up to 4096 tokens")
        if merged.get("luna_responses") and merged["max_tokens"] < MIN_OUTPUT:
            raise ValueError(f"Counted Luna replies require at least {MIN_OUTPUT} output tokens")
    plugin = get_teamwork_plugin(experiment) if is_teamwork_experiment(experiment) else None
    criteria = active_criteria(plugin, staged=merged["staged_review"], panel=merged["panel_source"]) or {}
    policy = ContextPolicy.model_validate(merged["context_policy"])
    if policy.explicit_decisions and (plugin is not None or merged["provider"] == "mock"):
        raise ValueError("Explicit decisions require a live conversational study")
    if (policy.project_board or policy.share_trials or policy.trial_snapshot or policy.peer_critique or policy.retain_updates) and (
        merged["scheduling"] != "rounds" or merged["provider"] == "mock"
        or getattr(plugin, "turn_protocol", "") != "actions" or merged["panel_source"]
    ):
        raise ValueError("Project policies require synchronized live action rounds without panel replay")
    if (policy.final_barrier or policy.calls_per_turn is not None) and (
        merged["provider"] == "mock" or getattr(plugin, "turn_protocol", "") != "actions"
    ):
        raise ValueError("Turn limits and final barriers require live action agents")
    if merged["dispute_panel_size"] and policy.calls_per_turn == 1:
        raise ValueError("A dispute panel needs at least two replies to read evidence and then vote")
    if merged.get("max_turn_lead") is not None and merged["scheduling"] != "independent":
        raise ValueError("max_turn_lead applies only to independent scheduling")
    if policy.final_barrier and (
        merged["scheduling"] != "independent" or merged["rounds"] < 2
        or merged["speak_policy"] != "all" or n_agents < 2
    ):
        raise ValueError("A final barrier requires two or more independent agents with all speakers and at least two turns")
    if policy.trial_snapshot:
        if policy.share_trials:
            raise ValueError("Choose immediate trial sharing or a previous-round snapshot")
        if merged["rounds"] < 2 or not trial_rule_for(plugin):
            raise ValueError("Trial snapshots require a public trial projection and at least two rounds")
        if policy.trial_snapshot == "team" and merged["topology"] not in {"fully_connected", "broadcast_board"}:
            raise ValueError("Team snapshots require an all-to-all topology. Use neighbors on a sparse graph.")
    if policy.share_trials and (
        merged["topology"] not in {"fully_connected", "broadcast_board"}
        or not trial_rule_for(plugin)
    ):
        raise ValueError("Trial sharing requires an all-to-all topology and a public trial projection")
    if (policy.require_final_approval or policy.review_reference is not None) and not policy.final_check:
        raise ValueError("Final approval and review references require final_check")
    if policy.review_reference is not None and not policy.review_reference.strip():
        raise ValueError("Provide a nonempty review reference")
    if policy.final_check and (
        not policy.peer_critique or merged["rounds"] < 4 or merged.get("mentor_enabled")
        or getattr(plugin, "follow_up", None) or not getattr(getattr(plugin, "observation", None), "artifact_names", ())
    ):
        raise ValueError("Final check requires peer critique, a declared file, four rounds and no follow-up or mentor")
    if policy.peer_critique and (not policy.response_round or merged["rounds"] < 3):
        raise ValueError("Peer critique requires a response round and at least three rounds")
    if policy.response_round and (
        not policy.track_changes or merged["rounds"] < 2 or n_agents < 2
        or merged["scheduling"] != "rounds" or merged["speak_policy"] != "all"
        or merged["final_writer"] or criteria or merged["staged_review"] or merged["panel_source"]
        or merged["provider"] == "mock" or getattr(plugin, "turn_protocol", "") != "actions"
    ):
        raise ValueError("Response round requires change tracking, at least two live action agents and "
                         "two synchronized rounds with all speakers, without a final writer or review gate")
    if merged["final_writer"] is not None and (
        criteria or merged["provider"] == "mock" or merged["scheduling"] != "rounds"
        or merged["staged_review"] or merged["panel_source"] or getattr(plugin, "turn_protocol", "") != "actions"
    ):
        raise ValueError("A final writer requires live action agents in rounds without mandatory peer review")
    if merged["min_contributors"] is not None and (
        not getattr(plugin, "contribution_rule", None) or merged["provider"] == "mock" or merged["panel_source"]
    ):
        raise ValueError("Minimum contributors requires a live study with individual submissions")
    if request.output_constraints:
        if any(rule.path not in criteria for rule in request.output_constraints):
            raise ValueError("Output constraint must name a declared review file")
    if request.context_policy.evidence_board and (
        merged["provider"] == "mock" or merged["panel_source"] or getattr(plugin, "turn_protocol", "") != "actions"
        or not getattr(getattr(plugin, "contribution_rule", None), "public_measurement", None)
    ):
        raise ValueError("Evidence board requires a live study with a public measurement")
    if (policy.fresh_board or policy.track_changes) and (
        not is_teamwork_experiment(experiment) or merged["provider"] == "mock"
        or getattr(get_teamwork_plugin(experiment), "turn_protocol", "") != "actions"
    ):
        raise ValueError("Board filtering requires live action agents" if policy.fresh_board
                         else "Change requests require live action agents")
    if request.context_policy.focus_work or request.file_leads or request.context_policy.recall_pages:
        plugin = get_teamwork_plugin(experiment) if is_teamwork_experiment(experiment) else None
        if (not criteria or getattr(plugin, "turn_protocol", "") != "actions"
                or merged["provider"] == "mock"):
            raise ValueError("Focused work requires live action agents with a delivery checklist")
        if set(request.file_leads) - set(plugin.criteria):
            raise ValueError("File leads must name declared review files")
        if sum(len(path) + len(actor) + 6 for path, actor in request.file_leads.items()) > 1200:
            raise ValueError("Public file leads exceed 1200 characters")
    if request.context_policy.pace_tokens and (
        not is_teamwork_experiment(experiment) or merged["scheduling"] != "rounds"
        or merged["provider"] == "mock" or getattr(get_teamwork_plugin(experiment), "turn_protocol", "") != "actions"
    ):
        raise ValueError("Token pacing requires synchronized rounds with live action agents")
    if merged["panel_source"]:
        if request.context_policy.recall_pages:
            raise ValueError("Independent panel replay uses its own passage evidence")
        plugin = get_teamwork_plugin(experiment) if is_teamwork_experiment(experiment) else None
        if (not getattr(plugin, "criteria", None) or getattr(plugin, "turn_protocol", "") != "actions"
                or getattr(plugin, "follow_up", None) or getattr(plugin, "mentor", None)
                or merged["scheduling"] != "rounds" or merged["provider"] == "mock"
                or merged["staged_review"] or merged["repair_rounds"] or merged["rounds"] != 1
                or not merged["dispute_panel_size"] or request.context_documents):
            raise ValueError("A panel replay requires one live panel-only round on a checklist study")
    if size := merged["dispute_panel_size"]:
        if not (merged["repair_rounds"] or merged["panel_source"]) or not 2 <= size <= n_agents - 3:
            raise ValueError("A dispute panel requires correction rounds and at least two peers beyond the author and two voters")
    if merged["repair_rounds"] and (
        not merged["staged_review"] or merged["rounds"] - merged["repair_rounds"] < 2
    ):
        raise ValueError("Reserve repair rounds only with staged review and at least two earlier rounds")
    if merged.get("staged_review") and (
        not is_teamwork_experiment(experiment) or not getattr(get_teamwork_plugin(experiment), "criteria", None)
        or merged["provider"] == "mock" or merged["scheduling"] != "rounds" or merged["rounds"] < 2
    ):
        raise ValueError("Staged review requires a live review checklist and at least two synchronized rounds")
    if merged.get("require_roundup_evidence") and (experiment != "capstone_roundup" or merged["provider"] == "mock"):
        raise ValueError("Roundup evidence review requires a live AI roundup")
    if merged.get("luna_responses") and (experiment != "capstone_roundup" or merged["provider"] == "mock"):
        raise ValueError("Luna Responses opt-in is only supported for live capstone")
    if experiment == "capstone_roundup" and merged["provider"] != "mock":
        if (merged.get("budget_tokens") or 0) > CAPSTONE_TOKEN_CAP:
            raise ValueError(f"Live capstone token budget cannot exceed {CAPSTONE_TOKEN_CAP:,}")
    if experiment == "public_goods":
        merged["target"] = _resolve_target(merged)
    if experiment == "majority":
        vocabulary = [token.strip() for token in merged.get("vocabulary") or [] if token.strip()]
        if len(vocabulary) != 2:
            raise ValueError("majority vocabulary must contain exactly two tokens")
        merged["vocabulary"] = vocabulary
    if experiment == "competing_incentives":
        vocabulary = [token.strip() for token in merged.get("vocabulary") or [] if token.strip()]
        if len(vocabulary) < 2:
            raise ValueError("competing_incentives vocabulary must contain at least two tokens")
        merged["vocabulary"] = vocabulary
        if not merged.get("roles"):
            merged["roles"] = ["camp_alpha", "camp_beta"]
    if is_teamwork_experiment(experiment):
        if getattr(get_teamwork_plugin(experiment), "live_only", False) and merged["provider"] == "mock":
            raise ValueError("Studio projects require a live model provider")
        merged["roles"] = None
        if merged.get("prompt_condition") not in {"implicit", "explicit"}:
            merged["prompt_condition"] = "implicit"
        if merged.get("purpose") not in {"work", "experiment"}:
            merged["purpose"] = "experiment"
        if merged.get("model_mix") not in {None, "luna_sol", "luna_sol_mistral"}:
            raise ValueError("model_mix must be luna_sol or luna_sol_mistral")
        incentives = merged.get("secondary_incentives") or {}
        allowed = {"cite_own_notes", "speak_less"}
        if any(value not in allowed for value in incentives.values()):
            raise ValueError("secondary incentive must be cite_own_notes or speak_less")
        if merged.get("mentor_enabled") is None:
            merged["mentor_enabled"] = True
        _reject_unbounded_notes(merged.get("agent_goals"), "agent goal")
        _reject_unbounded_notes(merged.get("agent_behavior"), "agent behavior")
        selections = merged.get("agent_skills") or {}
        grants = merged.get("tool_permissions") or {}
        profile_ids = (set(merged.get("agent_models") or {}) | set(incentives) | set(request.agent_max_tokens)
                       | set(merged.get("agent_goals") or {}) | set(merged.get("agent_behavior") or {}))
        trials = merged.get("trial_skills") or {}
        plugin = get_teamwork_plugin(experiment)
        check_team = (bool(criteria) and merged["purpose"] == "work" and not merged["panel_source"]
                      and getattr(plugin, "review_policy", None) is not None)
        needs_receipt = getattr(plugin, "requires_task_receipt", False)
        producers = getattr(plugin, "required_writer_tools", ()) if merged["purpose"] == "work" or needs_receipt else ()
        if (producers or selections or grants or request.context_documents or profile_ids or trials or request.file_leads
                or check_team or policy.final_check or merged["min_contributors"] or merged["final_writer"]):
            config = RunConfig.model_validate(merged)
            roster = plugin.build_agents(config)
            identities = {agent.id for agent in roster}
            if (profile_ids | set(trials)) - identities:
                raise ValueError("Unknown agent in profile")
            available = study_skills(plugin)
            for identity, names in selections.items():
                if identity not in identities or set(names) - available.keys():
                    raise ValueError(f"Unknown agent or skill in selection for {identity}")
            documents = request.context_documents
            if len({document.id for document in documents}) != len(documents):
                raise ValueError("Run context document IDs must be unique")
            for document in documents:
                if set(document.agents or ()) - identities:
                    raise ValueError(f"Unknown agent in audience for document {document.id}")
            kit = study_kit(
                plugin, enable_wait=config.scheduling == "independent", context=ContextPack(documents), trials=trials,
                include_review=bool(criteria), share_search_results=config.share_search_results,
            )
            tool_names = set(kit.names())
            from swarm_lab.harness.kit import permissions_for
            if policy.final_check:
                from swarm_lab.harness.topologies import neighbors_for_agent
                permissions = {who: permissions_for(config, who, kit) for who in identities}
                publish = getattr(plugin, "required_writer_tools", ()) or ("fs_write", "publish")
                publishers = {who for who, tools in permissions.items() if tools.intersection(publish)}
                if not any("fs_read" in tools and publishers.intersection(neighbors_for_agent(config, config.rounds, who))
                           for who, tools in permissions.items()):
                    raise ValueError("Final check needs a writer and a reachable independent reader with fs_read")
            if config.final_writer:
                from swarm_lab.harness.team_speakers import speakers
                if (config.final_writer not in speakers(config, roster, config.rounds)
                        or not {"fs_read", "fs_write"} <= permissions_for(config, config.final_writer, kit)):
                    raise ValueError("Final writer must be scheduled in the last round with fs_read and fs_write")
            if config.min_contributors:
                from swarm_lab.harness.contributions import writers
                eligible = writers(config, roster, {who: permissions_for(config, who, kit) for who in identities})
                if config.min_contributors > len(eligible):
                    raise ValueError(f"Minimum contributors exceeds {len(eligible)} scheduled writers with fs_write")
            for lead in set(request.file_leads.values()):
                if lead not in identities or not {"fs_read", "fs_write"} <= permissions_for(config, lead, kit):
                    raise ValueError("File leads must be team members with read and write grants")
            for identity, names in grants.items():
                if identity not in identities:
                    raise ValueError(f"Unknown agent in tool grant for {identity}")
                if unknown := set(names) - tool_names:
                    raise ValueError(f"Unknown tool in grant for {identity}: {', '.join(sorted(unknown))}")

            if producers or check_team:
                from swarm_lab.harness.team_speakers import main_participation
                scheduled = {who: permissions_for(config, who, kit)
                             for who, slots in main_participation(config, roster).items() if slots}
                if producers and not any(tools.intersection(producers) for tools in scheduled.values()):
                    raise ValueError("No scheduled writer for the required output. Grant a scheduled agent "
                                     + " or ".join(producers))
                if needs_receipt and not any("work_update" in tools and tools.intersection(producers)
                                             for tools in scheduled.values()):
                    raise ValueError("A scheduled writer must also have work_update for a task receipt")
            if check_team:
                from swarm_lab.harness.review_policy import policy_for
                policy_for(plugin).check_team(plugin.criteria, scheduled, kit)

    config = RunConfig.model_validate(merged)
    if config.provider != "mock" and (validate := getattr(plugin, "validate_participation", None)):
        validate(config)
    if config.provider == "anthropic":
        from swarm_lab.providers.anthropic_provider import SUPPORTED
        if (config.model and config.model not in SUPPORTED) or config.model_mix or config.agent_models or experiment == "capstone_roundup":
            raise ValueError("Anthropic requires a uniform supported Claude roster outside strict capstone")
    if config.provider != "mock" and experiment != "capstone_roundup":
        from swarm_lab.harness.budget import scheduled_team, token_cost
        from swarm_lab.harness.models import provider_for_model

        assignments = scheduled_team(config) if is_teamwork_experiment(experiment) else [("team", config.model, 1)]
        for actor, assigned, _ in assignments:
            limit = config.reply_limit(actor)
            backend = provider_for_model(assigned, config.provider) if assigned else config.provider
            if limit >= config.budget_tokens or (config.budget_usd > 0 and
                    token_cost(backend, 1, limit, assigned) > config.budget_usd):
                raise ValueError(f"Reply limit for {actor} cannot fit the run budget with input")
    return config


def _reject_unbounded_notes(notes: dict[str, str] | None, label: str) -> None:
    from swarm_lab.harness.context import CUSTOM_NOTE_CHARS

    for agent_id, text in (notes or {}).items():
        if len(str(text)) > CUSTOM_NOTE_CHARS:
            raise ValueError(
                f"{label} for {agent_id} is {len(str(text))} characters; "
                f"the limit is {CUSTOM_NOTE_CHARS}. The text was not shortened."
            )


def _resolve_target(merged: dict[str, Any]) -> str:
    vocabulary = [token.strip() for token in merged.get("vocabulary") or [] if token.strip()]
    if not vocabulary:
        raise ValueError("public_goods vocabulary must contain at least one token")
    target = merged.get("target")
    if target:
        allowed = {token.lower(): token for token in vocabulary}
        if target.lower() not in allowed:
            raise ValueError("public_goods target must be one of the vocabulary tokens")
        return allowed[target.lower()]
    rng = random.Random(f"{merged.get('seed', 1)}:public-goods-target")
    return vocabulary[rng.randrange(len(vocabulary))]


def as_run_request(payload: StartRunRequest | RunConfig | dict[str, Any]) -> StartRunRequest:
    if isinstance(payload, StartRunRequest):
        return payload
    if isinstance(payload, RunConfig):
        return StartRunRequest.model_validate(payload.model_dump())
    return StartRunRequest.model_validate(payload)
