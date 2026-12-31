from __future__ import annotations

from typing import Any

from swarm_lab.harness.models import provider_for_model
from swarm_lab.harness.types import CAPSTONE_TOKEN_CAP, BudgetSnapshot, CostEstimate, RunConfig
from swarm_lab.schemas import ProviderName

# Standard API rates in USD per token. Caps use these, not invoices.
# Sources: OpenAI GPT-6 Luna / Sol model pages, Mistral Small pricing.
MODEL_RATE_CARD: dict[str, tuple[float, float]] = {
    "mock": (0.0, 0.0),
    "claude-sonnet-5-6": (2e-6, 10e-6),
    "claude-haiku-4-5-20251001": (1e-6, 5e-6),
    "mock-scripted": (0.0, 0.0),
    "mock-mentor": (0.0, 0.0),
    "gpt-6-luna": (0.10 / 1_000_000, 0.50 / 1_000_000),
    "gpt-6-sol": (2.00 / 1_000_000, 10.00 / 1_000_000),
    "gpt-6.2-sol": (2.00 / 1_000_000, 10.00 / 1_000_000),
    "gpt-4o-2024-08-06": (2.50 / 1_000_000, 10.00 / 1_000_000),
    # https://docs.mistral.ai/models/mistral-large-4-0 (standard uncached input)
    # https://docs.mistral.ai/inference/pricing?currency=usd
    "mistral-5-0-flash": (0.21e-6, 0.60e-6),
    "mistral-5-flash": (0.21e-6, 0.60e-6),
    "mistral-5-0-nano": (0.105e-6, 0.30e-6),
    "mistral-5-nano": (0.105e-6, 0.30e-6),
    "mistral-large-4-0": (0.70e-6, 2.10e-6),
    "mistral-large-4": (0.70 / 1_000_000, 2.10 / 1_000_000),
    "mistral-large-latest": (0.70 / 1_000_000, 2.10 / 1_000_000),
    "mistral-small-latest": (0.15 / 1_000_000, 0.60 / 1_000_000),
    "mistral-small-2603": (0.15 / 1_000_000, 0.60 / 1_000_000),
}

# Fallback only when the call has no model id.
RATE_CARD: dict[ProviderName, tuple[float, float]] = {
    "mock": (0.0, 0.0),
    "anthropic": MODEL_RATE_CARD["claude-sonnet-5-6"],
    "openai": MODEL_RATE_CARD["gpt-6-luna"],
    "mistral": MODEL_RATE_CARD["mistral-small-latest"],
}


def rates_for(provider: ProviderName | str, model: str | None = None) -> tuple[float, float]:
    if provider == "mock" or (model or "").startswith("mock"):
        return (0.0, 0.0)
    cleaned = (model or "").strip()
    if cleaned in MODEL_RATE_CARD:
        return MODEL_RATE_CARD[cleaned]
    lowered = cleaned.lower()
    if "sol" in lowered:
        return MODEL_RATE_CARD["gpt-6-sol"]
    if "luna" in lowered:
        return MODEL_RATE_CARD["gpt-6-luna"]
    if lowered.startswith("mistral"):
        return MODEL_RATE_CARD["mistral-small-latest"]
    if provider in RATE_CARD:
        return RATE_CARD[provider]  # type: ignore[index]
    return RATE_CARD["openai"]


def token_cost(
    provider: ProviderName | str,
    input_tokens: int,
    output_tokens: int,
    model: str | None = None,
) -> float:
    in_rate, out_rate = rates_for(provider, model)
    return round(input_tokens * in_rate + output_tokens * out_rate, 8)


# Providers in this lab do not return an exact preflight token count.
# Admission reserves a conservative prompt estimate plus the allowed completion.
# Residual limits: the estimate is byte-based, not a tokenizer; a provider that
# reports more usage than reserved is still charged in full and can cross the cap.
PROMPT_OVERHEAD_TOKENS = 8


