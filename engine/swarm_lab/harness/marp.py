from __future__ import annotations

import html
import re
from pathlib import Path

SLIDE_SPLIT = re.compile(r"\n---\n")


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


def _slide_html(slide: str) -> str:
    parts: list[str] = []
    in_list = False
    for raw in slide.splitlines():
        line = raw.strip()
        if not line:
            continue
        bullet = line.startswith("- ") or line.startswith("* ")
        if bullet:
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{html.escape(line[2:])}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        if line.startswith("# "):
            parts.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            parts.append(f"<h2>{html.escape(line[3:])}</h2>")
        else:
            parts.append(f"<p>{html.escape(line)}</p>")
    if in_list:
        parts.append("</ul>")
    return "\n".join(parts)


def render_html(markdown: str, title: str = "Capstone deck") -> str:
    slides = split_slides(markdown)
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
  <title>{html.escape(title)}</title>
  <style>
    body {{ margin: 0; font-family: Georgia, serif; background: #111; color: #f4f1ea; }}
    .slide {{ min-height: 100vh; padding: 3rem; box-sizing: border-box; border-bottom: 1px solid #333; }}
    .num {{ color: #9aa; font-size: 0.85rem; }}
    h1 {{ font-size: 2.4rem; margin: 0 0 1rem; }}
    h2 {{ font-size: 1.4rem; }}
    li, p {{ font-size: 1.2rem; line-height: 1.45; }}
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
