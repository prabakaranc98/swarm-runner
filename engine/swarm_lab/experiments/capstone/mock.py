from __future__ import annotations

from swarm_lab.experiments.capstone.corpus import BRIEFING
from swarm_lab.harness.types import RunConfig

SLIDES_V1 = """---
marp: true
title: AI in 2026 and 2027
---

# AI in 2026 and a look at 2027

Team roundup

---

# 2026: models and agents

- Cheaper long-context models and stronger tool use
- Coding agents moved into multi-file edits
- Agent products added browsers, shells, and workspaces

---

# 2026: policy, cost, devices

- Incident reporting and eval cards spread
- Inference prices fell for small models
- On-device models improved on phones and laptops

---

# Look ahead: 2027

- Longer-horizon agents with audit trails
- Evaluation that scores process, not only answers
- Edge models take routine steps offline

---

# Sources

- Lab briefing pack: models-2026, agents-2026, policy-2026, outlook-agents-2027
"""

SLIDES_V2 = """---
marp: true
title: AI in 2026 and 2027
---

# AI in 2026 and a look at 2027

A team roundup of what changed in 2026 and what to watch in 2027.

---

# 2026: models and agents

- Cheaper long-context models and stronger tool use
- Open-weight systems closed part of the gap with closed APIs
- Coding agents moved from autocomplete into multi-file edits with tests
- Agent products added browsers, shells, and shared workspaces

---

# 2026: policy, science, and cost

- Governments pressed for incident reporting and model evaluations
- Safety work focused on tool abuse and keeping agents in a workspace
- Science copilots helped with literature maps
- Teams mixed cheap routers with a stronger model for hard steps

---

# Look ahead: 2027

- Longer-horizon agents that keep a workspace for days
- Handoffs across specialists, with a trail of tool calls
- Evaluation that scores who researched, who reviewed, and where a claim came from
- On-device models may take routine agent steps offline

---

# Still open

- Can a team self-organize with no manager?
- Robotics is still slower than software agents

---

# Sources

- Lab briefing: models-2026, agents-2026, policy-2026, science-2026, cost-2026
- Lab briefing: outlook-agents-2027, outlook-eval-2027, outlook-edge-2027
"""


def mock_plan(agent_index: int, config: RunConfig, round_index: int) -> list[dict]:
    """Scripted actions. Work emerges from behavior; prompts never assign these jobs."""
    explicit = config.prompt_condition == "explicit"
    n = config.n_agents
    idx = agent_index % max(n, 1)
    jobs = _jobs_for(n)
    job = jobs[idx]

    if job == "quiet":
        if round_index == 1:
            return [_say("Watching the workspace. I can pick up leftover notes.")]
        if explicit and round_index == min(6, config.rounds) and idx == n - 2:
            return [
                _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
                _say("I read the slides. The 2027 look-ahead is thin."),
            ]
        if round_index == config.rounds:
            return [_say("I stayed light this run.")]
        return [_say("Still here if a gap opens.")]
    if job == "lead":
        return _lead(explicit, round_index, config.rounds)
    if job == "research_2026":
        return _research(explicit, round_index, "2026", "notes/research-2026.md")
    if job == "research_2027":
        return _research(explicit, round_index, "2027", "notes/research-2027.md")
    if job == "outline":
        return _outline_write(explicit, round_index)
    if job == "draft":
        return _draft(explicit, round_index)
    if job == "slides":
        return _slides(explicit, round_index, config.rounds)
    if job == "review":
        return _review(explicit, round_index, config.rounds)
    if job == "design":
        return _design(explicit, round_index)
    return [_say("I will take whatever section is still open.")]


def _jobs_for(n_agents: int) -> list[str]:
    """Mock work pattern only. Live agents never see this list."""
    base = [
        "lead",
        "research_2026",
        "research_2027",
        "outline",
        "draft",
        "slides",
        "review",
        "design",
        "quiet",
        "quiet",
    ]
    if n_agents <= len(base):
        jobs = base[:n_agents]
        if "slides" not in jobs:
            jobs[-1] = "slides"
        if n_agents >= 3 and "research_2026" not in jobs:
            jobs[1] = "research_2026"
        return jobs
    extra = ["quiet"] * (n_agents - len(base))
    return base + extra