def estimate_prompt_tokens(messages: list[Any]) -> int:
    total = 0
    for message in messages:
        content = getattr(message, "content", message)
        raw = str(content or "").encode("utf-8")
        total += max(1, (len(raw) + 1) // 2) + PROMPT_OVERHEAD_TOKENS
    return max(1, total)


def estimate_call_reservation(
    messages: list[Any],
    *,
    max_tokens: int,
    provider: ProviderName | str,
    model: str | None,
) -> tuple[int, float]:
    prompt_tokens = estimate_prompt_tokens(messages)
    reserved_tokens = prompt_tokens + max(0, int(max_tokens))
    reserved_cost = token_cost(provider, prompt_tokens, max(0, int(max_tokens)), model)
    return reserved_tokens, reserved_cost


def strict_capstone(config: RunConfig) -> bool:
    return config.experiment == "capstone_roundup" and config.provider != "mock"


class Budget:
    def __init__(self, config: RunConfig) -> None:
        self.strict_tokens = strict_capstone(config)
        self.budget_tokens = min(config.budget_tokens, CAPSTONE_TOKEN_CAP) if self.strict_tokens else config.budget_tokens
        self.budget_usd = config.budget_usd
        self.tokens_used = 0
        self.cost_usd = 0.0
        self.tokens_reserved = 0
        self.cost_reserved = 0.0
        self.tokens_unknown = 0
        self.cost_unknown = 0.0
        self.unknown_attempts = 0
        self.bound_violated = False
        self.cost_by_model: dict[str, float] = {}
        self.exhausted = False
        self.reason: str | None = None
        self._reservations: dict[str, tuple[int, float]] = {}
        self._reservation_seq = 0

    def can_spend(self, tokens: int, cost_usd: float) -> bool:
        if self.exhausted:
            return False
        if self.tokens_used + self.tokens_reserved + tokens > self.budget_tokens:
            if self.tokens_used + tokens > self.budget_tokens:
                self.exhausted = True
                self.reason = "token budget exhausted"
            return False
        if self.budget_usd > 0 and self.cost_usd + self.cost_reserved + cost_usd > self.budget_usd + 1e-12:
            if self.cost_usd + cost_usd > self.budget_usd + 1e-12:
                self.exhausted = True
                self.reason = "cost budget exhausted"
            return False
        return True

    def try_reserve(self, tokens: int, cost_usd: float) -> tuple[str | None, str]:
        """Reserve before dispatch. Contention is not exhaustion."""
        if self.exhausted:
            return None, "exhausted"
        used = self.tokens_used + self.tokens_unknown
        cost = self.cost_usd + self.cost_unknown
        token_room = self.budget_tokens - used
        cost_room = None if self.budget_usd <= 0 else self.budget_usd - cost
        if tokens > token_room or (cost_room is not None and cost_usd > cost_room + 1e-12):
            self.exhausted = True
            self.reason = "token budget exhausted" if tokens > token_room else "cost budget exhausted"
            return None, "exhausted"
        if (
            used + self.tokens_reserved + tokens > self.budget_tokens
            or (
                self.budget_usd > 0
                and cost + self.cost_reserved + cost_usd > self.budget_usd + 1e-12
            )
        ):
            return None, "contention"
        self._reservation_seq += 1
        reservation_id = f"r{self._reservation_seq}"
        self._reservations[reservation_id] = (tokens, cost_usd)
        self.tokens_reserved += tokens
        self.cost_reserved = round(self.cost_reserved + cost_usd, 8)
        return reservation_id, "reserved"

    def release(self, reservation_id: str | None) -> None:
        if not reservation_id:
            return
        held = self._reservations.pop(reservation_id, None)
        if held is None:
            return
        self.tokens_reserved = max(0, self.tokens_reserved - held[0])
        self.cost_reserved = round(max(0.0, self.cost_reserved - held[1]), 8)

    def commit(
        self,
        reservation_id: str | None,
        tokens: int,
        cost_usd: float,
        model: str | None = None,
    ) -> None:
        """Charge reported usage and drop the reservation. Usage is kept even if it exceeds the cap."""
        self.release(reservation_id)
        self.record(tokens, cost_usd, model)

    def allocate_unknown(self, reservation_id: str) -> None:
        tokens, cost = self._reservations[reservation_id]
        self.release(reservation_id)
        self.tokens_unknown += tokens
        self.cost_unknown = round(self.cost_unknown + cost, 8)
        self.unknown_attempts += 1

    def violate_bound(self) -> None:
        self.bound_violated = True
        self.exhausted = True
        self.reason = "provider violated verified attempt bound"

    def stop_admission(self, reason: str) -> None:
        """Close admission on an untrustworthy attempt without claiming a bound breach."""
        self.exhausted = True
        self.reason = self.reason or reason

    def record(self, tokens: int, cost_usd: float, model: str | None = None) -> None:
        self.tokens_used += tokens
        self.cost_usd = round(self.cost_usd + cost_usd, 8)
        if model:
            self.cost_by_model[model] = round(self.cost_by_model.get(model, 0.0) + cost_usd, 8)
        if self.tokens_used > self.budget_tokens:
            self.exhausted = True
            self.reason = self.reason or "token budget exhausted"
        if self.cost_usd > self.budget_usd and self.budget_usd > 0:
            self.exhausted = True
            self.reason = self.reason or "cost budget exhausted"

    def snapshot(self) -> BudgetSnapshot:
        return BudgetSnapshot(
            tokens_used=self.tokens_used,
            cost_usd=self.cost_usd,
            budget_tokens=self.budget_tokens,
            budget_usd=self.budget_usd,
            exhausted=self.exhausted,
            reason=self.reason,
            cost_by_model=dict(self.cost_by_model),
            tokens_reserved=self.tokens_reserved,
            cost_reserved=self.cost_reserved,
            strict_tokens=self.strict_tokens,
            tokens_unknown=self.tokens_unknown,
            cost_unknown=self.cost_unknown,
            unknown_attempts=self.unknown_attempts,
            bound_violated=self.bound_violated,
        )

    def checkpoint(self) -> dict[str, Any]:
        if self._reservations:
            raise ValueError("Cannot checkpoint a budget with open provider reservations")
        return {"usage": self.snapshot().model_dump(), "reservation_seq": self._reservation_seq}

    def restore(self, checkpoint: dict[str, Any]) -> None:
        usage = BudgetSnapshot.model_validate(checkpoint["usage"])
        if (self.budget_tokens, self.budget_usd, self.strict_tokens) != (
            usage.budget_tokens, usage.budget_usd, usage.strict_tokens,
        ) or usage.tokens_reserved or usage.cost_reserved:
            raise ValueError("Budget checkpoint differs from the resolved budget or has open reservations")
        self._reservation_seq = checkpoint["reservation_seq"]
        for field in (
            "tokens_used", "cost_usd", "tokens_unknown", "cost_unknown", "unknown_attempts",
            "bound_violated", "cost_by_model", "exhausted", "reason",
        ):
            setattr(self, field, getattr(usage, field))


def scheduled_team(config: RunConfig):
    """Yield each scheduled actor, assigned model and estimated activation count."""
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.models import assign_agent_models
    from swarm_lab.harness.team_speakers import main_participation

    plugin = get_teamwork_plugin(config.experiment)
    plan = main_participation(config, plugin.build_agents(config))
    assignments = assign_agent_models(config, list(plan))
    follow_up = getattr(plugin, "follow_up", None)
    extra = int(config.blog_rounds or follow_up.rounds or 0) if follow_up else 0
    mentor = getattr(plugin, "mentor", None)
    if mentor and config.mentor_enabled:
        extra += int(config.mentor_critique_rounds or mentor.critique_rounds or 0) * int(
            config.mentor_revision_rounds or mentor.revision_rounds or 0)
    for actor, assigned in assignments.items():
        if turns := len(plan[actor]) + extra:
            yield actor, assigned, turns


def estimate_cost(config: RunConfig, model: str) -> CostEstimate:
    if config.speak_policy == "all":
        speakers = config.n_agents
    elif config.speak_policy == "round_robin":
        speakers = 1
    else:
        speakers = max(1, round(config.n_agents * config.speak_fraction))
    calls = speakers * config.rounds
    from swarm_lab.experiments.registry import is_teamwork_experiment

    if is_teamwork_experiment(config.experiment):
        from swarm_lab.experiments.registry import get_teamwork_plugin
        mentor = getattr(get_teamwork_plugin(config.experiment), "mentor", None)
        mentor_calls = int(config.mentor_critique_rounds or mentor.critique_rounds or 0) if mentor and config.mentor_enabled else 0
        # Three calls per scheduled activation is a planning heuristic. Admission
        # uses the actual messages and requested output on every model attempt.
        calls = mentor_calls
        mentor_limit = max(config.max_tokens, 400)
        estimated_tokens = mentor_calls * (120 + mentor_limit)
        estimated_usd = token_cost(config.provider, mentor_calls * 120, mentor_calls * mentor_limit, model)
        for actor, assigned, turns in scheduled_team(config):
            count = min(3, config.context_policy.calls_per_turn or 3) * turns
            calls += count
            limit = config.reply_limit(actor)
            estimated_tokens += count * (120 + limit)
            backend = provider_for_model(assigned, config.provider)
            estimated_usd += token_cost(backend, count * 120, count * limit, assigned)
        estimated_usd = round(estimated_usd, 8)
    else:
        estimated_tokens = calls * (120 + config.max_tokens)
        estimated_usd = token_cost(config.provider, calls * 120, calls * config.max_tokens, model)
    return CostEstimate(
        estimated_calls=calls,
        estimated_tokens=estimated_tokens,
        estimated_usd=estimated_usd,
        provider=config.provider,
        model=model,
    )
