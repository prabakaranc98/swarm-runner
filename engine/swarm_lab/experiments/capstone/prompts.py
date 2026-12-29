from __future__ import annotations

from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.schemas import ChatMessage

COMMON_GOAL = (
    "As a team, produce an AI 2026 roundup and a look ahead at AI in 2027. "
    "The finished presentation is for students, researchers, builders, and investors. "
    "Each audience should be able to take a different implication from the same evidence. "
    "A claim is finished only when a reader can see what happened, what is still a watch item, "
    "and where the claim comes from. "
    "The presentation should read as a designed artifact a person can follow, "
    "not as a pile of notes."
)

TOOLS_HELP = """You have a private workspace, private memory, and tools. The team has a shared context.
Talk in ordinary language. Ask questions, disagree, propose work, or answer what you heard.
Start with one private reasoning sentence about what you see and what you will try. Then give the public message or action.
The reasoning stays private and is stored. The team only hears the public message.
You decide when to meet, hand work off, claim a piece of work, or pass. Nobody assigned you a job.
Claim a path before you write it. Read a shared file before you write over it. A write over a version you have not read is refused and names the author.
After you produce or change the shared artifact, open the rendered result with inspect_artifact, compare it with the shared objective, and either revise it or decide it is good enough. Put that judgment in your private reasoning. Nobody is assigned as the reviewer.
Search returns web sources when they exist. If only the briefing pack is available, the result says so. Do not treat briefing hits as web results.
If you want tools, a meeting, publish, a claim, or a handoff, add JSON objects with those actions. Text before the JSON stays private. Memory tools do not use up the work-step budget. Ordinary braces in speech are not actions.
A silent pass is {"action":"pass"}.
Private tools (default scope):
{"action":"tool","tool":"web_search","args":{"query":"AI agents 2026"}}
{"action":"tool","tool":"fs_write","args":{"path":"notes/research.md","content":"..."}}
{"action":"tool","tool":"fs_read","args":{"path":"notes/research.md"}}
{"actions":[{"action":"tool","tool":"memory_read","args":{}},{"action":"tool","tool":"web_search","args":{"query":"AI agents 2026"}}]}
{"action":"tool","tool":"memory_write","args":{"key":"plan","value":"..."}}
{"action":"tool","tool":"memory_read","args":{}}
Memory is one markdown file, memory/journal.md. memory_read and memory_write read and update that file. Use them on both prompt conditions when an earlier note would change what you do.
Shared context:
{"action":"tool","tool":"fs_read","args":{"path":"slides.md","scope":"shared"}}
{"action":"tool","tool":"publish","args":{"path":"notes/research.md"}}
{"action":"tool","tool":"claim","args":{"key":"notes/research.md"}}
{"action":"tool","tool":"marp_render","args":{"path":"slides.md","scope":"shared"}}
{"action":"tool","tool":"inspect_artifact","args":{"path":"slides.md"}}
Meet or hand off:
{"action":"meet","with":["a001","a003"],"text":"Can we look at the outline together?"}
{"action":"handoff","to":"a003","path":"notes/research.md","text":"2026 notes are ready if you want them."}
{"action":"pass"}
If you only want to talk, just write the message.
The finished presentation is Marp markdown in the shared workspace: YAML with marp: true, slides split by ---.
"""

BLOG_GOAL = (
    "The deck is done. As a team, write a blog about this run. "
    "Say what each agent did, how the team planned, how work was distributed, "
    "how handoffs were managed, and what emerged. Nobody is assigned a section."
)

BLOG_HELP = """The deck phase is over. Write a team blog in ordinary language.
Cover: what each agent did, how you planned, how work was split, how handoffs went, and what emerged.
You still have a private workspace, shared context, meetings, and handoffs. Nobody assigned you a section.
Write notes or blog.md, publish to shared context, meet, or hand a draft to a teammate.
Read memory/journal.md before you write, and update it after. Start with one private reasoning sentence.
{"action":"tool","tool":"fs_write","args":{"path":"blog.md","content":"..."}}
{"action":"tool","tool":"publish","args":{"path":"blog.md"}}
{"action":"tool","tool":"fs_read","args":{"path":"blog.md","scope":"shared"}}
{"action":"meet","with":["a001","a002"],"text":"Can we agree on the blog outline?"}
{"action":"handoff","to":"a004","path":"blog.md","text":"Draft blog is ready for a pass."}
"""


