from __future__ import annotations

from typing import Any

from swarm_lab.config import Settings, get_settings
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.harness.observe import score_artifact, score_blog
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, ProviderName

MENTOR_SYSTEM = """You are a mentor, not a member of the team.
Review the shared artifact against its audience, factual standard, and quality bar.
Give hard feedback. Name what the finished artifact still fails to do. Do not assign team roles.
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
    deck_text = deck or ""
    lower = deck_text.lower()
    blog_text = (blog or "").lower()
    gaps: list[str] = []
    if _looks_like_view(deck_text):
        gaps.extend(_view_gaps(lower))
    else:
        gaps.extend(_deck_gaps(deck_text, lower))
    if blog and "handoff" not in blog_text:
        gaps.append("The blog does not say how handoffs were managed.")
    if blog and "emerg" not in blog_text:
        gaps.append("The blog does not say what emerged.")
    if not gaps:
        if critique_round == 1:
            gaps.append(
                "The artifact is present but thin. Make the audience implication and the evidence easier to inspect."
            )
        else:
            gaps.append(
                "Still too generic. Tighten claims, keep the source next to the implication, and cut leftover slogans."
            )
    header = (
        f"Mentor critique {critique_round}. I am not on the team. "
        "This is hard feedback on whether the finished artifact meets its audience, factual standard, and quality bar."
    )
    return header + " " + " ".join(gaps)


def mentor_messages(*, deck: str | None, blog: str | None, critique_round: int) -> list[ChatMessage]:
    from swarm_lab.harness.context import MENTOR_ARTIFACT_CHARS, MENTOR_BLOG_CHARS, bound_text

    artifact = bound_text(deck or "(no artifact)", MENTOR_ARTIFACT_CHARS, durable="shared artifact file")
    blog_text = bound_text(blog or "(no blog)", MENTOR_BLOG_CHARS, durable="shared/blog.md")
    return [
        ChatMessage(role="system", content=MENTOR_SYSTEM),
        ChatMessage(
            role="user",
            content=(
                f"Critique round {critique_round}.\n\n"
                f"Artifact:\n{artifact}\n\n"
                f"Blog:\n{blog_text}\n\n"
                "Judge the artifact against its audience, factual standard, quality bar, "
                "and what the finished work must do. Name gaps. Do not assign roles."
            ),
        ),
    ]


def _looks_like_view(deck: str) -> bool:
    lower = deck.lower()
    return "<canvas" in lower or "webgl" in lower or "three.js" in lower or "lunchbox" in lower


def _deck_gaps(deck: str, lower: str) -> list[str]:
    gaps: list[str] = []
    if "student" not in lower:
        gaps.append("A student cannot yet take an implication from this presentation.")
    if "researcher" not in lower:
        gaps.append("A researcher gets no methods or open question.")
    if "builder" not in lower:
        gaps.append("A builder gets no concrete product or tooling takeaway.")
    if "investor" not in lower:
        gaps.append("An investor gets no cost, market, or risk read.")
    if "2027" not in lower:
        gaps.append("The 2027 look-ahead is missing, so the factual standard is incomplete.")
    if "source" not in lower and "briefing" not in lower:
        gaps.append("Claims do not show where they come from.")
    if "```diagram" not in lower and "```schema" not in lower and "<svg" not in lower:
        gaps.append("A reader cannot see how the evidence reaches each audience. The presentation needs a visual explanation.")
    if "accent:" not in lower and "color:" not in lower and "background:" not in lower:
        gaps.append("The presentation does not yet read as a designed artifact.")
    slides = [chunk for chunk in deck.split("\n---\n") if chunk.strip()]
    if any(
        sum(1 for line in slide.splitlines() if line.strip().startswith(("- ", "* "))) > 3
        for slide in slides
    ):
        gaps.append("The presentation still dumps notes. A reader should leave with a few selected points.")
    return gaps


def _view_gaps(lower: str) -> list[str]:
    gaps: list[str] = []
    if "school" not in lower and "kid" not in lower and "child" not in lower:
        gaps.append("The design does not yet speak to a school child or a parent.")
    if "compartment" not in lower:
        gaps.append("A reviewer cannot see how food stays separate.")
    if "cm" not in lower and "mm" not in lower:
        gaps.append("The design has no checkable size.")
    if "webgl" not in lower and "<canvas" not in lower and "three" not in lower:
        gaps.append("The finished artifact needs a 3D or wireframe view a person can inspect.")
    return gaps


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
        "design": quality.get("design"),
        "diagram": quality.get("diagram"),
        "hierarchy": quality.get("hierarchy"),
        "color": quality.get("color"),
        "curated": quality.get("curated"),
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
    for key in ("structure", "clarity", "slide_count", "design", "diagram", "hierarchy", "color", "curated"):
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
        agent_id = str(payload.get("agent_id") or payload.get("sender") or "")
        if agent_id and agent_id not in seen and agent_id != "mentor":
            seen.append(agent_id)
    return seen
