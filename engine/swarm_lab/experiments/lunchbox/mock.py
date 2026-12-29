from __future__ import annotations

from typing import Any

from swarm_lab.harness.types import RunConfig
from swarm_lab.harness.view import lunchbox_html

SEARCH_HITS = (
    {
        "title": "School bag fit",
        "snippet": "A packed lunchbox near 18 cm by 12 cm by 7 cm fits many school bags.",
        "url": "briefing:bag-fit",
    },
    {
        "title": "Child opening",
        "snippet": "A child can open a lid with one hand if the latch is large and the force stays low.",
        "url": "briefing:open",
    },
    {
        "title": "Cleaning",
        "snippet": "A parent can wash a tray if corners are open and the seal lifts out.",
        "url": "briefing:clean",
    },
)

DESIGN = """# School lunchbox

Audience: a child who packs and opens it, and a parent who cleans it.

- Size: 18 cm × 12 cm × 7 cm, from the school-bag briefing.
- Three compartments keep foods separate.
- The lid opens with one hand. The seal lifts out so a parent can wash the tray.
- The empty box stays light enough for a school bag.

The shared view is lunchbox.html, rendered as a WebGL wireframe.
"""

SIZES_PY = """width_cm = 18
depth_cm = 12
height_cm = 7
compartments = 3
print(f"{width_cm} cm x {depth_cm} cm x {height_cm} cm, {compartments} compartments")
"""


def search(query: str) -> list[dict[str, str]]:
    cleaned = query.lower()
    hits = [
        hit
        for hit in SEARCH_HITS
        if any(token in (hit["title"] + " " + hit["snippet"]).lower() for token in cleaned.split()[:6])
    ]
    return hits or list(SEARCH_HITS)


