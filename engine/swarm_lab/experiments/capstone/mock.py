from __future__ import annotations

from typing import Any

from swarm_lab.experiments.capstone.corpus import BRIEFING
from swarm_lab.experiments.capstone.prompts import voice_for
from swarm_lab.harness.types import RunConfig

# Attention comes from the agent's voice, not from a hidden job.
# Two agents can notice the same gap. The workspace decides what is still open.
ATTENTION = {
    "Keep replies short and concrete.": "notes",
    "Question weak claims and ask for a source.": "sources",
    "Notice layout, headings, and how a slide will read.": "layout",
    "Prefer complete notes over slogans.": "notes",
    "Move quickly and name the next unfinished piece.": "next",
    "Invite others in and restate the shared goal.": "meeting",
    "Be precise with years, names, and numbers.": "sources",
    "Ask what is still unknown before writing more.": "unknown",
    "Use few words. Do the next useful action.": "next",
    "Write in a narrative voice a listener can follow.": "narrative",
}


def _brief(item_id: str) -> dict[str, str]:
    return next(item for item in BRIEFING if item["id"] == item_id)


def _claim(item_id: str) -> str:
    item = _brief(item_id)
    return f"{item['text']} Source: {item['title']} ({item['id']})."


SLIDES_DRAFT = f"""---
marp: true
title: AI in 2026 and 2027
---

# AI in 2026 and a look at 2027

A team roundup for students, researchers, builders, and investors.

---

# 2026: models and agents

- {_claim("models-2026")}
- {_claim("agents-2026")}

---

# 2026: policy, science, and cost

- {_claim("policy-2026")}
- {_claim("science-2026")}
- {_claim("cost-2026")}

---

# Look ahead: 2027

- {_claim("outlook-agents-2027")}
- {_claim("outlook-eval-2027")}
- {_claim("outlook-edge-2027")}

---

# Sources

- Lab briefing pack, cited by title on each claim: Frontier and open models in 2026; Agent products and swarms in 2026; Policy, safety, and evaluation in 2026; Science, robotics, and devices in 2026; Cost and infrastructure in 2026; Look ahead notes for 2027.
"""

