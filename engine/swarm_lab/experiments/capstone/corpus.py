from __future__ import annotations

# Lab briefing pack used when live search is unavailable or the run is in mock mode.
# Entries are study material for the coordination task, not a news archive.
BRIEFING: list[dict[str, str]] = [
    {
        "id": "models-2026",
        "title": "Frontier and open models in 2026",
        "year": "2026",
        "text": (
            "In 2026 labs shipped cheaper long-context models, stronger tool use, "
            "and open-weight systems that closed part of the gap with closed APIs. "
            "Coding agents moved from autocomplete into multi-file edits with tests."
        ),
    },
    {
        "id": "agents-2026",
        "title": "Agent products and swarms in 2026",
        "year": "2026",
        "text": (
            "2026 agent products added browsers, shells, and shared workspaces. "
            "Multi-agent teams became a common demo, but coordination failures "
            "and free-riding still showed up when roles were left unspecified."
        ),
    },
    {
        "id": "policy-2026",
        "title": "Policy, safety, and evaluation in 2026",
        "year": "2026",
        "text": (
            "Governments pressed for incident reporting and model evaluations. "
            "Labs published more eval cards. Safety work focused on tool abuse, "
            "prompt injection, and keeping agents inside a workspace."
        ),
    },
    {
        "id": "science-2026",
        "title": "Science, robotics, and devices in 2026",
        "year": "2026",
        "text": (
            "On-device models improved for phones and laptops. Lab robotics pilots "
            "used vision-language models for pick-and-place. Science copilots "
            "helped with literature maps more than with closed-loop discovery."
        ),
    },
    {
        "id": "cost-2026",
        "title": "Cost and infrastructure in 2026",
        "year": "2026",
        "text": (
            "Inference prices fell for small models. Teams mixed cheap routers "
            "with a stronger model for hard steps. Energy and datacenter buildout "
            "stayed a public constraint on how far agent fleets could scale."
        ),
    },
    {
        "id": "outlook-agents-2027",
        "title": "Look ahead: agents in 2027",
        "year": "2027",
        "text": (
            "A 2027 outlook is longer-horizon agents that keep a workspace for days, "
            "hand work across specialists, and show an audit trail of tool calls. "
            "The open question is whether teams self-organize without a manager."
        ),
    },
    {
        "id": "outlook-eval-2027",
        "title": "Look ahead: evaluation and trust in 2027",
        "year": "2027",
        "text": (
            "2027 evaluation is likely to score process, not only answers: who "
            "researched, who reviewed, and whether a claim can be traced to a source. "
            "Buyers will ask for revision history on generated decks and reports."
        ),
    },
    {
        "id": "outlook-edge-2027",
        "title": "Look ahead: edge and science in 2027",
        "year": "2027",
        "text": (
            "On-device models may take routine agent steps offline in 2027. "
            "Science tools could move from search to hypothesis lists that humans "
            "still have to check. Robotics remains slower than software agents."
        ),
    },
]


def search_briefing(query: str, *, limit: int = 4) -> list[dict[str, str]]:
    tokens = [token for token in query.lower().replace("/", " ").split() if len(token) > 2]
    scored: list[tuple[int, dict[str, str]]] = []
    for item in BRIEFING:
        haystack = f"{item['title']} {item['text']} {item['year']}".lower()
        score = sum(1 for token in tokens if token in haystack)
        if "2027" in query and item["year"] == "2027":
            score += 2
        if "2026" in query and item["year"] == "2026":
            score += 2
        if score:
            scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    chosen = [item for _, item in scored[:limit]]
    if not chosen:
        chosen = BRIEFING[:limit]
    return chosen