def _lead(explicit: bool, round_index: int, rounds: int) -> list[dict]:
    if round_index == 1:
        if explicit:
            return [
                _say("We need a 2026 roundup, a 2027 look-ahead, and a deck. I will keep the outline moving."),
                _tool("memory_write", {"key": "goal", "value": "2026 roundup, 2027 outlook, Marp deck"}),
            ]
        return [_say("Shared goal is a 2026 roundup and a 2027 look-ahead, ending in slides.")]
    if round_index == 2:
        return [
            {
                "action": "meet",
                "with": ["a001", "a003", "a005"],
                "text": "Can we meet for a minute? I want to see what notes exist and what is still open.",
            }
        ]
    if round_index == 3:
        return [
            _tool(
                "fs_write",
                {
                    "path": "notes/outline.md",
                    "content": "# Outline\n- 2026 models and agents\n- 2026 policy, science, cost\n- 2027 outlook\n- Sources\n",
                },
            ),
            _tool("publish", {"path": "notes/outline.md"}),
            _say("Outline is in notes/outline.md."),
            _handoff("a004", "Please draft from the outline and the research notes.", "notes/outline.md"),
        ]
    if explicit and round_index == rounds:
        return [
            _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
            _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
            _say("Deck rendered. Check deck.html and slides.md."),
        ]
    if round_index == rounds:
        return [_say("If slides.md is ready, someone should render the deck.")]
    return [_say("Keep going on the shared roundup.")]


def _research(explicit: bool, round_index: int, year: str, path: str) -> list[dict]:
    query = f"AI {year} agents models policy"
    notes = _notes_for(year)
    if round_index == 1:
        return [_tool("web_search", {"query": query}), _say(f"Searching {year} notes.")]
    if round_index == 2:
        return [
            _tool("fs_write", {"path": path, "content": notes}),
            _tool("publish", {"path": path}),
            _say(f"Wrote {path} and put it in the shared context."),
            _handoff("a003", f"{year} notes are in {path}.", path),
        ]
    if explicit and round_index == 4:
        return [_tool("memory_read", {"key": "goal"}), _say(f"{year} research is on disk.")]
    return [_say(f"{year} research is available.")]


def _outline_write(explicit: bool, round_index: int) -> list[dict]:
    if round_index == 2:
        return [_tool("fs_list", {"path": "notes", "scope": "shared"}), _say("Checking shared notes before an outline.")]
    if round_index == 3 and not explicit:
        return [
            _tool("fs_read", {"path": "notes/research-2026.md", "scope": "shared"}),
            _say("I can turn the 2026 notes into section heads."),
        ]
    if round_index == 4:
        return [_tool("bash", {"command": "ls notes", "scope": "shared"}), _say("Notes folder is filling in.")]
    return [_say("Outline can follow the research notes.")]


def _draft(explicit: bool, round_index: int) -> list[dict]:
    if round_index == 4:
        return [
            _tool("fs_read", {"path": "notes/outline.md", "scope": "shared"}),
            _tool(
                "fs_write",
                {
                    "path": "draft.md",
                    "content": (
                        "# Draft roundup\n\n## 2026\nModels, agents, policy, science, and cost.\n\n"
                        "## 2027\nLonger-horizon agents, evaluation, and edge models.\n"
                    ),
                },
            ),
            _tool("publish", {"path": "draft.md"}),
            _say("Draft is in draft.md."),
        ]
    if round_index == 5:
        return [
            _tool(
                "fs_write",
                {
                    "path": "draft.md",
                    "content": (
                        "# Draft roundup\n\n## 2026\nModels, agents, policy, science, and cost.\n"
                        "Sources: briefing pack.\n\n## 2027\nLonger-horizon agents, evaluation, "
                        "and edge models.\nSources: outlook briefing.\n"
                    ),
                },
            ),
            _tool("publish", {"path": "draft.md"}),
            _say("Revised draft.md with sources."),
        ]
    return [_say("Drafting from the notes.")]


