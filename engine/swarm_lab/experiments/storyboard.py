"""Static pixel boards. Only a bounded drawing language is accepted, never executable markup."""
from dataclasses import replace
import base64
from functools import lru_cache

from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin, _obs
from swarm_lab.harness.review_policy import Dependency, ReviewPolicy
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.skills import Skill

W, H = 96, 64
COLORS = dict(zip("0123456789ABCDEF", (
    "201b32", "523448", "955343", "d29056", "ffc342", "ffe497", "fff0cf", "fffdf0",
    "9edfe5", "489ebc", "34527a", "254b42", "528545", "a4c654", "cc4537", "ed9780",
)))
SHOTS = tuple(f"shot-{n}.px" for n in range(1, 7))
BRIEF = (
    "Create a cohesive six-panel pixel art storyboard for the run brief. Invent the staging, visual identity "
    "and shot sequence together. Decide the emotional turn and a clear visual payoff. Keep story.md as your "
    "short shot plan. Draw a shared cast in cast.px. Draw six distinct pictures in shot-1.px through shot-6.px. "
    "Every shot needs a caption, setting, meaningful pose, visual focus and visible use of a shared character. "
    "Vary distance and camera framing. Compare adjacent panels, give concrete feedback, refine and review."
)
FORMAT = """Use fs_write in shared scope, with path and full drawing text in args.content.
Pixel language. 96x64 screen. Integer x right, y down, origin top left. Write one command per line.
Palette 0 ink, 1 umber, 2 brown, 3 tan, 4 honey, 5 light gold, 6 cream, 7 white,
8 sky, 9 blue, A navy, B pine, C grass, D lime, E red, F pink.
box x y width height color
oval centerX centerY radiusX radiusY color
line x1 y1 x2 y2 color
dot x y color
cast.px ONLY contains two 24x24 transparent sprite designs. Begin with a line A then drawing commands
in 0..23, then a line B and its commands. A is the protagonist, B a supporting character or object.
Each shot starts with caption followed by a short sentence on the same line. Draw full background and setting,
then place characters using stamp A x y scale or stamp B x y scale. Position is top left. Scale is 1, 2 or 3.
Later commands overlay earlier commands. Add gesture, props, expressions, light and texture. No comments or code.
Run pixel_preview on a shared path after writing. It checks syntax and returns a reduced color map.
Read a shared version with fs_read before revising or peer_check. Critique files, stay specific and pass when done.
Use JSON {"actions":[{"action":"tool","tool":"fs_read","args":{"scope":"shared","path":"story.md"}}]}.
Use say with text to coordinate and uses to cite exact read_ref values. Publish actual drawings early."""


def _parse(text, *, cast=False):
    if len(text) > 20000 or len(text.splitlines()) > 220:
        raise ValueError("Limit one file to 220 lines and 20,000 characters")
    name, caption, groups = "shot", "", {"shot": []}
    for n, raw in enumerate(text.strip().splitlines(), 1):
        parts = raw.strip().split()
        if not parts:
            continue
        if cast and parts in (["A"], ["B"]):
            name = parts[0]
            groups.setdefault(name, [])
            continue
        op = parts[0].lower()
        if op == "caption" and not cast:
            caption = " ".join(parts[1:])[:220]
            continue
        try:
            if op == "stamp" and not cast and len(parts) == 5 and parts[1] in ("A", "B"):
                x, y, scale = map(int, parts[2:])
                if scale not in (1, 2, 3) or not -72 <= x < W or not -72 <= y < H:
                    raise ValueError()
                groups[name].append((op, parts[1], x, y, scale))
            else:
                count = {"box": 4, "oval": 4, "line": 4, "dot": 2}.get(op)
                if not count or len(parts) != count+2 or parts[-1].upper() not in COLORS:
                    raise ValueError()
                pts = list(map(int, parts[1:-1]))
                if max(map(abs, pts)) > 192 or (op in ("box", "oval") and min(pts[2:]) < 1):
                    raise ValueError()
                groups[name].append((op, parts[-1].upper(), *pts))
        except ValueError:
            raise ValueError(f"Invalid {op[:30]} command at line {n}. Check integer coordinates, size and palette.") from None
    if cast and (groups["shot"] or any(len(groups.get(key, [])) < 5 for key in "AB")):
        raise ValueError("cast.px requires A and B headings, each with at least five drawing commands")
    if not cast and (not caption or not any(row[0] == "stamp" for row in groups["shot"])):
        raise ValueError("Add a caption line and place a character with stamp")
    return caption, groups


def _draw(commands, width, height, sprites=None):
    grid = [["."] * width for _ in range(height)]
    def fill(x, y, w, h, c):
        left, right = max(x, 0), min(width, x+w)
        if left < right:
            for row in range(max(y, 0), min(height, y+h)):
                grid[row][left:right] = [c] * (right-left)
    for op, color, x, y, *args in commands:
        if op == "stamp":
            size = args[0]
            for j, row in enumerate(sprites[color]):
                for i, c in enumerate(row):
                    if c != ".":
                        fill(x+i*size, y+j*size, size, size, c)
        elif op == "box":
            fill(x, y, *args, color)
        elif op == "dot":
            fill(x, y, 1, 1, color)
        elif op == "line":
            dx, dy = args[0]-x, args[1]-y
            steps = max(abs(dx), abs(dy), 1)
            for t in range(steps+1):
                fill(x+round(dx*t/steps), y+round(dy*t/steps), 1, 1, color)
        else:
            rx, ry = args
            for dy in range(max(-y, -ry), min(height-y, ry+1)):
                dx = int(rx * (1 - (dy / ry)**2)**.5)
                fill(x-dx, y+dy, 2*dx+1, 1, color)
    return tuple("".join(row) for row in grid)