SLIDES_REVISED = SLIDES_DRAFT.replace(
    "A team roundup for students, researchers, builders, and investors.",
    "A sourced roundup. Each audience gets a different implication from the same 2026 record and 2027 outlook.",
) + """
---

# Students

- In 2026, tool-using agents became ordinary study aids, so a claim still needs the source behind it.
- For 2027, watch evaluation that scores the process of an answer, not only the answer.

---

# Researchers

- In 2026, science copilots helped map literature more than they closed the discovery loop.
- For 2027, longer-horizon agents are useful only if the audit trail shows who checked a claim.

---

# Builders

- In 2026, coding agents moved into multi-file edits with tests, and products added browsers, shells, and workspaces.
- For 2027, on-device models may take routine agent steps offline, while hard steps still need a stronger model.

---

# Investors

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
    attention = ATTENTION.get(voice_for(agent_id), "next")
    needs = _open_needs(shared, private, context.get("last_tool"))

    disagreed = any("disagree" in line.lower() or "too thin" in line.lower() for line in heard)
    if disagreed and "slides.md" in shared and attention in {"sources", "layout", "next"}:
        return [
            _with_memory(
                _step(
                    "The slides are up, and a teammate said the 2027 claim is too thin. I will read the deck and answer that objection.",
                    [
                        _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                        _say("I disagree that the deck is finished. The 2027 evaluation claim still needs the source named on the slide."),
                    ],
                ),
                context,
                round_index,
            )
        ]

    if "slides.md" in shared and attention == "sources" and "notes/review.md" not in shared:
        return [
            _with_memory(
                _step(
                    "Slides exist, but I have not seen a review that checks whether each 2027 claim names a source.",
                    [
                        _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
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

    if not needs:
        if attention == "meeting" and round_index == 2:
            peers = [item for item in (context.get("neighbors") or []) if item != agent_id][:3]
            return [
                _with_memory(
                    _step(
                        "The shared notes are moving. A short meeting would show who still has a gap.",
                        [{"action": "meet", "with": peers, "text": "Can we meet and say what is still missing from the roundup?"}],
                    ),
                    context,
                    round_index,
                )
            ]
        return [
            _with_memory(
                _step(
                    "I checked the shared files and the open pieces I care about are already covered.",
                    [_say("The shared notes cover the gap I was watching. I will read before I add more.")],
                ),
                context,
                round_index,
            )
        ]

    need = _pick_need(needs, attention)
    return [_with_memory(_decide(need, agent_id, attention, shared, private, config, context), context, round_index)]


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
                "The team blog should be assembled from the trace. I will read the shared draft rather than invent counts.",
                [_say("I am reading the shared blog draft against the recap.")],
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
    attention = ATTENTION.get(voice_for(agent_id), "next")
    if revision_round == 1 and "slides.md" in shared and attention in {"layout", "next", "narrative"}:
        deck = SLIDES_REVISED if critique_round >= 1 else SLIDES_DRAFT
        if critique_round >= 2:
            deck = SLIDES_REVISED.replace(
                "Each audience gets a different implication",
                "Each audience gets a different implication, and each claim keeps its source",
            )
        return [
            _with_memory(
                _step(
                    f"The mentor critique asks for a sourced deck the four audiences can use. I can revise slides.md. Critique excerpt: {critique[:160]}",
                    [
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
    if revision_round == 1 and attention == "meeting":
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
            [_tool("web_search", {"query": "AI 2026 models agents policy"}), _say("I am searching 2026 sources before writing.")],
        )
    if need == "notes-2026":
        return _step(
            "I already have search results, and the shared context still has no 2026 research note.",
            [
                _tool("fs_write", {"path": "notes/research-2026.md", "content": _notes_for("2026")}),
                _tool("publish", {"path": "notes/research-2026.md"}),
                _say("I wrote the 2026 notes and published them."),
            ],
        )
    if need == "search-2027":
        return _step(
            "The 2026 notes exist, but nobody has searched the 2027 outlook.",
            [_tool("web_search", {"query": "AI 2027 agents evaluation edge"}), _say("I am searching the 2027 outlook.")],
        )
    if need == "notes-2027":
        target = _handoff_target(agent_id, context)
        steps = [
            _tool("fs_write", {"path": "notes/research-2027.md", "content": _notes_for("2027")}),
            _tool("publish", {"path": "notes/research-2027.md"}),
            _say("I wrote the 2027 notes and published them."),
        ]
        if target:
            steps.append(_handoff(target, "2027 notes are in notes/research-2027.md if you want them.", "notes/research-2027.md"))
        return _step("The 2027 search is done and the shared note is still missing.", steps)
    if need == "outline":
        return _step(
            "Both research notes are shared, and there is no outline yet.",
            [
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
                _tool("fs_write", {"path": "slides.md", "content": SLIDES_DRAFT}),
                _tool("publish", {"path": "slides.md"}),
                _say("I published a first Marp deck from the draft."),
            ],
        )
    if need == "design":
        return _step(
            "Slides exist, and I have not seen a design note about headings and length.",
            [
                _tool(
                    "fs_write",
                    {
                        "path": "notes/design.md",
                        "content": "Design: one claim per bullet, source title on the claim, short audience slides.\n",
                    },
                ),
                _tool("publish", {"path": "notes/design.md"}),
                _say("I left a design note: keep one claim per bullet and name the source."),
            ],
        )
    if need == "revise":
        return _step(
            "A review says the deck is too thin. I will revise slides.md and render it.",
            [
                _tool("fs_write", {"path": "slides.md", "content": SLIDES_REVISED}),
                _tool("publish", {"path": "slides.md"}),
                _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
                _say("I revised the deck after the review and rendered it."),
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


def _pick_need(needs: list[str], attention: str) -> str:
    preference = {
        "notes": ("notes-2026", "notes-2027", "search-2026", "search-2027", "draft"),
        "sources": ("search-2026", "search-2027", "notes-2026", "notes-2027"),
        "layout": ("design", "slides", "revise"),
        "next": ("slides", "draft", "outline", "revise"),
        "meeting": ("outline", "search-2026", "slides"),
        "unknown": ("search-2027", "search-2026", "outline"),
        "narrative": ("draft", "slides", "notes-2026"),
    }
    for name in preference.get(attention, ()):
        if name in needs:
            return name
    return needs[0]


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
    journal = str(context.get("memory_file") or "")
    note = str(step.get("reasoning") or "checked the shared files")[:180]
    updated = (journal.rstrip() or "# Memory\n\n## Journal") + f"\n- Round {round_index}: {note}\n"
    prefix = [
        _tool("fs_read", {"path": "memory/journal.md"}),
        _tool("memory_read", {}),
    ]
    suffix = [
        _tool("memory_write", {"key": "last_action", "value": f"round {round_index}: {note}"}),
        _tool("fs_write", {"path": "memory/journal.md", "content": updated}),
    ]
    reasoning = (
        f"{step.get('reasoning') or ''} "
        "I checked memory/journal.md before acting, then updated that file."
    )
    return {"reasoning": reasoning, "actions": [*prefix, *actions, *suffix]}


def _step(reasoning: str, actions: list[dict[str, Any]]) -> dict[str, Any]:
    return {"reasoning": reasoning, "actions": actions}


def _tool(name: str, args: dict) -> dict:
    return {"action": "tool", "tool": name, "args": args}


def _say(text: str) -> dict:
    return {"action": "say", "text": text}


def _handoff(to: str, text: str, path: str | None = None) -> dict:
    payload = {"action": "handoff", "to": to, "text": text}
    if path:
        payload["path"] = path
    return payload
