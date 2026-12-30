from __future__ import annotations

import html
import re
from pathlib import Path

SLIDE_SPLIT = re.compile(r"\n---\n")
_SOURCE_LINK = re.compile(r"\[([^\[\]\n]+)\]\((https?://[^\s)<>]+)\)", re.IGNORECASE)


def is_marp_markdown(text: str) -> bool:
    head = text.lstrip()[:400].lower()
    return "marp:" in head or text.count("\n---\n") >= 2


def split_slides(markdown: str) -> list[str]:
    body = markdown
    if body.lstrip().startswith("---"):
        parts = body.split("---", 2)
        if len(parts) == 3:
            body = parts[2]
    slides = [chunk.strip() for chunk in SLIDE_SPLIT.split(body) if chunk.strip()]
    return slides or [markdown.strip()]


def source_links(markdown: str) -> set[str]:
    """Extract HTTP links in the slide bodies, excluding comments and front matter."""
    return markdown_links("\n".join(split_slides(markdown)))


def markdown_links(markdown: str) -> set[str]:
    """Extract inline links from visible Markdown."""
    visible = re.sub(r"<!--.*?-->", "", markdown, flags=re.S)
    return {url for _, url in _SOURCE_LINK.findall(visible)}


def _theme(markdown: str) -> dict[str, str]:
    def read(name: str, fallback: str) -> str:
        match = re.search(rf"^{name}:\s*\"?(#[0-9a-fA-F]{{6}})\"?", markdown, re.M)
        return match.group(1) if match else fallback

    return {
        "ink": read("color", "#1c1915"),
        "paper": read("background", "#f6f1e7"),
        "accent": read("accent", "#1f4e79"),
    }


def _diagram_html(text: str) -> str:
    rows = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        nodes = [node.strip() for node in re.split(r"\s*->\s*|\s*\|\s*", line) if node.strip()]
        arrows = "->" in line
        bits = []
        for index, node in enumerate(nodes):
            bits.append(f'<span class="node">{html.escape(node)}</span>')
            if arrows and index < len(nodes) - 1:
                bits.append('<span class="arrow">→</span>')
        rows.append(f'<div class="schema">{"".join(bits)}</div>')
    return f'<div class="diagram">{"".join(rows)}</div>'


def _inline_html(text: str) -> str:
    parts = []
    previous = 0
    for match in _SOURCE_LINK.finditer(text):
        parts.append(html.escape(text[previous:match.start()]))
        label, url = match.groups()
        parts.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>')
        previous = match.end()
    parts.append(html.escape(text[previous:]))
    return "".join(parts)


def _slide_html(slide: str) -> str:
    parts: list[str] = []
    diagram: list[str] | None = None
    for raw in slide.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.lower().startswith("<!-- kicker:"):
            label = line.split(":", 1)[1].replace("-->", "").strip()
            parts.append(f'<p class="kicker">{html.escape(label)}</p>')
            continue
        if line.startswith("```diagram") or line.startswith("```schema") or line.startswith(":::diagram"):
            diagram = []
            continue
        if diagram is not None and (line.startswith("```") or line.startswith(":::")):
            parts.append(_diagram_html("\n".join(diagram)))
            diagram = None
            continue
        if diagram is not None:
            diagram.append(line)
            continue
        if line.startswith("# "):
            parts.append(f"<h1>{_inline_html(line[2:])}</h1>")
        elif line.startswith("## "):
            parts.append(f"<h2>{_inline_html(line[3:])}</h2>")
        elif line.startswith("- ") or line.startswith("* "):
            parts.append(f'<p class="point">{_inline_html(line[2:])}</p>')
        else:
            parts.append(f'<p class="lead">{_inline_html(line)}</p>')
    if diagram:
        parts.append(_diagram_html("\n".join(diagram)))
    return "\n".join(parts)


def render_html(markdown: str, title: str = "Capstone deck") -> str:
    slides = split_slides(markdown)
    theme = _theme(markdown)
    sections = []
    for index, slide in enumerate(slides, start=1):
        sections.append(
            f'<section class="slide"><p class="num">{index} / {len(slides)}</p>'
            f"{_slide_html(slide)}</section>"
        )
    joined = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{html.escape(title)}</title>
  <style>
    body {{ margin: 0; font-family: Georgia, serif; background: {theme["paper"]}; color: {theme["ink"]}; }}
    .slide {{ min-height: 100vh; padding: clamp(1rem, 6vw, 3rem); box-sizing: border-box; border-bottom: 1px solid {theme["accent"]}; overflow-wrap: anywhere; }}
    .num, .kicker {{ color: {theme["accent"]}; font-size: 0.85rem; letter-spacing: 0.14em; text-transform: uppercase; }}
    h1 {{ font-size: clamp(1.65rem, 5vw, 2.4rem); margin: 0.4rem 0 1rem; line-height: 1.12; }}
    h2 {{ font-size: 1rem; letter-spacing: 0.08em; text-transform: uppercase; color: {theme["accent"]}; }}
    .lead, .point {{ font-size: 1.15rem; line-height: 1.45; max-width: 42rem; }}
    .point {{ border-left: 2px solid {theme["accent"]}; padding-left: 0.8rem; }}
    .diagram {{ margin-top: 1rem; }}
    .schema {{ display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; margin: 0.4rem 0; }}
    .node {{ border: 1px solid {theme["accent"]}; padding: 0.35rem 0.6rem; }}
    .arrow {{ color: {theme["accent"]}; }}
    a {{ color: {theme["accent"]}; text-underline-offset: .16em; }}
  </style>
</head>
<body>
{joined}
</body>
</html>
"""


def render_deck(workspace_root: Path, markdown_path: Path) -> dict[str, str]:
    markdown = markdown_path.read_text(encoding="utf-8")
    html_path = workspace_root / "deck.html"
    html_path.write_text(render_html(markdown), encoding="utf-8")
    slides = split_slides(markdown)
    return {
        "markdown_path": markdown_path.name,
        "html_path": html_path.name,
        "slide_count": str(len(slides)),
        "marp": "yes" if is_marp_markdown(markdown) else "partial",
    }
