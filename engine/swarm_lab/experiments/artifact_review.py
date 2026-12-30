"""Draft checks that report observable evidence and revision targets."""

from __future__ import annotations

import re
from html import unescape
from collections.abc import Callable
from typing import TypedDict

from swarm_lab.experiments.lunchbox.packout import assess_packout, declared_envelope_mm
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.marp import source_links, split_slides
from swarm_lab.harness.workspace import Workspace

REVIEW_ARTIFACT = "review_artifact"
_FORECAST = re.compile(r"\b(scenarios?|forecasts?|outlook|watch)\b", re.I)
_MEASUREMENT = re.compile(r"\b(signals?|thresholds?|triggers?|falsif\w*|measur\w*)\b", re.I)
_METHOD = re.compile(r"\b(methods?|baselines?|ablations?|evaluation|control groups?)\b", re.I)
_LIMITATION = re.compile(r"\b(limitations?|failure modes?|confounds?|caveats?)\b", re.I)
_TEST_CRITERION = re.compile(r"\b(pass(?:es)? if|success(?: criterion)?|accept(?:able)? if|fail(?:s)? if)\b", re.I)


class DraftCheck(TypedDict):
    label: str
    met: bool
    detail: str


def review_tool(review: Callable[[Workspace], list[DraftCheck]]) -> ToolSpec:
    def inspect(*, workspace: Workspace, **_kwargs):
        return {"checks": review(workspace)}

    return ToolSpec(
        REVIEW_ARTIFACT, inspect, "either",
        "Check the draft for concrete revision targets. Set scope to shared for the published result.",
        effect="local_read", version="2",
    )


def deck_checks(markdown: str | None) -> list[DraftCheck]:
    raw = re.sub(r"<!--\s*kicker:\s*([^\n]*?)\s*-->", r"\1", markdown or "", flags=re.I)
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    slides = split_slides(raw) if raw.strip() else []
    evidence = [(index, slide) for index, slide in enumerate(slides, 1) if "2026" in slide and "2027" not in slide]
    slide_sources = [(index, source_links(slide)) for index, slide in evidence]
    evidence_links = set().union(*(links for _, links in slide_sources))
    unlinked = [index for index, links in slide_sources if not links]
    forecast = any(
        "2027" in slide and _FORECAST.search(slide) and _MEASUREMENT.search(slide)
        for slide in slides
    )
    methods_and_limits = any(_METHOD.search(slide) and _LIMITATION.search(slide) for slide in slides)
    dense = [index for index, slide in enumerate(slides, 1) if len(slide.split()) > 110]
    evidence_detail = f"{len(evidence_links)} distinct links on 2026-only slides."
    if unlinked:
        evidence_detail += f" Add claim-level links on slides {', '.join(map(str, unlinked))}."
    return [
        {"label": "Source links", "met": len(evidence_links) >= 2 and not unlinked,
         "detail": f"{evidence_detail} Link observed claims to at least two primary sources."},
        {"label": "2027 forecast framing", "met": forecast,
         "detail": "Pair a labeled 2027 scenario with a measurable signal that would change the outlook."},
        {"label": "Research methods and limits", "met": methods_and_limits,
         "detail": "Put the method or baseline and its specific limitation together on a slide."},
        {"label": "Slide text density", "met": bool(slides) and not dense,
         "detail": f"Split slides over 110 words: {', '.join(map(str, dense))}." if dense else "Keep each slide focused on one takeaway."},
    ]


def lunchbox_checks(workspace: Workspace, *, packout: dict | None = None) -> list[DraftCheck]:
    note = workspace.artifact(("design.md",)) or ""
    view = workspace.artifact(("lunchbox.html", "view.html")) or ""
    markup = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1\s*>", "", view, flags=re.S | re.I)
    visible = " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())
    envelope = declared_envelope_mm(note)
    tray_plan = bool(re.search(r"\b(top view|plan view|tray plan|tray layout)\b", visible, re.I))
    closure = re.search(r"\b(latch|hinge|clip)\b", note, re.I)
    cleaning = re.search(r"\b(remov\w*|lift\w*|detach\w*)\b[^\n.]{0,35}\b(tray|gasket|seal)\b", note, re.I)
    tests = re.search(r"^#{1,6}\s+(?:prototype checks|validation(?: plan)?|testing)\s*\n(.+?)(?=^#{1,6}\s|\Z)", note, re.I | re.M | re.S)
    checks = [line for line in tests.group(1).lower().splitlines() if _TEST_CRITERION.search(line)] if tests else []
    checked_tasks = [term for term in ("open", "clean", "carry") if any(term in line for line in checks)]
    if packout is None:
        packout = assess_packout(note)
    fit_detail = " ".join(packout["issues"])
    if packout["state"] == "evaluated":
        fits = sum(item["fits"] for item in packout["items"])
        fit_detail = f"{fits} of {len(packout['items'])} items meet the {packout['clearance_mm']} mm clearance target. {fit_detail}".rstrip()
    return [
        {"label": "Dimensioned form", "met": bool(envelope) and envelope == declared_envelope_mm(visible),
         "detail": "Show matching width × depth × height targets with units in the note and the view."},
        {"label": "Tray plan", "met": tray_plan,
         "detail": "Show the interior compartment layout from above, with a caption reviewers can find."},
        {"label": "Opening and cleaning details", "met": bool(closure and cleaning),
         "detail": "Describe the closure and name the tray or seal parts a parent can detach for cleaning."},
        {"label": "Prototype checks", "met": len(checked_tasks) == 3,
         "detail": "Give opening, cleaning and carrying tests their own pass criteria. Keep unrun checks labeled as planned."},
        {"label": "Packout fit", "met": bool(packout.get("passed")), "detail": fit_detail},
    ]

