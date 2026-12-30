"""Prepare a read-only presentation from the recorded slide source."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any

from markdown_it import MarkdownIt

from swarm_lab.harness.marp import _diagram_html

_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
_BREAK = re.compile(r"^ {0,3}---[ \t]*$")
_OPEN_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)$")
_KICKER = re.compile(r"^\s*<!--\s*kicker:\s*(.*?)\s*-->\s*$", re.I)
_COMMENT = re.compile(r"<!--.*?-->|<!--.*\Z", re.S)
_CONSTRAINT = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"

_STYLE = """
* { box-sizing: border-box }
body { margin: 0; background: var(--paper); color: var(--ink); font: 1rem/1.62 system-ui,sans-serif }
.slide { min-height: 100vh; border-top: .38rem solid var(--accent); padding: clamp(1.4rem, 5vw, 4rem); }
.slide-body { max-width: 63rem; margin-inline: auto; overflow-wrap: anywhere }
.kicker { color: var(--accent); font-size: .8rem; font-weight: 750; letter-spacing: .09em; text-transform: uppercase; margin: 0 0 .5rem }
h1, h2, h3 { margin: 0 0 .7em; line-height: 1.18; }
h1 { font: 650 clamp(1.85rem, 6vw, 3.8rem)/1.04 Georgia,serif; letter-spacing: -.035em; max-width: 24ch; }
h2 { font-size: clamp(1.2rem, 3vw, 1.75rem); }
h3 { font-size: 1.12rem; }
h1 + p { font-size: clamp(1.05rem, 2.2vw, 1.3rem); max-width: 58ch }
p { max-width: 72ch; margin: 0 0 .9em }
ul, ol { padding-inline-start: 1.4em; margin: 0 0 1em }
li + li { margin-top: .4em }
li::marker { color: var(--accent) }
a { color: var(--accent); text-underline-offset: .18em; overflow-wrap: anywhere }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px }
blockquote { margin: 1em 0; border-inline-start: .25rem solid var(--accent); padding: .65em 1em; background: color-mix(in srgb, var(--accent) 8%, var(--paper)) }
blockquote p:last-child { margin-bottom: 0 }
pre { margin: 1em 0; padding: .85em; border-radius: .4rem; background: color-mix(in srgb, var(--ink) 7%, var(--paper)); white-space: pre-wrap; overflow-wrap: anywhere }
code { font: .9em/1.4 ui-monospace,monospace; }
td, th { padding: .55em .7em; text-align: start; border-bottom: 1px solid color-mix(in srgb, var(--ink) 25%, var(--paper)); vertical-align: top }
th { border-bottom-color: var(--accent); }
table { border-collapse: collapse; max-width: 100%; margin: 1em 0; font-size: .93rem; }
.table-scroll { max-width: 100%; overflow-x: auto }
.diagram { margin: 1em 0; border: 1px solid color-mix(in srgb, var(--ink) 25%, var(--paper)); border-radius: .55rem; padding: .85em }
.schema { display: flex; flex-wrap: wrap; gap: .45em; align-items: center; }
.schema + .schema { margin-top: .45em }
.node { padding: .25em .55em; border: 1px solid var(--accent); border-radius: .3em }
.arrow { color: var(--accent) }
.contents { max-width: 63rem; margin: auto; padding: clamp(1.4rem, 5vw, 4rem) }
.contents ol { margin: 1em 0 0 }
@media print {
  @page { size: landscape; margin: 0; }
  .contents { display: none }
  .slide { min-height: auto; break-after: page; print-color-adjust: exact }
  .slide:last-child { break-after: auto }
}
"""


def _source_slides(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    source = markdown.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    match = _FRONT.match(source)
    front, body = (match[1], source[match.end():]) if match else ("", source)
    slides: list[tuple[str, str]] = []
    lines: list[str] = []
    fence = ""
    comment = False
    kicker = ""
    for line in body.splitlines():
        if fence:
            closing = line.strip()
            if closing.startswith(fence) and not closing.strip(fence[0]):
                if fence == ":::":
                    line = "\x60\x60\x60"
                fence = ""
            lines.append(line)
            continue
        if comment:
            _, end, line = line.partition("-->")
            if not end:
                continue
            comment = False
        if label := _KICKER.fullmatch(line):
            kicker = kicker or label[1]
        elif opening := _OPEN_FENCE.match(line):
            fence = opening[1]
            lines.append(line)
        elif line.strip() == ":::diagram":
            fence = ":::"
            lines.append("\x60\x60\x60diagram")
        elif _BREAK.fullmatch(line):
            if slide := "\n".join(lines).strip():
                slides.append((kicker, slide))
            lines = []
            kicker = ""
        else:
            comment = line.count("<!--") > line.count("-->")
            lines.append(_COMMENT.sub("", line))
    if slide := "\n".join(lines).strip():
        slides.append((kicker, slide))
    return front, slides


def _front_value(front: str, name: str) -> str | None:
    field = re.search(rf"^{name}:[ \t]*(.+)$", front, re.M)
    return field[1].strip().strip("\"'") if field else None


def _colors(front: str) -> str:
    def color(name: str, default: str) -> str:
        value = _front_value(front, name)
        return value if value and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else default

    def luminance(value: str) -> float:
        channels = [int(value[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in channels]
        return sum(value * weight for value, weight in zip(linear, (.2126, .7152, .0722)))

    paper = color("background", "#f7f4eb")
    base = luminance(paper)

    def legible(value: str) -> str:
        low, high = sorted((base, luminance(value)))
        return value if (high + .05) / (low + .05) >= 4.5 else "#000000" if base > .179 else "#ffffff"

    ink = legible(color("color", "#142a25"))
    accent = legible(color("accent", "#17645a"))
    return f":root {{ --ink: {ink}; --paper: {paper}; --accent: {accent}; }}\n"


def _render_fence(renderer, tokens, idx, options, env) -> str:
    token = tokens[idx]
    if token.info.strip().lower() in {"diagram", "schema"}:
        return _diagram_html(token.content)
    return renderer.fence(tokens, idx, options, env)


def _render_link(renderer, tokens, idx, options, env) -> str:
    token = tokens[idx]
    token.attrSet("target", "_blank")
    token.attrSet("rel", "noopener noreferrer")
    return renderer.renderToken(tokens, idx, options, env)


def _render_image(renderer, tokens, idx, options, env) -> str:
    label = renderer.renderInlineAsText(tokens[idx].children or [], options, env)
    return html.escape(label)


_PARSER = MarkdownIt("js-default")
_PARSER.validateLink = lambda url: bool(re.match(r"https?://", url, re.I))
for rule, function in (("fence", _render_fence), ("link_open", _render_link), ("image", _render_image)):
    _PARSER.add_render_rule(rule, function)


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if text := data.strip():
            self.parts.append(text)


def visible_text(markup: str) -> str:
    parser = _VisibleText()
    parser.feed(markup)
    return " ".join(parser.parts)


def _slide(kicker: str, source: str, number: int) -> dict[str, str]:
    env: dict[str, Any] = {}
    tokens = _PARSER.parse(source, env)
    title = next(
        (visible_text(_PARSER.renderer.renderInline(content.children or [], _PARSER.options, env))
         for header, content in zip(tokens, tokens[1:]) if header.type == "heading_open" and content.type == "inline"),
        "",
    ) or f"Slide {number}"
    rendered = _PARSER.renderer.render(tokens, _PARSER.options, env)
    rendered = rendered.replace("<table>", '<div class="table-scroll"><table>').replace("</table>", "</table></div>")
    eyebrow = f'<p class="kicker">{html.escape(kicker)}</p>' if kicker else ""
    markup = f'<article class="slide" id="slide-{number}"><div class="slide-body">{eyebrow}{rendered}</div></article>'
    return {"title": title, "html": markup}


def present_deck(markdown: str) -> dict[str, Any]:
    front, sources = _source_slides(markdown)
    slides = [_slide(kicker, source, index) for index, (kicker, source) in enumerate(sources, 1)]
    title = _front_value(front, "title") or (slides[0]["title"] if slides else "Presentation")
    return {"title": title, "style": _colors(front) + _STYLE, "slides": slides, "csp": _CONSTRAINT}
