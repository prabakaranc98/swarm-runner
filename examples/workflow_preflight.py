"""Compare offline SDK preflight through optional LangGraph and Agno wrappers."""

import argparse
import asyncio
from importlib.metadata import version
import json
import os

from typing_extensions import TypedDict

from swarm_lab.sdk import preview


class Request(TypedDict):
    experiment: str
    n_agents: int
    rounds: int
    budget_usd: float


class Receipt(TypedDict):
    outputs: list[str]
    budget_usd: float


class State(Request):
    outputs: list[str]


def project(request: Request) -> Receipt:
    """Keep the model choice, resolved configuration and estimates inside the host."""
    plan = preview(
        experiment=request["experiment"], n_agents=request["n_agents"],
        rounds=request["rounds"], budget_usd=request["budget_usd"],
        provider="anthropic", model="claude-sonnet-5-6",
    )
    return {"outputs": plan["outputs"], "budget_usd": plan["budget_usd"]}


async def check(request: Request) -> None:
    from agno.workflow.step import Step
    from agno.workflow.types import StepInput, StepOutput
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(State, input_schema=Request, output_schema=Receipt)
    graph.add_node("preflight", project)
    graph.add_edge(START, "preflight")
    graph.add_edge("preflight", END)
    compiled = graph.compile()

    async def execute(step_input: StepInput) -> StepOutput:
        return StepOutput(content=project(step_input.input))

    step = Step(name="preflight", executor=execute, max_retries=0)

    async def agno(request: Request) -> Receipt:
        return (await step.aexecute(StepInput(input=request))).content

    expected = project(request)
    invalid = {**request, "budget_usd": 0}
    try:
        project(invalid)
    except ValueError as error:
        expected_error = str(error)
    else:
        raise RuntimeError("SDK accepted a zero budget")

    for name, invoke in (("langgraph", compiled.ainvoke), ("agno", agno)):
        if await invoke(dict(request)) != expected:
            raise RuntimeError(f"{name} changed the preflight receipt")
        try:
            await invoke(dict(invalid))
        except ValueError as error:
            if str(error) != expected_error:
                raise RuntimeError(f"{name} changed the validation error") from error
        else:
            raise RuntimeError(f"{name} accepted a zero budget")

    print(json.dumps({"versions": {name: version(name) for name in ("langgraph", "agno")},
                      "receipt": expected, "zero_budget_rejected": True}, indent=2))


if __name__ == "__main__":
    for key in ("AGNO_TELEMETRY", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        os.environ[key] = "false"
    from agno.utils.log import set_log_level_to_error

    set_log_level_to_error()  # Keep the expected rejection out of the JSON report.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", default="dispatch_search")
    parser.add_argument("--n-agents", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--budget-usd", type=float, default=0.50)
    asyncio.run(check(vars(parser.parse_args())))
