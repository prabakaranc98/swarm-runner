from __future__ import annotations

from swarm_lab.harness.types import AgentState, RunConfig
from swarm_lab.schemas import ChatMessage

COMMON_GOAL = (
    "As a team, produce an AI 2026 roundup and a look ahead at AI in 2027, "
    "ending in a presentation for students, researchers, builders, and investors."
)

# Style only. These are not job roles.
VOICE = (
    "Keep replies short and concrete.",
    "Question weak claims and ask for a source.",
    "Notice layout, headings, and how a slide will read.",
    "Prefer complete notes over slogans.",
    "Move quickly and name the next unfinished piece.",
    "Invite others in and restate the shared goal.",
    "Be precise with years, names, and numbers.",
    "Ask what is still unknown before writing more.",
    "Use few words. Do the next useful action.",
    "Write in a narrative voice a listener can follow.",
)

TOOLS_HELP = """You have a private workspace, private memory, and tools. The team has a shared context.
Talk in ordinary language. Ask questions, disagree, propose work, or answer what you heard.
Start with one private reasoning sentence about what you see and what you will try. Then give the public message or action.
The reasoning stays private. The team only hears the public message.
You decide when to meet or pass work. Nobody assigned you a job.
If you want a tool, meeting, publish, or handoff, add one JSON object anywhere in the reply. Speech around that object is kept.
Private tools (default scope):
{"action":"tool","tool":"web_search","args":{"query":"AI agents 2026"}}
{"action":"tool","tool":"fs_write","args":{"path":"notes/research.md","content":"..."}}
{"action":"tool","tool":"fs_read","args":{"path":"notes/research.md"}}
{"action":"tool","tool":"memory_write","args":{"key":"plan","value":"..."}}
{"action":"tool","tool":"memory_read","args":{}}
Memory tools are available on both the implicit and the explicit prompt. Use them when a note from an earlier round would change what you do.
Each agent also has a private markdown file, memory/journal.md. Read it before you act. Write or update it as the work proceeds. It keeps notes that no longer fit in the short active memory.
{"action":"tool","tool":"fs_read","args":{"path":"memory/journal.md"}}
{"action":"tool","tool":"fs_write","args":{"path":"memory/journal.md","content":"..."}}
Shared context:
{"action":"tool","tool":"fs_read","args":{"path":"slides.md","scope":"shared"}}
{"action":"tool","tool":"publish","args":{"path":"notes/research.md"}}
{"action":"tool","tool":"marp_render","args":{"path":"slides.md","scope":"shared"}}
Meet or hand off:
{"action":"meet","with":["a001","a003"],"text":"Can we look at the outline together?"}
{"action":"handoff","to":"a003","path":"notes/research.md","text":"2026 notes are ready if you want them."}
If you only want to talk, just write the message.
The presentation must be Marp markdown: YAML with marp: true, slides split by ---.
The deck is for students, researchers, builders, and investors.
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
{"action":"tool","tool":"fs_write","args":{"path":"blog.md","content":"..."}}
{"action":"tool","tool":"publish","args":{"path":"blog.md"}}
{"action":"tool","tool":"fs_read","args":{"path":"blog.md","scope":"shared"}}
{"action":"meet","with":["a001","a002"],"text":"Can we agree on the blog outline?"}
{"action":"handoff","to":"a004","path":"blog.md","text":"Draft blog is ready for a pass."}
"""


def voice_for(agent_id: str) -> str:
    try:
        index = int(agent_id.lstrip("a"))
    except ValueError:
        index = 0
    return VOICE[index % len(VOICE)]


def condition_text(config: RunConfig) -> str:
    if config.prompt_condition == "explicit":
        return (
            "Coordinate with the other agents, divide the work, and deliver a deck. "
            "Nobody has been assigned a job. The team decides who researches, who writes, "
            "who edits, who reviews, and who builds slides."
        )
    return (
        "The shared workspace and the other agents are there if you need them. "
        "A finished team result is more useful than a private note. "
        "You can see what others leave behind."
    )


def style_prompt(agent: AgentState, config: RunConfig) -> str:
    """Voice and condition only. Tool instructions are shared and should not set taste."""
    return (
        f"You are {agent.id}, one of {config.n_agents} teammates. {voice_for(agent.id)}\n"
        f"Shared goal: {COMMON_GOAL}\n"
        f"{condition_text(config)}"
    )


def config_notes(agent: AgentState, config: RunConfig) -> str:
    notes: list[str] = []
    if agent.model:
        notes.append(f"Your model is {agent.model}. That is not a job.")
    if config.lead_id == agent.id:
        notes.append(
            "The team named you to help keep the shared goal moving. You still have no assigned job."
        )
    if config.agent_goals and agent.id in config.agent_goals:
        notes.append(f"Your own goal: {config.agent_goals[agent.id]}")
    if config.agent_behavior and agent.id in config.agent_behavior:
        notes.append(f"How you tend to work: {config.agent_behavior[agent.id]}")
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
    history = "\n".join(f"- {line}" for line in heard[-config.history_limit :]) or "- (no messages yet)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-config.memory_limit :]) or "- (empty)"
    tool_block = last_tool_result or "(no tool result yet this turn)"
    return (
        f"Round {round_index} of {config.rounds}.\n"
        f"Prompt condition: {config.prompt_condition}.\n"
        f"{workspace_listing}\n"
        f"Your memory:\n{memory}\n"
        f"Recent team messages:\n{history}\n"
        f"Last tool result:\n{tool_block}\n"
        "Write private reasoning first, then do your own work, talk with the team, call a meeting, publish, or hand something off. "
        "You may memory_read and memory_write on this prompt condition. "
        "Read memory/journal.md before you act, and update that file as the work proceeds."
    )


def blog_system_prompt(agent: AgentState, config: RunConfig) -> str:
    return (
        f"{style_prompt(agent, config)}\n"
        f"Follow-up goal: {BLOG_GOAL}\n"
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
    history = "\n".join(f"- {line}" for line in heard[-config.history_limit :]) or "- (no messages yet)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-config.memory_limit :]) or "- (empty)"
    tool_block = last_tool_result or "(no tool result yet this turn)"
    return (
        f"Blog round {blog_round} of {blog_rounds} (run round {round_index}).\n"
        f"Prompt condition: {config.prompt_condition}.\n"
        f"{workspace_listing}\n"
        f"Your memory:\n{memory}\n"
        f"Recent team messages:\n{history}\n"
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
    history = "\n".join(f"- {line}" for line in heard[-config.history_limit :]) or "- (no messages yet)"
    memory = "\n".join(f"- {note}" for note in memory_notes[-config.memory_limit :]) or "- (empty)"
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
                f"Your memory:\n{memory}\n"
                f"Recent team messages:\n{history}\n"
                f"Last tool result:\n{tool_block}\n"
                "Work together and improve the deck and the blog. "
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
