"""Deterministic structural check for a capstone deck.

This is not a quality score. It accepts ordinary Marp markdown with a marp
directive in YAML front matter or in an HTML comment, plus more than one real
slide body, and it rejects empty, placeholder, comments-only, and
one-character files. One canonical path, version, and digest is selected for
the gate, mentor, render, and replay.
"""

from __future__ import annotations

import re
from hashlib import sha256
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
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_MARP_DIRECTIVE = re.compile(r"(?im)^marp\s*:")
_RECORDED = {"observe", "trace"}


def validate_deck_markdown(text: str | None, *, path: str | None = None) -> dict[str, Any]:
    """Return structural validity and a stable rejection reason."""
    raw = "" if text is None else str(text)
    if not raw.strip():
        return _reject("empty", path, "The draft is empty or only whitespace.")
    visible = _visible(raw)
    source = raw.lstrip("\ufeff")
    match = _FRONT.match(source)
    has_marp = _has_marp_directive(source, match)
    slide_source = source[match.end() :] if match is not None else source
    real: list[str] = []
    if has_marp:
        bodies = [part.strip() for part in _SLIDE_BREAK.split(slide_source)]
        real = [body for body in bodies if _real_slide(body)]
        if len(real) < 2:
            if not real and visible.casefold() in PLACEHOLDERS:
                return _reject("placeholder", path, "The draft is only a placeholder.")
            return _reject(
                "too_few_slides",
                path,
                "The draft needs at least two real slide bodies separated by ---.",
            )
    if len(visible) <= 1:
        return _reject("placeholder", path, "The draft has no real slide text.")
    if visible.casefold() in PLACEHOLDERS:
        return _reject("placeholder", path, "The draft is only a placeholder.")
    if not has_marp:
        return _reject("not_marp", path, "The draft is not normal Marp markdown with a marp directive.")
    return {
        "ok": True,
        "reason": None,
        "detail": "The draft is Marp markdown with multiple real slide bodies.",
        "path": path,
        "slide_bodies": len(real),
    }


def select_canonical_artifact(space: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Pick one required file: the first structurally valid alias, else the first present."""
    present: list[dict[str, Any]] = []
    for name in names:
        row = _read_identity(space, name)
        if row is None:
            continue
        present.append(row)
        if row["structure"]["ok"]:
            return row
    if present:
        return present[0]
    missing = _reject("missing", None, "No required draft file is present.")
    return {
        "path": None,
        "text": None,
        "version": 0,
        "sha256": None,
        "write_id": None,
        "bytes_match_ledger": False,
        "author": None,
        "authored": False,
        "structure": missing,
    }


def validate_shared_deck(space: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Accept the canonical required file only when it is structurally valid."""
    selected = select_canonical_artifact(space, names)
    report = dict(selected["structure"])
    report["path"] = selected.get("path")
    report["version"] = selected.get("version") or 0
    report["sha256"] = selected.get("sha256")
    report["write_id"] = selected.get("write_id")
    return report


def artifact_observation(space: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Separate structure, render, currency, authorship, and identity from quality."""
    selected = select_canonical_artifact(space, names)
    source = selected.get("text")
    rendered_text = None
    try:
        rendered_text = space.shared.read("deck.html", limit=0)
    except (FileNotFoundError, KeyError, OSError, ValueError):
        rendered_text = None
    current = False
    if source and rendered_text:
        from swarm_lab.harness.marp import render_html

        current = rendered_text == render_html(source)
    identity = {
        "path": selected.get("path"),
        "version": selected.get("version") or 0,
        "sha256": selected.get("sha256"),
        "write_id": selected.get("write_id"),
        "bytes_match_ledger": bool(selected.get("bytes_match_ledger")),
    }
    return {
        "artifact_structure": selected["structure"] | {
            "path": selected.get("path"),
            "version": identity["version"],
            "sha256": identity["sha256"],
            "write_id": identity["write_id"],
        },
        "artifact_identity": identity,
        "artifact_markdown": source,
        "artifact_rendered": bool(rendered_text and str(rendered_text).strip()),
        "artifact_current": current,
        "artifact_authored": bool(selected.get("authored")),
        "artifact_author": selected.get("author"),
        "artifact_revision": identity["version"] > 1,
    }


def identity_changed(finalized: dict[str, Any] | None, current: dict[str, Any] | None) -> bool:
    left = (finalized or {}).get("artifact_identity") or {}
    right = (current or {}).get("artifact_identity") or {}
    if not left and not right:
        return False
    return (left.get("path"), left.get("sha256"), left.get("version")) != (
        right.get("path"),
        right.get("sha256"),
        right.get("version"),
    )


def _read_identity(space: Any, name: str) -> dict[str, Any] | None:
    try:
        text, provenance = space.shared.read_version(name)
    except (FileNotFoundError, KeyError, OSError, ValueError, UnicodeError):
        try:
            text = space.shared.read(name, limit=0)
        except (FileNotFoundError, KeyError, OSError, ValueError):
            return None
        provenance = {"sha256": sha256(str(text).encode("utf-8")).hexdigest()}
    last = {}
    try:
        last = space.shared.last_write(name) or {}
    except (FileNotFoundError, KeyError, OSError, ValueError, AttributeError):
        last = {}
    digest = provenance.get("sha256") or sha256(str(text).encode("utf-8")).hexdigest()
    match = bool(last.get("sha256") and last.get("sha256") == digest)
    author = str(last.get("agent_id") or "") or None
    return {
        "path": name,
        "text": text,
        "version": int(space.shared.version(name) or 0),
        "sha256": digest,
        "write_id": provenance.get("write_id") if match else None,
        "bytes_match_ledger": match,
        "author": author,
        "authored": bool(match and author and author not in _RECORDED),
        "structure": validate_deck_markdown(text, path=name),
    }


def _has_marp_directive(source: str, front: re.Match[str] | None) -> bool:
    """Accept a marp directive in YAML front matter or in an HTML comment."""
    if front is not None and _MARP_DIRECTIVE.search(front.group(1)):
        return True
    for comment in _COMMENT.findall(source):
        inner = comment[4:-3].strip()
        if _MARP_DIRECTIVE.search(inner):
            return True
    return False


def _real_slide(body: str) -> bool:
    visible = _visible(body)
    if len(visible) <= 1:
        return False
    return visible.casefold() not in PLACEHOLDERS


def _visible(text: str) -> str:
    cleaned = _COMMENT.sub(" ", text)
    cleaned = _MARKUP.sub(" ", cleaned)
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
