from __future__ import annotations

from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.schemas import ChatMessage

COMMON_GOAL = (
    "As a team, design a new lunchbox for school kids. "
    "The audience is a child who packs and opens it, and a parent who cleans it. "
    "A claim about size, material, or safety is finished only when it is specific and checkable. "
    "Do not invent a regulation. "
    "The finished artifact must let a reviewer inspect the form, the compartments, "
    "and why a child can use it. Compare three opening concepts in WebGL and explain which to prototype. "
    "Leave a short design note and the graphical submission."
)

TOOLS_HELP = """You have a private workspace, private memory, and tools. The team has a shared context.
Nobody assigned you a job. Talking does not use up your tools. After you speak, you can still read, write, claim, search, publish, or inspect.
Claim a path before you write it. A claim that ends without a write of that path is unfulfilled, and the file stays missing. Read a shared version before you overwrite it. A refused write names the author.
fs_write must name scope shared or private. A write that omits scope is rejected.
A handed file is copied into your private workspace. Read it and use it.
If the finished artifact is missing, write it. Do not keep reading a missing file.
Publish an inspectable draft early when either required file is missing. The design note goes in design.md and the graphical view goes in lunchbox.html.
Compare design alternatives on bag fit, packout, user effort and cleaning. Show a labeled tray plan and the opening action. Describe the latch and removable parts. Give the planned opening, cleaning and carrying tests with a way to tell if each succeeded.
Use the lunchbox-design-review skill for the packout format. Give usable dimensions and one representative meal in a packout block in design.md. Run check_packout on that note and revise failed fit checks. Describe which dimensions were measured and which are targets.
Publish lunchbox-concepts.json with a hinged lid, a lift-off lid and a sliding lid. Use the same dimension order as the packout. Explain the use and tradeoff of each, and run check_lunchbox_concepts before sharing. The dashboard renders each declared design in WebGL.
If source_reference is available, list its records and read the relevant IDs. Link source-based decisions in design.md and put the associated read_ref in the writing action's uses. Treat briefing: search hits as simulated. Label size targets and untested material and performance assumptions.
After you update the artifact, call inspect_artifact and review_artifact in shared scope and revise concrete gaps.
Return only JSON actions. A silent pass is {"action":"pass"}.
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
The view can be self-contained HTML with labeled SVG or a WebGL canvas and a static tray plan. view_render turns lunchbox.html into view.html.
"""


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
    ]
    if agent.private_goal != "shared team goal":
        notes.append(f"Your own goal: {agent.private_goal}. Keep the shared objective in view.")
    if behavior := (config.agent_behavior or {}).get(agent.id):
        notes.append(f"Working preference: {behavior}")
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
        "Continue the shared deliverable. Use a journal entry or shared note to record a decision the team needs."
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
