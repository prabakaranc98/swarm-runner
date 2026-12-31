"""Draw the swarm hierarchy in the agent schematic style. Requires
rsvg-convert, pdfunite and fonttools[woff]. Pass the Figtree variable font.
"""
import argparse
import json
from collections import Counter
from functools import lru_cache
from html import escape
from math import atan2, cos, sin
from pathlib import Path
from subprocess import run

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

PAPER, FIELD, FOREST, INK, GRAY = "#fefdfa", "#eef2e7", "#1d4a32", "#23261f", "#43473c"


class Schematic:
    def __init__(self, font, height, description):
        self.font = font
        self.height = height
        self.header = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="{height}" '
            f'viewBox="0 0 1080 {height}" role="img" aria-labelledby="title desc">',
            '<title id="title">Swarm architecture</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            f'<rect width="1080" height="{height}" fill="{PAPER}"/>',
        ]
        self.body = []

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

    def rule(self, x, y, u, v, color=FOREST, width=1.4):
        self.body.append(f'<path stroke="{color}" stroke-width="{width}" d="M{x} {y}L{u} {v}"/>')

    def heading(self, number, y, title):
        self.label(540, y, f"{number}. {title}", 28, 700, FOREST)

    def swarm(self, y=0):
        """Read the logical composition from the execution layer up, not as event order."""
        self.body.append(f'<g id="swarm" transform="translate(0 {y})">')
        self.box(20, 15, 1040, 295, 12, FIELD)
        self.heading(3, 55, "Swarm")
        self.box(43, 76, 449, 119)
        self.label(267, 112, "Swarm harness", 24, 700, FOREST)
        self.label(267, 146, "Sets shared goals, individual personas,", 19, 500, GRAY)
        self.label(267, 172, "guidance and coordination patterns", 19, 500, GRAY)
        self.arrow(493, 123, 587, 123, 10)
        self.arrow(587, 149, 493, 149, 10)
        self.box(588, 76, 449, 119)
        self.label(812, 112, "Coordination channels", 24, 700, FOREST)
        self.label(812, 146, "Direct messages, handoffs or broadcasts", 19, 500, GRAY)
        self.label(812, 172, "Optional shared boards and files", 19, 500, GRAY)
        self.box(43, 213, 994, 76)
        self.label(540, 243, "Swarm runtime", 24, 700, FOREST)
        self.label(540, 272, "Schedules turns, keeps private state separate and enforces token and spending limits", 20, 500, GRAY)

        self.box(20, 353, 1040, 253, 12, FIELD)
        self.heading(2, 394, "Running agents")
        self.label(540, 427, "The model proposes actions. Each agent harness builds context and checks permissions.",
                   19, 500, GRAY)
        for x, name in [(200, "Agent 1"), (540, "Agent 2"), (880, "Agent n")]:
            self.arrow(x, 351, x, 312, 10)
            self.box(x-157, 447, 314, 137)
            self.label(x, 477, name, 23, 700, FOREST)
            self.box(x-142, 491, 85, 46, 5)
            self.box(x-6, 491, 148, 46, 5)
            self.label(x-100, 521, "Model", 20, 650)
            self.label(x+68, 521, "Agent harness", 19.5, 650)
            self.arrow(x-56, 506, x-7, 506, 9)
            self.arrow(x-7, 523, x-56, 523, 9)
            self.label(x, 567, "Private memory, skills and tools", 17.5, 500, GRAY)
            self.arrow(x, 647, x, 608, 10)

        self.box(20, 649, 1040, 198, 12, FIELD)
        self.heading(1, 690, "Agent runtime")
        for x, w, label in [(43, 190, "Start turn"), (283, 191, "Call model"),
                            (524, 273, "Run permitted action"), (847, 190, "Return result")]:
            self.box(x, 712, w, 63)
            self.label(x+w/2, 751, label, 20.5, 650)
            if x != 847:
                self.arrow(x+w+1, 743, x+w+49, 743, 10)
        self.rule(942, 776, 942, 812, INK, 1.8)
        self.rule(942, 812, 775, 812, INK, 1.8)
        self.label(660, 818, "Repeat if needed", 18, 500, GRAY)
        self.rule(545, 812, 378, 812, INK, 1.8)
        self.arrow(378, 812, 378, 776, 10)
        self.body.append("</g>")

    def peer_graph(self, x, y, data, stop=None, large=False):
        """Keep positions fixed across snapshots. Width counts messages in either direction."""
        agents = data["agents"]
        if len(agents) != 5:
            raise ValueError("This peer panel requires a five-member trace")
        counts = Counter(tuple(sorted(pair)) for pair in data["direct_routes"][:stop])
        # Keep the same visual identities and positions for the entire trace.
        offsets = [(-83, -52), (0, 0), (83, -52), (83, 52), (-83, 52)]
        scale = 1.32 if large else 1
        locations = {agent: (x+scale*dx, y+scale*dy) for agent, (dx, dy) in zip(agents, offsets)}
        for (a, b), n in counts.items():
            u, v = locations[a]
            r, s = locations[b]
            self.rule(u, v, r, s, FOREST, n*1.8*scale)
        for (a, b), n in counts.items():
            u, v = locations[a]
            r, s = locations[b]
            mx, my = (u+r)/2, (v+s)/2
            self.body.append(f'<circle cx="{mx}" cy="{my}" r="{10*scale}" fill="{PAPER}"/>')
            self.label(mx, my+5.5*scale, str(n), 16*scale, 650, FOREST)
        for a, (u, v) in locations.items():
            self.box(u-20*scale, v-16*scale, 40*scale, 32*scale, 5, FIELD)
            self.label(u, v+6*scale, a, 16*scale, 650)

    def peer_history(self, data):
        self.box(20, 16, 1040, 400, 12, FIELD)
        self.label(540, 60, "Peer-to-peer communication", 29, 700, FOREST)
        self.label(540, 95, "Line width counts direct messages sent in either direction.", 21, 500, GRAY)
        total = len(data["direct_routes"])
        for i, stop in enumerate([total//3, 2*total//3, total]):
            x = 205+i*335
            self.box(x-155, 121, 310, 262)
            self.label(x, 157, f"After {stop} direct messages", 21, 650)
            self.peer_graph(x, 271, data, stop, large=True)
        shown = data["visibility"]["direct"].get("in_prompt", 0)
        self.label(540, 448, f"{shown} of {total} direct messages appeared in the intended recipient’s prompt.",
                   20, 600, FOREST)
        self.label(540, 476, f"Five agents, no assigned lead. Cumulative counts exclude "
                   f"{data['group_messages']} group messages.", 18, 500, GRAY)

    def patterns(self, y, data):
        self.body.append(f'<g id="patterns" transform="translate(0 {y})">')
        self.box(20, 16, 1040, 314, 12, FIELD)
        self.heading(4, 57, "Coordination patterns")
        panels = [
            (160, "Orchestrator–worker", "A lead delegates work"),
            (413, "Shared blackboard", "Peers read and write"),
            (666, "Dependency workflow", "Stages pass selected inputs"),
            (919, "Open peer-to-peer", "Direct messages per pair"),
        ]
        for x, title, note in panels:
            self.box(x-118, 80, 236, 228)
            self.label(x, 113, title, 19.5, 700)
            self.label(x, 288, note, 16.5, 500, GRAY)

        def member(x, y, name, w=44):
            self.box(x-w/2, y-17, w, 34, 5, FIELD)
            self.label(x, y+6, name, 17, 650)

        member(160, 153, "Lead", 72)
        for i, x in enumerate([84, 160, 236], 1):
            member(x, 240, f"A{i}")
            self.arrow(160+(x-160)*.30, 172, x, 221, 8, both=True)
            member(x+253, 153, f"A{i}")
            self.arrow(x+253, 172, x+253, 221, 8, both=True)
        member(413, 240, "Shared records", 196)
        for i, (x, top) in enumerate([(582, 197), (666, 153), (666, 240), (750, 197)], 1):
            member(x, top, f"T{i}")
        for sign in (-1, 1):
            self.arrow(605, 197+sign*10, 643, 197+sign*34, 8)
            self.arrow(689, 197+sign*34, 727, 197+sign*10, 8)
        self.peer_graph(919, 197, data)
        self.body.append("</g>")

    def boundary(self):
        """Controls exposed through the SDK and responsibilities of the runtime."""
        self.box(20, 18, 1040, 201, 12, FIELD)
        self.label(540, 61, "Swarm Runner configuration", 29, 700, FOREST)
        self.box(20, 374, 1040, 232, 12, FIELD)
        self.label(540, 417, "Swarm execution", 29, 700, FOREST)
        for x, title, first, second in [
            (205, "Scheduling", "Runs agents in parallel, with", "one turn per agent at a time"),
            (540, "State isolation", "Keeps private memory and", "files separate across agents"),
            (875, "Budget controls", "Caps token use and estimated", "spend across all agents"),
        ]:
            self.box(x-155, 441, 310, 141)
            self.label(x, 481, title, 22, 650)
            self.label(x, 520, first, 19, 500, GRAY)
            self.label(x, 547, second, 19, 500, GRAY)
        for x, title, first, second in [
            (289, "Agent harness", "Configure instructions, memory limits,", "skills and permitted tools"),
            (791, "Swarm harness", "Set shared and individual goals, guidance,",
             "agent personas and coordination patterns"),
        ]:
            self.box(x-244, 83, 488, 113)
            self.label(x, 117, title, 24, 650)
            self.label(x, 150, first, 20, 500, GRAY)
            self.label(x, 176, second, 20, 500, GRAY)

        for x, title, first, second in [
            (289, "Agent execution", "Checks permissions and runs", "allowed model and tool calls"),
            (791, "Observations and receipts", "Returns results and updates", "the agent is allowed to see"),
        ]:
            self.box(x-195, 249, 390, 95)
            self.label(x, 278, title, 21, 700, FOREST)
            self.label(x, 305, first, 18, 500, GRAY)
            self.label(x, 328, second, 18, 500, GRAY)
        for upper, lower in [(220, 248), (345, 373)]:
            self.arrow(289, upper, 289, lower, 9)
            self.arrow(791, lower, 791, upper, 9)

    def svg(self):
        return "\n".join([*self.header, *self.body, "</svg>"]) + "\n"

    def export(self, target):
        svg = target.with_suffix(".svg")
        svg.write_text(self.svg())
        for fmt, opts in [("pdf", []), ("png", ["-w", "3600"])]:
            run(["rsvg-convert", "-f", fmt, *opts, str(svg), "-o", str(target.with_suffix("." + fmt))],
                check=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("figtree", type=Path)
    cli.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = ("Each agent has its own model, harness and memory. The swarm harness configures who "
               "can exchange direct messages, one-to-one handoffs or broadcasts. Agents can also "
               "coordinate through shared boards and files. The runtimes execute local calls and schedule the swarm.")
    data = json.loads(Path(__file__).with_name("peer-counts.json").read_text())
    diagram = Schematic(args.figtree, 862, summary)
    diagram.swarm()
    diagram.export(args.out / "swarm-runtime")
    diagram = Schematic(args.figtree, 1220, summary + " The peer graph labels direct message counts per pair.")
    diagram.swarm(358)
    diagram.arrow(540, 371, 540, 332, 10)
    diagram.patterns(0, data)
    diagram.export(args.out / "swarm-schematic")
    history = Schematic(args.figtree, 486, "Cumulative direct messages sent in event order. " +
                        ", ".join(f"{a} to {b}" for a, b in data["direct_routes"]) + ".")
    history.peer_history(data)
    history.export(args.out / "peer-interactions")
    boundary = Schematic(args.figtree, 624, "Swarm Runner harness settings and execution controls for "
                         "concurrency, private state, tokens and estimated spending.")
    boundary.boundary()
    boundary.export(args.out / "harness-contract")

    # Render the continuous figure from the very same vector groups as the PDF pages.
    pages = [("swarm-schematic", diagram), ("harness-contract", boundary), ("peer-interactions", history)]
    run(["pdfunite", *(str(args.out / f"{name}.pdf") for name, _ in pages),
         str(args.out / "swarm-design.pdf")], check=True)
    sheet = Schematic(args.figtree, sum(page.height for _, page in pages), summary)
    offset = 0
    for _, page in pages:
        sheet.body.append(f'<g transform="translate(0 {offset})">')
        sheet.body.extend(page.body)
        sheet.body.append("</g>")
        offset += page.height
    run(["rsvg-convert", "-w", "3600", "-o", str(args.out / "swarm-design.png")],
        input=sheet.svg().encode(), check=True)
