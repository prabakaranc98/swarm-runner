"""Fresh native agent invocations. All memory crossing turns is explicit in the input."""
import asyncio
import os
from contextvars import ContextVar

for key in ("AGNO_TELEMETRY", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "CAMEL_TELEMETRY_ENABLED"):
    os.environ[key] = "false"

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput
from camel.agents import ChatAgent
from camel.models import AnthropicModel
from camel.utils.token_counting import BaseTokenCounter
from langchain.agents import create_agent
from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableLambda, RunnableParallel
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    AdmittedReply, ContextSnapshot, TurnPorts, TurnProfile, TurnRequest,
)
from swarm_lab.harness.scheduler import AgentScheduler, LocalAgentWorker, TurnAssignment
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.anthropic_provider import SONNET
from swarm_lab.schemas import ChatMessage, CompletionResult

LIMIT = 1536
ARMS = ("runner", "langchain", "camel", "agno")
current = ContextVar("invocation")


class UTF8Bound(BaseTokenCounter):
    """Conservative local context sizing only. Usage is always from Anthropic."""
    def encode(self, text):
        return list(text.encode())

    def decode(self, ids):
        return bytes(ids).decode(errors="replace")

    def count_tokens_from_messages(self, messages):
        return sum(len(str(m).encode()) + 32 for m in messages)


async def external(arm, client, prompt):
    if arm == "langchain":
        model = ChatAnthropic(model=SONNET, api_key=client.api_key, max_tokens=LIMIT,
                              max_retries=0, async_client=client)
        state = await create_agent(model, tools=[]).ainvoke(
            {"messages": [{"role": "user", "content": prompt}]})
        return state["messages"][-1].text
    if arm == "camel":
        model = AnthropicModel(model_type=SONNET, api_key=client.api_key, async_client=client,
                               token_counter=UTF8Bound(), max_retries=0, model_config_dict={"max_tokens": LIMIT})
        agent = ChatAgent(model=model, token_limit=64000, summarize_threshold=None, retry_attempts=1)
        return (await agent.astep(prompt)).msg.content
    if arm == "agno":
        model = Claude(id=SONNET, api_key=client.api_key, async_client=client, max_tokens=LIMIT)
        agent = Agent(model=model, telemetry=False, retries=0, build_context=False)
        return (await agent.arun(prompt)).content
    raise ValueError(arm)


async def runner(actor, tick, client, prompt, space):
    agent = AgentHarness(actor, space, permissions=frozenset({"submit"}))
    async def context():
        return ContextSnapshot([], "")

    async def complete(call):
        if call.messages != [ChatMessage(role="user", content=prompt)]:
            raise ValueError("Input drift")
        msg = await client.messages.create(model=SONNET, max_tokens=LIMIT,
                                           messages=[{"role":"user","content":prompt}])
        text = "".join(b.text for b in msg.content if b.type == "text")
        return AdmittedReply(CompletionResult(
            text=text, provider="anthropic", model=msg.model, finish_reason=msg.stop_reason,
            input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens,
            latency_ms=0), actor, 0)

    async def submit(call):
        return {"ok":call.action.get("tool") == "submit", "yield_turn":True}

    replies = []
    async def observe(kind, payload):
        if kind == "reply":
            replies.append(payload["provider_text"])

    try:
        request = TurnRequest(actor, tick, "Team decision", LIMIT,
                              TurnProfile(lambda _: [ChatMessage(role="user", content=prompt)],
                                          include_turn_guidance=False), max_work_steps=1, max_invalid_replies=1)
        ports = TurnPorts(context, agent.memory_port(list, round_index=tick, isolated=True),
                          complete, submit, submit, observe, lambda: None)
        result = await agent.run_turn(request, ports)
        return replies[0] if len(result.receipts) == 1 and result.receipts[0].outcome["ok"] else ""
    finally:
        agent.close()


async def batch(arm, client, folder, tick, prompts, meter):
    """Dispatch one independent wave and join the entire team before revealing its board."""
    outputs, errors = {}, {}
    space = SwarmSpace(folder, list(prompts)) if arm == "runner" else None

    async def invoke(actor):
        token = current.set((meter, actor, prompts[actor]))
        try:
            if arm == "runner":
                text = await runner(actor, tick, client, prompts[actor], space)
            else:
                text = await external(arm, client, prompts[actor])
            outputs[actor] = text
        except Exception as exc:
            errors[actor] = type(exc).__name__
        finally:
            current.reset(token)

    if arm == "runner":
        async def handle(job):
            await invoke(job.agent_id)
            return "finished"
        team = AgentScheduler([LocalAgentWorker(actor, handle) for actor in prompts], concurrency=len(prompts))
        await team.run_round([TurnAssignment(a, tick) for a in prompts], should_stop=lambda: False)
    elif arm == "langchain":
        def node(actor):
            async def execute(_):
                await invoke(actor)
            return RunnableLambda(execute)
        await RunnableParallel({a:node(a) for a in prompts}).ainvoke({})
    elif arm == "agno":
        def step(actor):
            async def execute(step_input):
                await invoke(actor)
                return StepOutput(content=actor)
            return Step(name=actor, executor=execute, max_retries=0)
        await Parallel(*(step(a) for a in prompts)).aexecute(StepInput(input=""))
    elif arm == "camel":
        await asyncio.gather(*(invoke(a) for a in prompts))
    else:
        raise ValueError(arm)
    return outputs, errors