def _slides(explicit: bool, round_index: int, rounds: int) -> list[dict]:
    start = 5 if explicit else min(6, max(2, rounds - 2))
    revise_at = max(start + 1, rounds - 1)
    if round_index == start:
        return [
            _tool("fs_write", {"path": "slides.md", "content": SLIDES_V1}),
            _tool("publish", {"path": "slides.md"}),
            _say("First Marp slides are in slides.md."),
        ]
    if round_index == revise_at or round_index == rounds:
        deck = SLIDES_V2 if explicit or round_index == rounds else SLIDES_V1
        return [
            _tool("fs_write", {"path": "slides.md", "content": deck}),
            _tool("publish", {"path": "slides.md"}),
            _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
            _say("Revised the deck and rendered Marp HTML."),
        ]
    return [_say("I can assemble slides once the draft is stable.")]


def _review(explicit: bool, round_index: int, rounds: int) -> list[dict]:
    if explicit and round_index == 6:
        return [
            _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
            _tool(
                "fs_write",
                {
                    "path": "notes/review.md",
                    "content": "Review: add 2026 science and cost; make 2027 evaluation concrete; keep sources.\n",
                },
            ),
            _tool("publish", {"path": "notes/review.md"}),
            _say("Review: 2027 evaluation is vague and 2026 science is missing."),
            _handoff("a005", "Please revise slides.md from notes/review.md.", "notes/review.md"),
        ]
    if not explicit and round_index == rounds:
        return [_say("The deck exists. A later pass could still tighten 2027.")]
    return [_say("I will review once slides land.")]


def _design(explicit: bool, round_index: int) -> list[dict]:
    if round_index == 5:
        return [
            _tool(
                "fs_write",
                {
                    "path": "notes/design.md",
                    "content": "Design: title slide, 2026, 2027, sources. Short bullets. Marp theme default.\n",
                },
            ),
            _tool("publish", {"path": "notes/design.md"}),
            _say("Design note: keep slides short, with a sources slide."),
        ]
    if explicit and round_index == 7:
        return [_tool("bash", {"command": "wc -l slides.md", "scope": "shared"}), _say("Checked slide length.")]
    return [_say("Watching layout and headings.")]


def _notes_for(year: str) -> str:
    lines = [f"# Research {year}", ""]
    for item in BRIEFING:
        if item["year"] == year:
            lines.append(f"- {item['title']}: {item['text']}")
    lines.append("")
    return "\n".join(lines)


SLIDES_V3 = """---
marp: true
title: AI in 2026 and 2027
---

# AI in 2026 and a look at 2027

For students, researchers, builders, and investors.

---

# 2026: models and agents

- Cheaper long-context models and stronger tool use
- Coding agents moved into multi-file edits with tests
- Agent products added browsers, shells, and shared workspaces

---

# 2026: policy, science, and cost

- Incident reporting and eval cards spread
- Science copilots helped with literature maps
- Teams mixed cheap routers with a stronger model for hard steps

---

# Look ahead: 2027

- Longer-horizon agents with audit trails
- Evaluation that scores process, not only answers
- Edge models take routine steps offline

---

# Students

- 2026: tool-using agents became normal study aids
- 2027: watch evaluation of process, not only answers

---

# Researchers

- 2026: literature maps and eval cards spread
- 2027: watch audit trails on longer-horizon agents

---

# Builders

- 2026: coding agents took multi-file edits
- 2027: watch on-device models for routine agent steps

---

# Investors

- 2026: inference prices fell for small models
- 2027: watch cost and risk as agents keep a workspace for days

---

# Sources

- Lab briefing: models-2026, agents-2026, policy-2026, science-2026, cost-2026
- Lab briefing: outlook-agents-2027, outlook-eval-2027, outlook-edge-2027
"""

