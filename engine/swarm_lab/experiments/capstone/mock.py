from __future__ import annotations

from typing import Any

from swarm_lab.experiments.capstone.corpus import BRIEFING
from swarm_lab.harness.types import RunConfig

def _brief(item_id: str) -> dict[str, str]:
    return next(item for item in BRIEFING if item["id"] == item_id)


def _claim(item_id: str) -> str:
    item = _brief(item_id)
    return f"{item['text']} Source: {item['title']} ({item['id']})."


SLIDES_DRAFT = f"""---
marp: true
title: AI in 2026 and 2027
theme: academic
color: "#1c1915"
background: "#f6f1e7"
accent: "#1f4e79"
---

<!-- kicker: Scripted example -->
# AI in 2026 and a look at 2027

A practice briefing for students, researchers, builders, and investors. The 2026 claims are simulated.

## The question
What changed in 2026, and what should each reader watch in 2027?

---

<!-- kicker: 2026 -->
# Models and agents

Two simulated 2026 developments from the study briefing.

- {_claim("models-2026")}
- {_claim("agents-2026")}

---

<!-- kicker: 2026 -->
# Policy, science, and cost

Three constraints sit beside the model gains.

- {_claim("policy-2026")}
- {_claim("science-2026")}
- {_claim("cost-2026")}

---

<!-- kicker: 2027 -->
# Look ahead

The outlook is a watch list, not a forecast dressed up as a fact.

- {_claim("outlook-agents-2027")}
- {_claim("outlook-eval-2027")}
- {_claim("outlook-edge-2027")}

---

<!-- kicker: Sources -->
# Where the claims come from

Simulated lab briefing records, cited by title on each claim.

- Frontier and open models in 2026
- Agent products and swarms in 2026
- Policy, safety, and evaluation in 2026
"""

SLIDES_REVIEWED = SLIDES_DRAFT.replace(
    "A practice briefing for students, researchers, builders, and investors. The 2026 claims are simulated.",
    "The 2026 claims are simulated. Each 2027 scenario retains its study briefing title.",
)

SLIDES_REVISED = SLIDES_DRAFT.replace(
    "A practice briefing for students, researchers, builders, and investors. The 2026 claims are simulated.",
    "The 2026 claims are simulated. Each audience gets a different implication from the study briefing.",
) + """
---

<!-- kicker: Schema -->
# From the 2026 record to four readers

The same evidence supports a different implication for each audience.

```diagram
2026 record -> audience implication -> 2027 watch
students | researchers | builders | investors
```

---

<!-- kicker: Students -->
# Students

A study aid still needs the source behind the claim.

- In 2026, tool-using agents became ordinary study aids, so a claim still needs the source behind it.
- For 2027, watch evaluation that scores the process of an answer, not only the answer.

---

<!-- kicker: Researchers -->
# Researchers

A longer agent run is useful only if the audit trail shows who checked the claim.

- In 2026, science copilots helped map literature more than they closed the discovery loop.
- For 2027, longer-horizon agents are useful only if the audit trail shows who checked a claim.

---

<!-- kicker: Builders -->
# Builders

Routine steps can move on device. Hard steps still need a stronger model.

- In 2026, coding agents moved into multi-file edits with tests, and products added browsers, shells, and workspaces.
- For 2027, on-device models may take routine agent steps offline, while hard steps still need a stronger model.

---

<!-- kicker: Investors -->
# Investors

Cost fell for small models. Risk rises if a long workspace has no revision history.

- In 2026, inference prices fell for small models, and teams mixed cheap routers with a stronger model for hard steps.
- For 2027, cost and risk rise if agents keep a workspace for days without a revision history buyers can inspect.
"""