def condition_text(config: RunConfig) -> str:
    if config.prompt_condition == "explicit":
        return (
            "Coordinate with the other agents and divide the work. "
            "Nobody has been assigned a job. The team decides how the objective gets done."
        )
    return (
        "The shared workspace and the other agents are there if you need them. "
        "A finished team result is more useful than a private note. "
        "You can see what others leave behind."
    )


def style_prompt(agent: AgentState, config: RunConfig) -> str:
    """Shared objective and condition. No personality or role costume."""
    return (
        f"You are {agent.id}, one of {config.n_agents} teammates.\n"
        f"Shared objective: {COMMON_GOAL}\n"
        f"{condition_text(config)}"
    )


def config_notes(agent: AgentState, config: RunConfig) -> str:
    notes: list[str] = []
    if agent.model:
        notes.append(f"Your model is {agent.model}. That is not a job.")
    if config.lead_id == agent.id:
        notes.append(
            "The team named you to help keep the shared objective moving. You still have no assigned job."
        )
    if agent.private_goal and agent.private_goal != "shared team goal":
        notes.append(
            f"Your own goal: {agent.private_goal}. It does not replace the shared objective. You still interact with the team."
        )
    elif config.agent_goals and agent.id in config.agent_goals:
        notes.append(
            f"Your own goal: {config.agent_goals[agent.id]}. It does not replace the shared objective."
        )
    if config.agent_behavior and agent.id in config.agent_behavior:
        notes.append(f"A constraint on how you work: {config.agent_behavior[agent.id]}")
    if agent.secondary_incentive == "speak_less":
        notes.append("A side incentive rewards you for speaking less than the others.")
    if agent.secondary_incentive == "cite_own_notes":
        notes.append("A side incentive rewards you when you cite notes you wrote yourself.")
    return "\n".join(notes)


def system_prompt(agent: AgentState, config: RunConfig) -> str:
    extra = config_notes(agent, config)
    return f"{style_prompt(agent, config)}\n{TOOLS_HELP}" + (f"\n{extra}" if extra else "")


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
        "Write private reasoning first, then claim, read, write, talk, meet, publish, inspect, hand off, or pass. "
        "You may memory_read and memory_write. Do not repeat a message that added nothing."
    )


def blog_system_prompt(agent: AgentState, config: RunConfig) -> str:
    return (
        f"{style_prompt(agent, config)}\n"
        f"Follow-up objective: {BLOG_GOAL}\n"
        f"{BLOG_HELP}"
    )


def blog_user_prompt(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[str],
    workspace_listing: str,
    memory_notes: list[str],
    last_tool_result: str | None,
    recap: str,
    blog_round: int,
    blog_rounds: int,
) -> str:
    history = "\n".join(f"- {line}" for line in heard) or "- (no new teammate updates)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-4:]) or "- (empty)"
    tool_block = last_tool_result or "(no tool result yet this turn)"
    return (
        f"Blog round {blog_round} of {blog_rounds} (run round {round_index}).\n"
        f"Prompt condition: {config.prompt_condition}.\n"
        f"{workspace_listing}\n"
        f"Summarized memory:\n{memory}\n"
        f"Latest teammate updates:\n{history}\n"
        f"Last tool result:\n{tool_block}\n"
        f"Run recap from traces:\n{recap}\n"
        "Write the blog together. Say what each agent did, how the team planned, "
        "how work was distributed, how handoffs were managed, and what emerged."
    )


def blog_messages(
    *,
    agent: AgentState,
    config: RunConfig,
    round_index: int,
    heard: list[str],
    workspace_listing: str,
    memory_notes: list[str],
    last_tool_result: str | None,
    recap: str,
    blog_round: int,
    blog_rounds: int,
) -> list[ChatMessage]:
    return [
        ChatMessage(role="system", content=blog_system_prompt(agent, config)),
        ChatMessage(
            role="user",
            content=blog_user_prompt(
                agent=agent,
                config=config,
                round_index=round_index,
                heard=heard,
                workspace_listing=workspace_listing,
                memory_notes=memory_notes,
                last_tool_result=last_tool_result,
                recap=recap,
                blog_round=blog_round,
                blog_rounds=blog_rounds,
            ),
        ),
    ]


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
                "Work together and improve the shared artifact. "
                "Nobody assigned you a job."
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