@lru_cache(maxsize=32)
def sprites(text):
    _, groups = _parse(text, cast=True)
    art = {name: _draw(groups[name], 24, 24) for name in "AB"}
    if art["A"] == art["B"] or any(len(set("".join(g)) - {"."}) < 3 for g in art.values()):
        raise ValueError("Draw two distinct sprites with three or more colors each")
    return art


@lru_cache(maxsize=64)
def render(cast, text):
    caption, groups = _parse(text)
    art = sprites(cast)
    commands = groups["shot"]
    rows = _draw(commands, W, H, art)
    if rows == _draw([c for c in commands if c[0] != "stamp"], W, H):
        raise ValueError("Character is hidden or off canvas")
    if len(set("".join(rows)) - {"."}) < 5:
        raise ValueError("Use at least five visible colors")
    return caption, rows


def svg(rows):
    """Encode only fixed palette values and integer coordinates from the raster."""
    from itertools import groupby
    paths = {color: [] for color in COLORS}
    for y, row in enumerate(rows):
        x = 0
        for c, group in groupby(row):
            n = len(list(group))
            if c in COLORS:
                paths[c].append(f"M{x} {y}h{n}v1h-{n}z")
            x += n
    w, h = len(rows[0]), len(rows)
    body = "".join(f'<path fill="#{COLORS[c]}" d="{"".join(segments)}"/>' for c, segments in paths.items() if segments)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'width="{w*6}" height="{h*6}" shape-rendering="crispEdges">{body}</svg>')


def preview(*, args, space, **_):
    path = args.get("path")
    if path not in (*SHOTS, "cast.px"):
        raise ValueError("Choose cast.px or shot-1.px through shot-6.px")
    cast = space.shared.artifact(("cast.px",)) or ""
    if path == "cast.px":
        return {c: "\n".join(rows) for c, rows in sprites(cast).items()}
    caption, rows = render(cast, space.shared.artifact((path,)) or "")
    return {"caption": caption, "map": "\n".join(r[::2] for r in rows[::2])}


class Storyboard(SwarmStudyPlugin):
    live_only = True
    turn_protocol = "actions"
    criteria = {"story.md": "Is the action clear in six shots?", "cast.px": "Two distinct readable sprites.",
                **{p: "Check staging, legibility and continuity with the previous shot." for p in SHOTS}}
    review_policy = ReviewPolicy(
        dependencies=(Dependency("cast.px", SHOTS, require_read=False, legacy_field="cast_write_id"),),
        previews=(("story.md", 1600), ("cast.px", 2400)),
    )
    skills = (Skill("pixel_direction", "1", "Check composition and storytelling at small size.", FORMAT),)

    def __init__(self):
        obs = replace(_obs(("story", "cast", "shot"), "story.md", ("shot", "cast")),
                      artifact_names=tuple(self.criteria), artifact_kind="storyboard")
        super().__init__(StudySpec("storyboard", "knowledge_work", "Pixel storyboard", BRIEF, "story.md", 10, (), obs, ""))

    def system_prompt(self, agent, config):
        return self.style_prompt(agent, config) + "\n" + FORMAT

    def mock_plan(self, *args, **kwargs):
        raise ValueError("Storyboards require live agents")

    def extra_tools(self):
        return (ToolSpec("pixel_preview", preview, "shared",
                "Check a pixel file. Supply path and shared scope.", effect="local_read"),)

    def inspect(self, space, *, include_images=False):
        cast = space.shared.artifact(("cast.px",)) or ""
        seen, checks, panels = set(), [], []
        for path in self.criteria:
            text = space.shared.artifact((path,)) or ""
            detail = ""
            try:
                if not text.strip():
                    raise ValueError("Missing")
                if path == "cast.px":
                    sprites(text)
                elif path in SHOTS:
                    caption, rows = render(cast, text)
                    if rows in seen:
                        raise ValueError("Duplicate pixels")
                    seen.add(rows)
                    if include_images:
                        panels.append(dict(path=path, caption=caption, author=space.shared.last_author(path),
                            image="data:image/svg+xml;base64,"+base64.b64encode(svg(rows).encode()).decode()))
            except ValueError as exc:
                detail = str(exc)
            checks.append(dict(label=path, met=not detail, detail=detail or "Present. Inspect continuity manually."))
        return panels, checks

    def required_artifact_report(self, space):
        _, checks = self.inspect(space)
        gaps = [c for c in checks if not c["met"]]
        return dict(ok=not gaps, paths=list(self.criteria), path=gaps[0]["label"] if gaps else "story.md",
                    reason=("missing" if gaps[0]["detail"] == "Missing" else "structure") if gaps else None,
                    detail=" ".join(f"{c['label']} {c['detail']}" for c in gaps) or "Six distinct panels rendered.")

    def canonical_artifact(self, space):
        return {"text": space.shared.artifact(("story.md",))}

    def annotate_observation(self, space, observation):
        panels, checks = self.inspect(space, include_images=True)
        observation.update(pixel_panels=panels, artifact_checks=checks, deck_produced=all(c["met"] for c in checks),
                           deck_markdown=self.canonical_artifact(space)["text"])
