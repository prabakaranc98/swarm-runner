from __future__ import annotations

from typing import Any

from swarm_lab.config import Settings, get_settings
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.harness.observe import score_artifact, score_blog
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, ProviderName

MENTOR_SYSTEM = """You are a mentor, not a member of the team.
Review the deck and the blog for students, researchers, builders, and investors.
Give hard feedback. Name gaps in ideas, design, and quality. Do not assign team roles.
Do not rewrite the work yourself. Say what must change."""


def choose_mentor_backend(
    registry: ProviderRegistry,
    *,
    run_provider: ProviderName,
    run_model: str | None,
    settings: Settings | None = None,
) -> tuple[ProviderName, str | None, str]:
    """Pick a mentor provider and model.

    Prefer a stronger mentor model when that provider is available.
    Otherwise use the same provider as the run. Mock stays mock.
    Mistral is never required.
    """
    settings = settings or get_settings()
    if run_provider == "mock" or registry.mock_mode():
        return "mock", "mock-mentor", "mock"
    openai_ok = registry._providers["openai"].available()
    mistral_ok = registry._providers["mistral"].available()
    if openai_ok and (settings.openai_mentor_model or "").strip():
        return "openai", settings.openai_mentor_model.strip(), "stronger"
    if mistral_ok and (settings.mistral_mentor_model or "").strip():
        return "mistral", settings.mistral_mentor_model.strip(), "stronger"
    if run_provider == "openai" and openai_ok:
        return "openai", run_model or settings.openai_model, "same"
    if run_provider == "mistral" and mistral_ok:
        return "mistral", run_model or settings.mistral_model, "same"
    if openai_ok:
        return "openai", run_model or settings.openai_model, "same"
    if mistral_ok:
        return "mistral", run_model or settings.mistral_model, "same"
    return "mock", "mock-mentor", "mock"


def mock_critique(*, critique_round: int, deck: str | None, blog: str | None) -> str:
    deck_text = (deck or "").lower()
    blog_text = (blog or "").lower()
    gaps: list[str] = []
    if "student" not in deck_text:
        gaps.append("The deck never talks to students.")
    if "researcher" not in deck_text:
        gaps.append("Researchers get no methods or open questions.")
    if "builder" not in deck_text:
        gaps.append("Builders get no concrete product or tooling takeaway.")
    if "investor" not in deck_text:
        gaps.append("Investors get no cost, market, or risk read.")
    if "2027" not in deck_text:
        gaps.append("The 2027 look-ahead is missing.")
    if blog and "handoff" not in blog_text:
        gaps.append("The blog does not say how handoffs were managed.")
    if blog and "emerg" not in blog_text:
        gaps.append("The blog does not say what emerged.")
    if not gaps:
        if critique_round == 1:
            gaps.append(
                "The audience slides are present but thin. Give each reader one concrete 2026 fact and one 2027 watch item."
            )
        else:
            gaps.append(
                "Still too generic. Tighten claims, keep sources next to the audience notes, and cut leftover slogans."
            )
    header = (
        f"Mentor critique {critique_round}. I am not on the team. "
        "This is hard feedback on the deck and the blog."
    )
    return header + " " + " ".join(gaps)


def mentor_messages(*, deck: str | None, blog: str | None, critique_round: int) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=MENTOR_SYSTEM),
        ChatMessage(
            role="user",
            content=(
                f"Critique round {critique_round}.\n\n"
                f"Deck:\n{deck or '(no deck)'}\n\n"
                f"Blog:\n{blog or '(no blog)'}\n\n"
                "Give hard feedback on ideas, design, and quality."
            ),
        ),
    ]


def snapshot_work(
    *,
    spec: ObservationSpec,
    deck: str | None,
    blog: str | None,
    agent_ids: list[str],
    revisions: list[dict[str, Any]],
    traces: list[Any],
    messages: list[Any],
) -> dict[str, Any]:
    quality = score_artifact(spec, deck, revisions, traces, messages)
    blog_quality = score_blog(blog, agent_ids)
    ideas = {
        term: bool(quality.get("coverage", {}).get(term))
        for term in spec.coverage_terms
    }
    design = {
        "structure": quality.get("structure"),
        "clarity": quality.get("clarity"),
        "slide_count": quality.get("slide_count") or 0,
        "reviewed": quality.get("reviewed"),
        "revised": quality.get("revised"),
    }
    return {
        "quality_score": quality.get("score") or 0.0,
        "ideas": ideas,
        "design": design,
        "blog_produced": blog_quality.get("produced"),
        "deck_excerpt": (deck or "")[:400],
        "blog_excerpt": (blog or "")[:400],
    }


def diff_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    idea_changes = []
    before_ideas = before.get("ideas") or {}
    after_ideas = after.get("ideas") or {}
    for term in sorted(set(before_ideas) | set(after_ideas)):
        if bool(before_ideas.get(term)) != bool(after_ideas.get(term)):
            idea_changes.append(
                f"{term}: {'added' if after_ideas.get(term) else 'lost'}"
            )
    design_changes = []
    before_design = before.get("design") or {}
    after_design = after.get("design") or {}
    for key in ("structure", "clarity", "slide_count"):
        if before_design.get(key) != after_design.get(key):
            design_changes.append(
                f"{key}: {before_design.get(key)} -> {after_design.get(key)}"
            )
    quality_delta = round(
        float(after.get("quality_score") or 0.0) - float(before.get("quality_score") or 0.0),
        3,
    )
    return {
        "ideas": idea_changes or ["No coverage term changed."],
        "design": design_changes or ["Design scores stayed the same."],
        "quality": {
            "before": before.get("quality_score"),
            "after": after.get("quality_score"),
            "delta": quality_delta,
        },
        "deck_changed": before.get("deck_excerpt") != after.get("deck_excerpt"),
        "blog_changed": before.get("blog_excerpt") != after.get("blog_excerpt"),
    }


def responders_since(traces: list[Any], *, start_seq: int) -> list[str]:
    seen: list[str] = []
    for entry in traces:
        if getattr(entry, "seq", 0) < start_seq:
            continue
        payload = entry.payload if hasattr(entry, "payload") else {}
        agent_id = str(
            payload.get("agent_id")
            or payload.get("sender")
            or payload.get("from_agent")
            or payload.get("caller")
            or ""
        )
        if agent_id and agent_id != "mentor" and agent_id not in seen:
            seen.append(agent_id)
    return seen
