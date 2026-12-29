from __future__ import annotations

from swarm_lab.harness.types import BudgetSnapshot, CostEstimate, RunConfig
from swarm_lab.schemas import ProviderName

# Estimate-only rates used for budget caps, not invoices.
# Units are USD per token.
RATE_CARD: dict[ProviderName, tuple[float, float]] = {
    "mock": (0.0, 0.0),
    "openai": (0.15 / 1_000_000, 0.60 / 1_000_000),
    "mistral": (0.10 / 1_000_000, 0.30 / 1_000_000),
}


def token_cost(provider: ProviderName, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = RATE_CARD[provider]
    return round(input_tokens * in_rate + output_tokens * out_rate, 8)


class Budget:
    def __init__(self, config: RunConfig) -> None:
        self.budget_tokens = config.budget_tokens
        self.budget_usd = config.budget_usd
        self.tokens_used = 0
        self.cost_usd = 0.0
        self.exhausted = False
        self.reason: str | None = None

    def can_spend(self, tokens: int, cost_usd: float) -> bool:
        if self.exhausted:
            return False
        if self.tokens_used + tokens > self.budget_tokens:
            self.exhausted = True
            self.reason = "token budget exhausted"
            return False
        if self.cost_usd + cost_usd > self.budget_usd + 1e-12:
            self.exhausted = True
            self.reason = "cost budget exhausted"
            return False
        return True

    def record(self, tokens: int, cost_usd: float) -> None:
        self.tokens_used += tokens
        self.cost_usd = round(self.cost_usd + cost_usd, 8)
        if self.tokens_used >= self.budget_tokens:
            self.exhausted = True
            self.reason = self.reason or "token budget exhausted"
        if self.cost_usd >= self.budget_usd and self.budget_usd > 0:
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
        )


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

        extra = 0
        follow_up = getattr(get_teamwork_plugin(config.experiment), "follow_up", None)
        if follow_up is not None:
            extra = int(getattr(follow_up, "rounds", 0) or 0)
        mentor = getattr(get_teamwork_plugin(config.experiment), "mentor", None)
        mentor_calls = 0
        if mentor is not None:
            critiques = int(getattr(mentor, "critique_rounds", 0) or 0)
            revisions = int(getattr(mentor, "revision_rounds", 0) or 0)
            extra += critiques * revisions
            mentor_calls = critiques
        calls = config.n_agents * (config.rounds + extra) * 3 + mentor_calls
    tokens_per_call = 120 + config.max_tokens
    estimated_tokens = calls * tokens_per_call
    estimated_usd = token_cost(config.provider, calls * 120, calls * config.max_tokens)
    return CostEstimate(
        estimated_calls=calls,
        estimated_tokens=estimated_tokens,
        estimated_usd=estimated_usd,
        provider=config.provider,
        model=model,
    )