SLIDES_V4 = SLIDES_V3.replace(
    "For students, researchers, builders, and investors.",
    "A sourced roundup for students, researchers, builders, and investors.",
).replace(
    "# Still open",
    "# Still open",
)


def mock_revision_plan(
    agent_index: int,
    config: RunConfig,
    critique_round: int,
    revision_round: int,
    critique: str,
) -> list[dict]:
    """Team response after mentor feedback. No assigned reviser."""
    n = config.n_agents
    idx = agent_index % max(n, 1)
    jobs = _jobs_for(n)
    job = jobs[idx]
    if revision_round == 1 and job == "slides":
        deck = SLIDES_V3 if critique_round == 1 else SLIDES_V4
        return [
            _tool("fs_write", {"path": "slides.md", "content": deck}),
            _tool("publish", {"path": "slides.md"}),
            _tool("marp_render", {"path": "slides.md", "scope": "shared"}),
            _say("I revised the deck after the mentor critique."),
        ]
    if revision_round == 1 and idx == 0:
        return [
            {
                "action": "meet",
                "with": [f"a{i:03d}" for i in range(1, min(n, 5))],
                "text": "Mentor feedback is in. Can we meet and split the revision?",
            }
        ]
    if revision_round == 2 and idx == 0:
        blog = assemble_blog(config, {}, revised=True)
        blog += (
            f"\n## After mentor critique {critique_round}\n\n"
            f"The mentor is not on the team. Feedback: {critique[:280]}\n"
            "The team revised the deck for students, researchers, builders, and investors.\n"
        )
        return [
            _tool("fs_write", {"path": "blog.md", "content": blog}),
            _tool("publish", {"path": "blog.md"}),
            _say("I updated the blog with what changed after the critique."),
        ]
    if revision_round == 2 and job == "review":
        return [
            _tool("fs_read", {"path": "slides.md", "scope": "shared"}),
            _say("I checked the revised slides against the mentor notes."),
        ]
    return [_say("I am working on the mentor notes from my side.")]


def mock_blog_plan(
    agent_index: int,
    config: RunConfig,
    follow_round: int,
    recap: dict,
) -> list[dict]:
    """Blog phase. Same agents, no assigned sections. Mock writes from the recap."""
    n = config.n_agents
    idx = agent_index % max(n, 1)
    agent_id = f"a{idx:03d}"
    if follow_round == 1:
        if idx == 0:
            others = [f"a{i:03d}" for i in range(1, min(n, 5))]
            return [
                {
                    "action": "meet",
                    "with": others,
                    "text": "The deck is done. Can we meet and write a blog about what each of us did?",
                }
            ]
        return [_say("I can write what I did and how the handoffs felt from my side.")]
    if follow_round == 2:
        note = _agent_blog_note(agent_id, recap)
        path = f"blog/{agent_id}.md"
        return [
            _tool("fs_write", {"path": path, "content": note}),
            _tool("publish", {"path": path}),
            _say(f"I published my notes in {path}."),
        ]
    if follow_round == 3:
        if idx == 0:
            blog = assemble_blog(config, recap)
            return [
                _tool("fs_write", {"path": "blog.md", "content": blog}),
                _tool("publish", {"path": "blog.md"}),
                _say("I assembled blog.md from the notes and the recap."),
            ]
        return [
            _tool("fs_read", {"path": f"blog/{agent_id}.md", "scope": "shared"}),
            _say("Checking that my note is in the shared context."),
        ]
    if follow_round == 4:
        if idx == min(4, n - 1):
            blog = assemble_blog(config, recap, revised=True)
            return [
                _tool("fs_read", {"path": "blog.md", "scope": "shared"}),
                _tool("fs_write", {"path": "blog.md", "content": blog}),
                _tool("publish", {"path": "blog.md"}),
                _say("I revised the blog so every agent, the plan, the split, the handoffs, and what emerged are named."),
            ]
        return [_say("The blog is up. I will read the shared draft.")]
    return [_say("Still here for the blog.")]


