"""Deterministic structural check for a capstone deck.

This is not a quality score. It accepts ordinary Marp markdown with more than
one real slide body, and it rejects empty, placeholder, and one-character files.
"""

from __future__ import annotations

import re
from typing import Any

PLACEHOLDERS = {
    "draft",
    "todo",
    "tbd",
    "placeholder",
    "xxx",
    "n/a",
    "na",
    "none",
    "slide",
    "slides",
    "presentation",
    "deck",
}

_FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
_SLIDE_BREAK = re.compile(r"(?m)^---\s*$")
_MARKUP = re.compile(r"[#>*_`~\-]+")


def validate_deck_markdown(text: str | None, *, path: str | None = None) -> dict[str, Any]:
    """Return structural validity and a stable rejection reason."""
    raw = "" if text is None else str(text)
    if not raw.strip():
        return _reject("empty", path, "The draft is empty or only whitespace.")
    visible = _visible(raw)
    if len(visible) <= 1:
        return _reject("placeholder", path, "The draft has no real slide text.")
    if visible.casefold() in PLACEHOLDERS:
        return _reject("placeholder", path, "The draft is only a placeholder.")

    match = _FRONT.match(raw.lstrip("\ufeff"))
    if match is None or not re.search(r"(?im)^marp\s*:", match.group(1)):
        return _reject("not_marp", path, "The draft is not normal Marp markdown with a marp directive.")

    bodies = [part.strip() for part in _SLIDE_BREAK.split(raw.lstrip("\ufeff")[match.end() :])]
    real = [body for body in bodies if _real_slide(body)]
    if len(real) < 2:
        return _reject(
            "too_few_slides",
            path,
            "The draft needs at least two real slide bodies separated by ---.",
        )
    return {
        "ok": True,
        "reason": None,
        "detail": "The draft is Marp markdown with multiple real slide bodies.",
        "path": path,
        "slide_bodies": len(real),
    }


def validate_shared_deck(space: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Accept the first required name that is a structurally valid deck."""
    saw_file = False
    last = _reject("missing", None, "No required draft file is present.")
    for name in names:
        try:
            text = space.shared.read(name, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            continue
        saw_file = True
        report = validate_deck_markdown(text, path=name)
        if report["ok"]:
            return report
        last = report
    if not saw_file:
        return _reject("missing", None, "No required draft file is present.")
    return last


def artifact_observation(space: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Separate structure, render, currency, and authorship from quality."""
    structure = validate_shared_deck(space, names)
    source_path = structure.get("path")
    source = None
    if source_path:
        try:
            source = space.shared.read(source_path, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            source = None
    rendered_text = None
    try:
        rendered_text = space.shared.read("deck.html", limit=0)
    except (FileNotFoundError, KeyError, OSError, ValueError):
        rendered_text = None
    current = False
    if source and rendered_text:
        from swarm_lab.harness.marp import render_html

        current = rendered_text == render_html(source)
    author = None
    if source_path:
        author = space.shared.last_author(source_path) or None
    authored = bool(author) and author not in {"observe", "trace"}
    return {
        "artifact_structure": structure,
        "artifact_rendered": bool(rendered_text and str(rendered_text).strip()),
        "artifact_current": current,
        "artifact_authored": authored,
        "artifact_author": author,
    }


def _real_slide(body: str) -> bool:
    visible = _visible(body)
    if len(visible) <= 1:
        return False
    return visible.casefold() not in PLACEHOLDERS


def _visible(text: str) -> str:
    cleaned = _MARKUP.sub(" ", text)
    cleaned = re.sub(r"(?im)^marp\s*:.*$", " ", cleaned)
    cleaned = re.sub(r"(?im)^(?:title|theme|color|background|accent|paginate)\s*:.*$", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _reject(reason: str, path: str | None, detail: str) -> dict[str, Any]:
    return {
        "ok": False,
        "reason": reason,
        "detail": detail,
        "path": path,
        "slide_bodies": 0,
    }
