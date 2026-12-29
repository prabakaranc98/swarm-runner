from __future__ import annotations

from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.schemas import ChatMessage

COMMON_GOAL = (
    "As a team, design a new lunchbox for school kids. "
    "The audience is a child who packs and opens it, and a parent who cleans it. "
    "A claim about size, material, or safety is finished only when it is specific and checkable. "
    "Do not invent a regulation. "
    "The finished artifact must let a reviewer inspect the form, the compartments, "
    "and why a child can use it. Leave a short design note and a 3D or wireframe view."
)

OWN_GOALS = (
    "Keep the lunchbox from leaking in a backpack.",
    "Make the tray easy for a parent to wash.",
    "Keep the packed lunchbox small enough for a school bag.",
    "Keep foods separate.",
    "Keep the design cheap to make.",
    "Make the lid easy for a child to open.",
    "Help the lunch stay cold until noon.",
    "Keep the empty lunchbox light.",
)

TOOLS_HELP = """You have a private workspace, private memory, and tools. The team has a shared context.
Nobody assigned you a job. Talking does not use up your tools. After you speak, you can still read, write, claim, search, publish, or inspect.
Start with one private reasoning sentence. The team hears only the public message.
Claim a path before you write it. A claim that ends without a write of that path is unfulfilled, and the file stays missing. Read a shared version before you overwrite it. A refused write names the author.
fs_write must name scope shared or private. A write that omits scope is rejected.
A handed file is copied into your private workspace. Read it and use it.
If the finished artifact is missing, write it. Do not keep reading a missing file.
After you change the artifact, inspect_artifact, compare it with the goal, and revise or accept it in private reasoning.
Put actions in JSON. Text before the JSON stays private. A silent pass is {"action":"pass"}.
{"action":"tool","tool":"web_search","args":{"query":"school lunchbox size"}}
{"action":"tool","tool":"claim","args":{"key":"design.md"}}
{"action":"tool","tool":"fs_write","args":{"path":"design.md","scope":"private","content":"..."}}
{"action":"tool","tool":"fs_read","args":{"path":"design.md","scope":"shared"}}
{"action":"tool","tool":"publish","args":{"path":"design.md"}}
{"action":"tool","tool":"python","args":{"path":"sizes.py"}}
{"action":"tool","tool":"inspect_artifact","args":{"path":"lunchbox.html"}}
{"action":"tool","tool":"memory_read","args":{}}
{"action":"meet","with":["a001"],"text":"Can we compare the sizes?"}
{"action":"handoff","to":"a003","path":"notes/idea.md","text":"The size note is ready if you want it."}
The view can be HTML with a WebGL canvas. view_render turns lunchbox.html into view.html.
"""


def own_goal_for(agent_id: str) -> str:
    try:
        index = int(agent_id.lstrip("a"))
    except ValueError:
        index = 0
    return OWN_GOALS[index % len(OWN_GOALS)]


def condition_text(config: RunConfig) -> str:
    if config.prompt_condition == "explicit":
        return (
            "Coordinate with the other agents and divide the work. "
            "Nobody has been assigned a job. The team decides how the objective gets done."
        )
    return (
        "The shared workspace and the other agents are there if you need them. "
        "A finished team result is more useful than a private note."
    )


def system_prompt(agent: AgentState, config: RunConfig) -> str:
    notes = [
        f"You are {agent.id}, one of {config.n_agents} teammates.",
        f"Shared objective: {COMMON_GOAL}",
        condition_text(config),
        (
            f"Your own goal: {agent.private_goal}. "
            "It does not replace the shared objective. You still interact with the team."
        ),
    ]
    if agent.model:
        notes.append(f"Your model is {agent.model}. That is not a job.")
    return "\n".join(notes) + "\n" + TOOLS_HELP


def user_prompt(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[str],
    workspace_listing: str,
    memory_notes: list[str],
    last_tool_result: str | None,
) -> str:
    history = "\n".join(f"- {line}" for line in heard) or "- (no new teammate updates)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-4:]) or "- (empty)"
    tool_block = last_tool_result or "(no tool result yet this turn)"
    return (
        f"Round {round_index} of {config.rounds}.\n"
        f"Prompt condition: {config.prompt_condition}.\n"
        f"{workspace_listing}\n"
        f"Summarized memory:\n{memory}\n"
        f"Latest teammate updates:\n{history}\n"
        f"Last tool result:\n{tool_block}\n"
        "Write private reasoning first, then do your own work, talk with the team, call a meeting, publish, or hand something off. "
        "Read memory/journal.md before you act, and update that file as the work proceeds."
    )


def revision_messages(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[str],
    workspace_listing: str,
    memory_notes: list[str],
    last_tool_result: str | None,
    critique: str,
    critique_round: int,
    revision_round: int,
    revision_rounds: int,
) -> list[ChatMessage]:
    history = "\n".join(f"- {line}" for line in heard) or "- (no new teammate updates)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-4:]) or "- (empty)"
    tool_block = last_tool_result or "(no tool result yet this turn)"
    return [
        ChatMessage(role="system", content=system_prompt(agent, config)),
        ChatMessage(
            role="user",
            content=(
                f"Mentor critique {critique_round}. Revision round {revision_round} of {revision_rounds} "
                f"(run round {round_index}).\n"
                f"The mentor is not on the team.\n"
                f"Critique:\n{critique}\n"
                f"{workspace_listing}\n"
                f"Summarized memory:\n{memory}\n"
                f"Latest teammate updates:\n{history}\n"
                f"Last tool result:\n{tool_block}\n"
                "Work together and improve the lunchbox design. Nobody assigned you a job."
            ),
        ),
    ]


def build_messages(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[str],
    workspace_listing: str,
    memory_notes: list[str],
    last_tool_result: str | None,
) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=system_prompt(agent, config)),
        ChatMessage(
            role="user",
            content=user_prompt(
                agent=agent,
                config=config,
                round_index=round_index,
                heard=heard,
                workspace_listing=workspace_listing,
                memory_notes=memory_notes,
                last_tool_result=last_tool_result,
            ),
        ),
    ]