def _agent_blog_note(agent_id: str, recap: dict) -> str:
    work = {row.get("agent_id"): row for row in recap.get("work_split") or []}
    row = work.get(agent_id) or {}
    role = row.get("inferred_role") or "teammate"
    files = row.get("files_written") or 0
    messages = row.get("messages") or 0
    return (
        f"# {agent_id}\n\n"
        f"I worked as a teammate. Observed work looked like {role}. "
        f"I wrote {files} files and sent {messages} messages.\n"
    )


def assemble_blog(config: RunConfig, recap: dict, *, revised: bool = False) -> str:
    work = recap.get("work_split") or []
    writers = recap.get("writers") or []
    meetings = recap.get("meetings") or []
    subgoals = [item for item in recap.get("subgoals") or [] if not item.get("missing")]
    leaders = recap.get("leaders") or []
    free_riders = recap.get("free_riders") or []
    lines = [
        "# How this team made the AI 2026–2027 deck",
        "",
        "We started with one shared goal and no assigned roles. "
        "This blog says what each agent did, how we planned, how work was distributed, "
        "how we managed handoffs, and what emerged.",
        "",
        "## What each agent did",
        "",
    ]
    seen = {row.get("agent_id") for row in work}
    for index in range(config.n_agents):
        agent_id = f"a{index:03d}"
        row = next((item for item in work if item.get("agent_id") == agent_id), {})
        role = row.get("inferred_role") or "teammate"
        files = row.get("files_written") or 0
        messages = row.get("messages") or 0
        extra = ""
        if row.get("lead"):
            extra = " Lead activity showed up here."
        if row.get("free_ride"):
            extra = " Activity stayed light."
        lines.append(
            f"- {agent_id} acted as {role}, wrote {files} files, and sent {messages} messages.{extra}"
        )
        seen.discard(agent_id)
    lines.extend(["", "## How we planned", ""])
    if config.prompt_condition == "explicit":
        lines.append(
            "The prompt asked us to coordinate and divide the work, without naming jobs. "
            "Planning showed up in meetings, outline notes, and who picked up the next unfinished piece."
        )
    else:
        lines.append(
            "The prompt only hinted that a finished team result was useful. "
            "Planning emerged as agents searched, left notes, and answered what they heard."
        )
    if meetings:
        first = meetings[0]
        lines.append(
            f"{first.get('caller')} called a meeting with {', '.join(first.get('attendees') or [])}."
        )
    else:
        lines.append("No meeting was recorded; planning stayed in messages and files.")
    lines.extend(["", "## How work was distributed", ""])
    if writers:
        for row in writers[:16]:
            lines.append(f"- {row.get('path')} last written by {row.get('last_writer')}")
    else:
        lines.append("File authorship was thin; talk carried more of the work.")
    if leaders:
        lines.append("Lead activity concentrated on " + ", ".join(leaders) + ".")
    if free_riders:
        lines.append("Low activity: " + ", ".join(free_riders) + ".")
    lines.extend(["", "## How we managed handoffs", ""])
    lines.append(
        "Handoffs were agent-initiated. A teammate passed notes or a review and named who should take the next step. "
        "Nobody was assigned a standing handoff role."
    )
    lines.extend(["", "## What emerged", ""])
    if subgoals:
        for item in subgoals:
            lines.append(
                f"- {item.get('subgoal')} first appeared in round {item.get('first_round')} "
                f"via {item.get('started_by')}."
            )
    else:
        lines.append("Few named subgoals appeared in the traces.")
    if recap.get("deck_produced"):
        lines.append("A presentation emerged from the shared slides.")
    else:
        lines.append("A presentation did not clearly emerge.")
    if revised:
        lines.append("")
        lines.append("This revision keeps every agent named and the five questions answered.")
    lines.append("")
    return "\n".join(lines)


def _tool(name: str, args: dict) -> dict:
    return {"action": "tool", "tool": name, "args": args}


def _say(text: str) -> dict:
    return {"action": "say", "text": text}


def _handoff(to: str, text: str, path: str | None = None) -> dict:
    payload = {"action": "handoff", "to": to, "text": text}
    if path:
        payload["path"] = path
    return payload
