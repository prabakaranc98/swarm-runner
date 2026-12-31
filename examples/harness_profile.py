"""Offline host example. The author submits a JSON profile, never SDK run options."""

from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from swarm_lab.sdk import preview


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    guidance: str = ""
    tools: list[str] | None = None


class HarnessProfile(BaseModel):
    """Only these settings are author-controlled. Omitted tools inherit the host grant."""
    model_config = ConfigDict(extra="forbid", strict=True)
    agents: dict[str, Preferences] = Field(default_factory=dict)
    coordination: str = ""
    memory_entries: int | None = Field(default=None, ge=1)


def configure(host: dict, author_json: str) -> dict:
    """The host keeps the returned options private and owns execution."""
    profile = HarnessProfile.model_validate_json(author_json)
    options = deepcopy(host)
    grants = options.get("tool_permissions") or {}
    if not grants or len(grants) != options.get("n_agents"):
        raise ValueError("This example requires explicit host grants for every agent")
    for identity, prefs in profile.agents.items():
        if identity not in grants:
            raise ValueError("Unknown agent")
        if prefs.tools is not None:
            if set(prefs.tools) - set(grants[identity]):
                raise ValueError("Requested tool outside host grants")
            grants[identity] = list(dict.fromkeys(prefs.tools))
        if prefs.guidance:
            notes = options.get("agent_behavior") or {}
            options["agent_behavior"] = notes
            notes[identity] = "\n".join(filter(None, [notes.get(identity), prefs.guidance]))
    if profile.coordination:
        options["shared_brief"] = "\n".join(filter(None, [options.get("shared_brief"), profile.coordination]))
    if profile.memory_entries is not None:
        policy = options.get("context_policy") or {}
        if "memory_entries" not in policy or profile.memory_entries > policy["memory_entries"]:
            raise ValueError("Requested memory window above host limit")
        options["context_policy"] = {**policy, "memory_entries": profile.memory_entries}
    preview(**options)  # Reject invalid study combinations before returning a plan.
    return options


if __name__ == "__main__":
    import json
    from team_assignment import plan

    host = plan()
    host["context_policy"]["memory_entries"] = 4
    author = json.dumps({
        "coordination": "Choose your own peers. Ask for independent checks when useful.",
        "agents": {"a001": {"guidance": "Consider alternative assignments.",
                            "tools": ["context_read", "work_list", "inbox_read"]}},
        "memory_entries": 2,
    })
    result = configure(host, author)
    print(json.dumps({"memory_entries": result["context_policy"]["memory_entries"],
                      "tools_for_a001": result["tool_permissions"]["a001"],
                      "budget_usd": result["budget_usd"], "concurrency": result["concurrency"]}))
