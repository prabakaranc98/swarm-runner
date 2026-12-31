"""Compose the agent PDF and a matching swarm diagram. Requires Poppler,
rsvg-convert, and fonttools[woff]. Pass the agent PDF and Figtree variable font.
"""
import argparse
from functools import lru_cache
from html import escape
from math import atan2, cos, sin
from pathlib import Path
from subprocess import check_output, run

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

PAPER, FIELD, FOREST, INK, GRAY = "#fefdfa", "#eef2e7", "#1d4a32", "#23261f", "#43473c"


class Schematic:
    def __init__(self, font, height, description):
        self.font = font
        self.body = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="{height}" '
            f'viewBox="0 0 1080 {height}" role="img" aria-labelledby="title desc">',
            '<title id="title">Swarm architecture</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            f'<rect width="1080" height="{height}" fill="{PAPER}"/>',
        ]

    @lru_cache(None)
    def face(self, weight):
        return instantiateVariableFont(TTFont(self.font), {"wght": weight})

    def label(self, x, y, text, size=25, weight=700, color=INK):
        font = self.face(weight)
        scale = size / font["head"].unitsPerEm
        cmap, glyphs = font.getBestCmap(), font.getGlyphSet()
        width, paths = 0, []
        for letter in text:
            glyph = glyphs[cmap[ord(letter)]]
            pen = SVGPathPen(glyphs)
            glyph.draw(pen)
            paths.append(f'<path transform="translate({width} 0)" d="{pen.getCommands()}"/>')
            width += glyph.width
        self.body.append(f'<g aria-label="{escape(text)}" fill="{color}" '
                         f'transform="translate({x-width*scale/2} {y}) scale({scale} {-scale})">'
                         + "".join(paths) + "</g>")

    def box(self, x, y, width, height, radius=7, color=PAPER):
        self.body.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" '
                         f'fill="{color}" stroke="{FOREST}" stroke-width="1.8"/>')

    def arrow(self, x, y, u, v, head=12, both=False):
        self.body.append(f'<path stroke="{INK}" stroke-width="1.8" d="M{x} {y}L{u} {v}"/>')
        for a, b, c, d in [(u, v, x, y), (x, y, u, v)][:2 if both else 1]:
            angle = atan2(b-d, a-c)
            dx, dy = head*cos(angle), head*sin(angle)
            side = 5/12
            self.body.append(f'<path fill="{INK}" d="M{a} {b}l{-dx+side*dy} {-dy-side*dx}'
                             f'l{-2*side*dy} {2*side*dx}Z"/>')

    def agent(self, pdf):
        # Reuse the original vector paths, including the original outlined type.
        source = check_output(["pdftocairo", "-svg", str(pdf), "-"], text=True)
        if 'viewBox="0 0 810 210"' not in source:
            raise ValueError("Expected the horizontal 810 x 210 pt agent schematic")
        paths = source[source.index("<path "):source.rindex("</svg>")]
        self.body.append('<g id="agent" transform="scale(1.3333333333)" '
                         'aria-label="Model and harness exchange proposed actions and context. '
                         'The harness acts on the environment and receives observations.">'
                         + paths + "</g>")

    def swarm(self, y=0):
        self.body.append(f'<g id="swarm" transform="translate(0 {y})">')
        self.box(20, 20, 636, 240, 12, FIELD)
        self.label(338, 66, "Swarm", 29, 700, FOREST)
        for x, w, name in [(51, 152, "Agents"), (456, 165, "Runtime"), (855, 205, "Shared state")]:
            self.box(x, 102, w, 116)
            self.label(x+w/2, 169, name, 25, 650)
        for left, right, action, response in [
            (204, 455, "Proposed actions", "Turns and context"),
            (622, 854, "Updates", "Observations"),
        ]:
            self.arrow(left, 136, right, 136)
            self.arrow(right, 184, left, 184)
            self.label((left+right)/2, 120, action, 22, 500, GRAY)
            self.label((left+right)/2, 216, response, 22, 500, GRAY)
        self.body.append("</g>")

    def patterns(self, y):
        self.body.append(f'<g id="patterns" transform="translate(0 {y})">')
        self.box(20, 20, 1040, 293, 12, FIELD)
        self.label(540, 66, "Coordination patterns", 29, 700, FOREST)
        for center, title in [(205, "Orchestrator–worker"), (540, "Shared blackboard"),
                              (875, "Dependency workflow")]:
            self.box(center-155, 93, 310, 195)
            self.label(center, 130, title, 22)

        def member(x, y, name, w=54):
            self.box(x-w/2, y-19, w, 38, 5, FIELD)
            self.label(x, y+7, name, 19, 650)

        member(205, 166, "Lead", 76)
        for i, x in enumerate([103, 205, 307], 1):
            member(x, 248, f"A{i}")
            self.arrow(205+(x-205)*.24, 187, x, 227, 9, both=True)
            member(x+335, 166, f"A{i}")
            self.arrow(x+335, 187, x+335, 227, 9, both=True)
        member(540, 248, "Shared state", 258)
        for i, (x, top) in enumerate([(768, 207), (875, 166), (875, 248), (982, 207)], 1):
            member(x, top, f"T{i}")
        for sign in (-1, 1):
            self.arrow(797, 207+sign*10, 846, 207+sign*33, 9)
            self.arrow(904, 207+sign*33, 953, 207+sign*10, 9)
        self.body.append("</g>")

    def export(self, target):
        svg = target.with_suffix(".svg")
        svg.write_text("\n".join([*self.body, "</svg>"]) + "\n")
        for fmt, opts in [("pdf", []), ("png", ["-w", "3600"])]:
            run(["rsvg-convert", "-f", fmt, *opts, str(svg), "-o", str(target.with_suffix("." + fmt))],
                check=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("agent_pdf", type=Path)
    cli.add_argument("figtree", type=Path)
    cli.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = cli.parse_args()
    summary = "Agents propose actions. The swarm runtime schedules turns, supplies context and mediates shared state."
    diagram = Schematic(args.figtree, 280, summary)
    diagram.swarm()
    diagram.export(args.out / "swarm-runtime")
    diagram = Schematic(args.figtree, 893, summary + " The first row shows one agent. "
                        "The last row compares a lead, a shared blackboard and a workflow with dependent stages.")
    diagram.agent(args.agent_pdf)
    diagram.swarm(280)
    diagram.patterns(560)
    diagram.export(args.out / "swarm-schematic")