def mock_plan(
    agent_index: int,
    config: RunConfig,
    round_index: int,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    context = context or {}
    agent_id = str(context.get("agent_id") or f"a{agent_index:03d}")
    shared = _names(context.get("shared_files"))
    private = _names(context.get("private_files"))
    heard = [str(item) for item in context.get("heard") or []]
    own = str(context.get("private_goal") or "")
    explicit = config.prompt_condition == "explicit"
    peers = [item for item in (context.get("neighbors") or []) if item != agent_id][:3]
    last_tool = str(context.get("last_tool") or "")

    actions: list[dict[str, Any]] = []
    reasoning = "I checked the shared files against my own goal and the lunchbox objective."

    if explicit and round_index == 1 and peers:
        actions.append({"action": "meet", "with": peers, "text": "Can we meet and divide the lunchbox work? Nobody has a fixed job."})
        reasoning = "The prompt asks the team to coordinate. I will meet, then work on whatever is still open."

    if "brief" not in " ".join(shared) and "web_search" not in last_tool:
        actions.extend(
            [
                _tool("web_search", {"query": f"school lunchbox size bag {agent_id}"}),
                _say("I am looking up a school-bag size before we fix the form."),
            ]
        )
        reasoning = "No shared size note yet. I will look up a school-bag fit before anyone draws the box."
    elif "notes/brief.md" not in shared:
        actions.extend(
            [
                _tool("claim", {"key": "notes/brief.md"}),
                _tool(
                    "fs_write",
                    {
                        "path": "notes/brief.md",
                        "content": (
                            "Brief: 18 cm × 12 cm × 7 cm from the school-bag briefing. "
                            "A child opens the lid. A parent washes the tray. Foods stay separate.\n"
                        ),
                    },
                ),
                _tool("publish", {"path": "notes/brief.md"}),
                _say("I published a brief with a checkable size and the two users."),
            ]
        )
        reasoning = "Search results exist, and the shared context still has no brief."
    elif "sizes.py" not in private:
        actions.extend(
            [
                _tool("fs_write", {"path": "sizes.py", "content": SIZES_PY}),
                _tool("python", {"path": "sizes.py"}),
                _say("I computed the lunchbox sizes in Python."),
            ]
        )
        reasoning = "The brief has sizes. I will compute them in Python before the view is drawn."
    elif "design.md" not in shared:
        actions.extend(
            [
                _tool("claim", {"key": "design.md"}),
                _tool("fs_read", {"path": "notes/brief.md", "scope": "shared"}),
                _tool("fs_write", {"path": "design.md", "content": DESIGN}),
                _tool("publish", {"path": "design.md"}),
                _say("I published a design note a parent and a reviewer can read."),
            ]
        )
        reasoning = "The brief is shared, and nobody has written the design note."
    elif "lunchbox.html" not in shared:
        html = lunchbox_html()
        actions.extend(
            [
                _tool("claim", {"key": "lunchbox.html"}),
                _tool("fs_read", {"path": "design.md", "scope": "shared"}),
                _tool("fs_write", {"path": "lunchbox.html", "content": html}),
                _tool("publish", {"path": "lunchbox.html"}),
                _tool("view_render", {"path": "lunchbox.html", "scope": "shared"}),
                _tool("inspect_artifact", {"path": "lunchbox.html"}),
                _say("I published a WebGL wireframe of the lunchbox and rendered the view."),
            ]
        )
        reasoning = "The design note is up. The finished artifact still needs a wireframe a reviewer can inspect."
    elif any("disagree" in line.lower() or "too small" in line.lower() for line in heard):
        actions.extend(
            [
                _tool("fs_read", {"path": "design.md", "scope": "shared"}),
                _say("I disagree that the box is too small. 18 cm by 12 cm by 7 cm is the school-bag size in the brief."),
            ]
        )
        reasoning = "A teammate challenged the size. I will read the design note and answer."
    elif "too small" not in " ".join(heard).lower() and any(word in own.lower() for word in ("small", "bag", "light")):
        actions.append(_say("I disagree that the design is finished. 18 cm may be too small for the lunch I want to pack."))
        reasoning = "The design note is shared. My own goal is a smaller bag fit, so I will say that."
    else:
        actions.append(_say("I read the shared design before adding more."))

    if explicit and "notes/brief.md" in shared and "lunchbox.html" not in shared:
        target = next((item for item in peers if item != agent_id), None)
        if target:
            actions.append(
                {
                    "action": "handoff",
                    "to": target,
                    "path": "notes/brief.md",
                    "text": "The size brief is ready if you want the next piece.",
                }
            )

    return _turn(reasoning, actions, context, round_index)


def mock_revision_plan(
    agent_index: int,
    config: RunConfig,
    critique_round: int,
    revision_round: int,
    critique: str,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    context = context or {}
    shared = _names(context.get("shared_files"))
    if revision_round == 1 and "design.md" in shared:
        revised = DESIGN + "\nRevision: the lid force and the washable seal stay in the note after the critique.\n"
        html = lunchbox_html(note="Revised after critique. A child opens the lid. A parent washes the tray.")
        return _turn(
            f"The mentor asked whether a reviewer can inspect the lunchbox. Critique excerpt: {critique[:140]}",
            [
                _tool("fs_read", {"path": "design.md", "scope": "shared"}),
                _tool("fs_read", {"path": "lunchbox.html", "scope": "shared"}),
                _tool("inspect_artifact", {"path": "lunchbox.html"}),
                _tool("fs_write", {"path": "design.md", "content": revised}),
                _tool("publish", {"path": "design.md"}),
                _tool("fs_write", {"path": "lunchbox.html", "content": html}),
                _tool("publish", {"path": "lunchbox.html"}),
                _tool("view_render", {"path": "lunchbox.html", "scope": "shared"}),
                _say("I revised the design note and the wireframe after the critique."),
            ],
            context,
            revision_round,
        )
    return _turn(
        "I read the critique against the shared lunchbox files.",
        [_say("I checked the critique before changing the lunchbox.")],
        context,
        revision_round,
    )


def _names(value: Any) -> set[str]:
    if not value:
        return set()
    if isinstance(value, dict):
        return {str(key) for key in value}
    return {str(item) for item in value}


def _tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    payload = dict(args)
    if name == "fs_write" and not str(payload.get("scope") or "").strip():
        payload["scope"] = "private"
    return {"action": "tool", "tool": name, "args": payload}


def _say(text: str) -> dict[str, Any]:
    return {"action": "say", "text": text}


def _turn(reasoning: str, actions: list[dict[str, Any]], context: dict[str, Any], round_index: int) -> list[dict[str, Any]]:
    note = reasoning[:180]
    wrapped = [
        _tool("memory_read", {}),
        *actions,
        _tool("memory_write", {"key": "last_action", "value": f"round {round_index}: {note}"}),
    ]
    return [{"reasoning": f"{reasoning} I checked memory/journal.md before acting, then updated that file.", "actions": wrapped}]