def mock_plan(
    agent_index: int,
    config: RunConfig,
    round_index: int,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Choose from what this agent can see. No job is assigned by index."""
    context = context or {}
    agent_id = str(context.get("agent_id") or f"a{agent_index:03d}")
    shared = _names(context.get("shared_files"))
    private = _names(context.get("private_files"))
    heard = [str(item) for item in context.get("heard") or []]
    needs = _open_needs(shared, private, context.get("last_tool"))
    explicit = config.prompt_condition == "explicit"
    peers = [item for item in (context.get("neighbors") or []) if item != agent_id][:4]

    claims = {str(key): str(value) for key, value in (context.get("claims") or {}).items()}
    if "slides.md" in shared and "notes/review.md" not in shared:
        holder = claims.get("notes/review.md")
        if holder and holder != agent_id:
            return [
                _with_memory(
                    _step(
                        "A teammate claimed the review. I will read the slides and the claim instead of writing the same review.",
                        [
                            _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                            {"action": "pass"},
                        ],
                    ),
                    context,
                    round_index,
                )
            ]
        return [
            _with_memory(
                _step(
                    "Slides exist, but I have not seen a review that checks whether each 2027 claim names a source.",
                    [
                        _tool("claim", {"key": "notes/review.md"}),
                        _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                        _tool("inspect_artifact", {"path": "slides.md"}),
                        _tool(
                            "fs_write",
                            {
                                "path": "notes/review.md",
                                "content": (
                                    "Review: the 2027 look-ahead is too thin until each claim names its briefing title. "
                                    "Audience slides should say something different for students, researchers, builders, and investors.\n"
                                ),
                            },
                        ),
                        _tool("publish", {"path": "notes/review.md"}),
                        _say("I disagree with calling the deck done. The 2027 section is too thin, and the sources are not named on the claims."),
                    ],
                ),
                context,
                round_index,
            )
        ]

    disagreed = any("disagree" in line.lower() or "too thin" in line.lower() for line in heard)
    step = None
    open_needs = [need for need in needs if not _claimed_by_other(need, agent_id, claims)]
    if open_needs:
        pick = open_needs[int(agent_id.lstrip("a") or 0) % len(open_needs)]
        step = _decide(pick, agent_id, "", shared, private, config, context)
    elif needs:
        note = next((path for path in sorted(shared) if path.startswith("notes/")), None)
        step = _step(
            "The open pieces are claimed. I will read a shared note instead of rewriting it.",
            [_tool("fs_read", {"path": note, "scope": "shared"})] if note else [{"action": "pass"}],
        )
    elif disagreed and "slides.md" in shared and not explicit and peers and not any("meet" in line.lower() for line in heard):
        step = _step(
            "A teammate said the 2027 claim is thin. I will meet so the team can say what is still missing.",
            [{"action": "meet", "with": peers[:3], "text": "The 2027 claim is thin. Can we meet and say what is still missing?"}],
        )
    elif disagreed and "slides.md" in shared:
        step = _step(
            "The slides are up, and a teammate said the 2027 claim is too thin. I will read the deck and answer that objection.",
            [
                _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                _say("I disagree that the deck is finished. The 2027 evaluation claim still needs the source named on the slide."),
            ],
        )
    elif explicit and peers:
        step = _step(
            "The shared notes are moving. The explicit prompt asks us to divide what is left.",
            [{"action": "meet", "with": peers[:3], "text": "Can we meet, divide what is left, and say what is still missing from the roundup?"}],
        )
    else:
        step = _step(
            "I checked the shared files and the open pieces are already covered.",
            [_say("The shared notes cover the open gap. I will read before I add more.")],
        )

    actions = list(step.get("actions") or [])
    if explicit and peers and round_index <= 3:
        actions.insert(
            0,
            {"action": "meet", "with": peers, "text": "Can we meet and divide the remaining roundup work? Nobody has a fixed job."},
        )
    if explicit and "notes/research-2026.md" in shared and round_index <= 3:
        target = _handoff_target(agent_id, context)
        if target:
            actions.append(_handoff(target, "2026 notes are ready if you want the next claim.", "notes/research-2026.md"))
    step = {"reasoning": step.get("reasoning"), "actions": actions}
    return [_with_memory(step, context, round_index)]


def mock_blog_plan(
    agent_index: int,
    config: RunConfig,
    follow_round: int,
    recap: dict,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    context = context or {}
    agent_id = str(context.get("agent_id") or f"a{agent_index:03d}")
    row = next((item for item in recap.get("work_split") or [] if item.get("agent_id") == agent_id), {})
    files = int(row.get("files_written") or 0)
    messages = int(row.get("messages") or 0)
    if follow_round == 1:
        return [
            _with_memory(
                _step(
                    "The deck phase is over. I should write only what the recap says I did.",
                    [_say(f"I will write my note from the recap: {files} files and {messages} messages.")],
                ),
                context,
                follow_round,
            )
        ]
    if follow_round == 2:
        path = f"blog/{agent_id}.md"
        note = (
            f"# {agent_id}\n\n"
            f"From the run recap, I wrote {files} files and sent {messages} messages. "
            f"Observed work: {row.get('inferred_role') or 'teammate'}.\n"
        )
        return [
            _with_memory(
                _step(
                    "My blog note has to match the recap counts, not a guess.",
                    [
                        _tool("fs_write", {"path": path, "content": note}),
                        _tool("publish", {"path": path}),
                        _say(f"I published {path} with the recap counts."),
                    ],
                ),
                context,
                follow_round,
            )
        ]
    return [
        _with_memory(
            _step(
                    "I contributed my note. There is no shared blog draft to read.",
                    [_say("My follow-up note is in the shared workspace.")],
            ),
            context,
            follow_round,
        )
    ]


def mock_revision_plan(
    agent_index: int,
    config: RunConfig,
    critique_round: int,
    revision_round: int,
    critique: str,
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    context = context or {}
    agent_id = str(context.get("agent_id") or f"a{agent_index:03d}")
    shared = _names(context.get("shared_files"))
    if revision_round == 1 and "slides.md" in shared:
        deck = SLIDES_REVISED if critique_round >= 1 else SLIDES_REVIEWED
        if config.prompt_condition == "explicit":
            deck = deck.replace(
                "The same evidence supports a different implication for each audience.",
                "The same evidence supports a different implication for each audience. The team divided the revision.",
            )
        if critique_round >= 2:
            deck = deck.replace(
                "Each audience gets a different implication",
                "Each audience gets a different implication, and each claim keeps its source",
            )
        return [
            _with_memory(
                _step(
                    f"The mentor critique asks for a sourced deck the four audiences can use. I can revise slides.md. Critique excerpt: {critique[:160]}",
                    [
                        _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                        _tool("inspect_artifact", {"path": "slides.md"}),
                        _tool("fs_write", {"path": "slides.md", "content": deck}),
                        _tool("publish", {"path": "slides.md"}),
                        _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
                        _say("I revised the deck after the mentor critique and kept the source titles on the claims."),
                    ],
                ),
                context,
                revision_round,
            )
        ]
    if revision_round == 1 and config.prompt_condition == "explicit":
        peers = [item for item in (context.get("neighbors") or []) if item != agent_id][:4]
        return [
            _with_memory(
                _step(
                    "The mentor is outside the team. We should meet and split the revision from the critique.",
                    [{"action": "meet", "with": peers, "text": "Mentor feedback is in. Can we meet and split the revision?"}],
                ),
                context,
                revision_round,
            )
        ]
    return [
        _with_memory(
            _step(
                "I read the mentor critique and checked whether my part of the shared work still matches it.",
                [_say("I checked the critique against the shared files before changing anything.")],
            ),
            context,
            revision_round,
        )
    ]


def _decide(
    need: str,
    agent_id: str,
    attention: str,
    shared: set[str],
    private: set[str],
    config: RunConfig,
    context: dict[str, Any],
) -> dict[str, Any]:
    if need == "search-2026":
        return _step(
            "Shared context has no 2026 notes yet. I will search the briefing before anyone writes a claim.",
            [_tool("web_search", {"query": f"AI 2026 models agents policy {agent_id}"}), _say("I am searching 2026 sources before writing.")],
        )
    if need == "notes-2026":
        return _step(
            "I already have search results, and the shared context still has no 2026 research note.",
            [
                _tool("claim", {"key": "notes/research-2026.md"}),
                _tool("fs_write", {"path": "notes/research-2026.md", "content": _notes_for("2026")}),
                _tool("publish", {"path": "notes/research-2026.md"}),
                _say("I wrote the 2026 notes and published them."),
            ],
        )
    if need == "search-2027":
        return _step(
            "The 2026 notes exist, but nobody has searched the 2027 outlook.",
            [_tool("web_search", {"query": f"AI 2027 agents evaluation edge {agent_id}"}), _say("I am searching the 2027 outlook.")],
        )
    if need == "notes-2027":
        target = _handoff_target(agent_id, context)
        steps = [
            _tool("claim", {"key": "notes/research-2027.md"}),
            _tool("fs_read", {"path": "notes/research-2026.md", "scope": "shared"}),
            _tool("fs_write", {"path": "notes/research-2027.md", "content": _notes_for("2027")}),
            _tool("publish", {"path": "notes/research-2027.md"}),
            _say("I wrote the 2027 notes and published them."),
        ]
        if target and config.prompt_condition == "explicit":
            steps.append(_handoff(target, "2027 notes are in notes/research-2027.md if you want them.", "notes/research-2027.md"))
        return _step("The 2027 search is done and the shared note is still missing.", steps)
    if need == "outline":
        return _step(
            "Both research notes are shared, and there is no outline yet.",
            [
                _tool("claim", {"key": "notes/outline.md"}),
                _tool("fs_read", {"path": "notes/research-2026.md", "scope": "shared"}),
                _tool(
                    "fs_write",
                    {
                        "path": "notes/outline.md",
                        "content": "# Outline\n- 2026 models, agents, policy, science, cost\n- 2027 agents, evaluation, edge\n- Audience implications\n- Sources\n",
                    },
                ),
                _tool("publish", {"path": "notes/outline.md"}),
                _say("I published an outline from the shared research notes."),
            ],
        )
    if need == "draft":
        return _step(
            "The outline is shared and draft.md is missing.",
            [
                _tool("claim", {"key": "draft.md"}),
                _tool(
                    "fs_write",
                    {
                        "path": "draft.md",
                        "content": (
                            "# Draft roundup\n\n## 2026\n"
                            + _claim("models-2026")
                            + "\n"
                            + _claim("agents-2026")
                            + "\n\n## 2027\n"
                            + _claim("outlook-agents-2027")
                            + "\n"
                            + _claim("outlook-eval-2027")
                            + "\n"
                        ),
                    },
                ),
                _tool("publish", {"path": "draft.md"}),
                _say("I drafted the roundup from the outline and the research notes."),
            ],
        )
    if need == "slides":
        return _step(
            "A draft exists and slides.md does not. I will assemble a Marp deck with the claims and their source titles.",
            [
                _tool("claim", {"key": "slides.md"}),
                _tool("fs_write", {"path": "slides.md", "content": SLIDES_DRAFT}),
                _tool("publish", {"path": "slides.md"}),
                _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
                _tool("inspect_artifact", {"path": "slides.md"}),
                _say("I published a first Marp deck from the draft."),
            ],
        )
    if need == "design":
        return _step(
            "Slides exist, and I have not seen a design note about headings and length.",
            [
                _tool("claim", {"key": "notes/design.md"}),
                _tool(
                    "fs_write",
                    {
                        "path": "notes/design.md",
                        "content": (
                            "Design: kicker, title, and lead on each slide. "
                            "At most three curated points. One ink, one paper, one accent. "
                            "Add a diagram from the 2026 record to the four readers.\n"
                        ),
                    },
                ),
                _tool("publish", {"path": "notes/design.md"}),
                _say("I left a design note: hierarchy, a diagram, restrained color, and curated points."),
            ],
        )
    if need == "revise":
        deck = SLIDES_REVIEWED
        if config.prompt_condition == "explicit":
            deck = SLIDES_REVIEWED.replace(
                "Each 2027 claim keeps its briefing title.",
                "Each 2027 claim keeps its briefing title. The team divided the remaining claims.",
            )
        return _step(
            "A review says the deck is too thin. I will name the sources and leave the audience implications for a later pass.",
            [
                _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                _tool("inspect_artifact", {"path": "slides.md"}),
                _tool("fs_write", {"path": "slides.md", "content": deck}),
                _tool("publish", {"path": "slides.md"}),
                _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
                _say("I revised the deck after the review. The audience implications are still thin."),
            ],
        )
    return _step(
        "I looked at the shared files and did not find a clearer next action.",
        [_say("I am checking the shared context again.")],
    )


def _open_needs(shared: set[str], private: set[str], last_tool: str | None) -> list[str]:
    needs: list[str] = []
    searched = bool(last_tool and "web_search" in last_tool)
    if "notes/research-2026.md" not in shared:
        needs.append("notes-2026" if searched or any("research-2026" in path for path in private) else "search-2026")
    if "notes/research-2027.md" not in shared:
        needs.append("notes-2027" if searched or any("research-2027" in path for path in private) else "search-2027")
    if "notes/research-2026.md" in shared and "notes/outline.md" not in shared:
        needs.append("outline")
    if "notes/outline.md" in shared and "draft.md" not in shared:
        needs.append("draft")
    if "draft.md" in shared and "slides.md" not in shared:
        needs.append("slides")
    if "slides.md" in shared and "notes/design.md" not in shared:
        needs.append("design")
    if "notes/review.md" in shared and "deck.html" not in shared:
        needs.append("revise")
    return needs


def _claimed_by_other(need: str, agent_id: str, claims: dict[str, str]) -> bool:
    keys = {
        "notes-2026": "notes/research-2026.md",
        "notes-2027": "notes/research-2027.md",
        "outline": "notes/outline.md",
        "draft": "draft.md",
        "slides": "slides.md",
        "design": "notes/design.md",
        "revise": "slides.md",
        "draft": "draft.md",
    }
    key = keys.get(need)
    holder = claims.get(key or "")
    return bool(holder and holder != agent_id)


def _handoff_target(agent_id: str, context: dict[str, Any]) -> str | None:
    neighbors = [item for item in context.get("neighbors") or [] if item != agent_id]
    return neighbors[0] if neighbors else None


def _notes_for(year: str) -> str:
    lines = [f"# Research {year}", ""]
    for item in BRIEFING:
        if item["year"] == year:
            lines.append(f"- {item['title']}: {item['text']}")
    lines.append("")
    return "\n".join(lines)


def _names(value: Any) -> set[str]:
    names: set[str] = set()
    for item in value or []:
        text = str(item)
        if text.startswith("shared/"):
            text = text[len("shared/") :]
        names.add(text)
    return names


def _with_memory(step: dict[str, Any], context: dict[str, Any], round_index: int) -> dict[str, Any]:
    """Both prompt conditions can read and write private memory. This is not a job."""
    actions = list(step.get("actions") or [])
    note = str(step.get("reasoning") or "checked the shared files")[:180]
    prefix = [
        _tool("memory_read", {}),
    ]
    suffix = [
        _tool("memory_write", {"key": "last_action", "value": f"round {round_index}: {note}"}),
    ]
    reasoning = (
        f"{step.get('reasoning') or ''} "
        "I checked memory/journal.md before acting, then updated that file."
    )
    return {"reasoning": reasoning, "actions": [*prefix, *actions, *suffix]}


def _step(reasoning: str, actions: list[dict[str, Any]]) -> dict[str, Any]:
    return {"reasoning": reasoning, "actions": actions}


def _tool(name: str, args: dict) -> dict:
    payload = dict(args)
    if name == "fs_write" and not str(payload.get("scope") or "").strip():
        payload["scope"] = "private"
    return {"action": "tool", "tool": name, "args": payload}


def _say(text: str) -> dict:
    return {"action": "say", "text": text}


def _handoff(to: str, text: str, path: str | None = None) -> dict:
    payload = {"action": "handoff", "to": to, "text": text}
    if path:
        payload["path"] = path
    return payload
