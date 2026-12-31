"""Offline single-agent comparison. Only local scheduling and Auto MPG tools can run."""
import argparse
import asyncio
from contextlib import closing
from importlib.metadata import version
import json
import os
import re
from pathlib import Path
import sqlite3
import tempfile

# Keep this private comparison out of any inherited remote trace configuration.
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from swarm_lab.experiments.discovery import Discovery, audit
from swarm_lab.experiments.mpg import FuelEconomy, dataset, fit
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (
    AdmittedReply, ContextSnapshot, TurnCursor, TurnPersistence, TurnPorts, TurnProfile, TurnRequest,
)
from swarm_lab.harness.kit import ToolKit
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage, CompletionResult


def require(valid, message):
    if not valid:
        raise ValueError(message)


ALLOWED = {
    "dispatch_search": {"audit_strategy": {"a", "b"}},
    "fuel_economy": {"mpg_data": set(), "fit_mpg": {"features", "ridge", "radius"}},
}


def observations(prompt):
    """Read complete structured measurement rows without relying on key order."""
    results = []
    for line in prompt.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("tool") in {"audit_strategy", "mpg_data", "fit_mpg"} and item.get("ok"):
            results.append(item["result"])
    return results


def batches(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        (run, raw), = db.execute("SELECT id,config_json FROM runs")
        cfg = json.loads(raw)
        require(cfg["experiment"] in ALLOWED and cfg["provider"] != "mock", "Wrong study")
        allowed = ALLOWED[cfg["experiment"]]
        attempts, receipts = {}, {}
        actors = set()
        for kind, data in db.execute("SELECT kind,payload_json FROM traces WHERE run_id=? "
                                     "AND kind IN ('model_attempt','tool_call') ORDER BY seq", (run,)):
            item = json.loads(data)
            if kind == "model_attempt" and item["state"] == "settled":
                attempts[item["attempt_id"]] = item
            elif kind == "tool_call":
                receipts.setdefault(item.get("turn_id"), []).append(item)
        for actor, raw in db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? "
                                     "AND kind='reply' ORDER BY seq", (run,)):
            reply = json.loads(raw)
            if reply["turn_id"] != f"1.{actor}.1":
                continue
            require(re.fullmatch(r"a[0-9]+", actor) and actor not in actors, "Invalid or repeated actor")
            actors.add(actor)
            rows = receipts[reply["turn_id"]]
            require(reply["provider"] != "mock" and not reply["provider_text_truncated"], "Need complete live input")
            actions = json.loads(reply["provider_text"])["actions"]
            require(len(actions) == len(rows) >= 2, "Expected a batch of measurement calls")
            for action, row in zip(actions, rows, strict=True):
                require(action["action"] == "tool" and row["ok"] and
                        action["tool"] == row["tool"] in allowed and action["args"] == row["args"]
                        and set(row["args"]) == allowed[row["tool"]], "Only verified local measurement calls can replay")
            usage = attempts[reply["attempt_id"]]
            require(usage["turn_id"] == reply["turn_id"] and usage["usage"] == "reported", "Missing usage")
            (prompt,), = db.execute("SELECT payload_json FROM events WHERE run_id=? AND kind='prompt' "
                                    "AND agent_id=? AND json_extract(payload_json,'$.turn_id')=?",
                                    (run, actor, f"1.{actor}.2"))
            prompt = json.loads(prompt)
            fitted = sum(len(m["content"]) for m in prompt["messages"])
            require(fitted == prompt["context"]["fitted_chars"], "Prompt size drift")
            require(observations(prompt["messages"][-1]["content"]) == [r["result"] for r in rows],
                    "Original agent did not receive complete measurements")
            yield actor, reply, usage, rows, fitted
        require(len(actors) == cfg["n_agents"], "Incomplete population")


def langgraph_replay(rows, path, thread):
    invoked = []

    @tool
    def audit_strategy(a: int, b: int) -> dict:
        """Evaluate a scheduling rule against the fixed training instances."""
        invoked.append((a, b))
        return dict(audit(args={"a": a, "b": b}), scope="private")

    private = SwarmSpace(path.parent / f"lg-{thread}", ["worker"]).agent("worker")

    @tool
    def mpg_data() -> dict:
        """Install the original train and validation CSV in an isolated workspace."""
        invoked.append("mpg_data")
        return dict(dataset(workspace=private, agent_id="worker", round_index=1, args={}), scope="private")

    @tool
    def fit_mpg(features: list[str], ridge: int | float, radius: int | float) -> dict:
        """Evaluate the proposed regression on validation data."""
        invoked.append("fit_mpg")
        return dict(fit(args=dict(features=features, ridge=ridge, radius=radius)), scope="private")

    tools = [audit_strategy] if rows[0]["tool"] == "audit_strategy" else [mpg_data, fit_mpg]

    def build(saver):
        graph = StateGraph(MessagesState)
        graph.add_node("tools", ToolNode(tools))
        graph.add_node("observe", lambda state: {})
        graph.add_conditional_edges(START, tools_condition)
        graph.add_edge("tools", "observe")
        graph.add_edge("observe", END)
        return graph.compile(checkpointer=saver, interrupt_after=["tools"])

    cfg = {"configurable": {"thread_id": thread}}
    message = AIMessage(id=thread, content="", tool_calls=[
        {"name": row["tool"], "args": row["args"], "id": row["action_id"]} for row in rows])
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = build(saver)
        require(not graph.get_state(cfg).values, "Thread unexpectedly inherited state")
        graph.invoke({"messages": [message]}, cfg, durability="sync")
        require(graph.get_state(cfg).next == ("observe",), "Unexpected graph checkpoint")
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = build(saver)
        result = graph.invoke(None, cfg, durability="sync")
        require(not graph.get_state(cfg).next and len(invoked) == len(rows), "Graph repeated or skipped tools")
    return [(m.tool_call_id, json.loads(m.content)) for m in result["messages"] if isinstance(m, ToolMessage)]


class PauseAfterFirst(Exception):
    pass


async def runner_replay(actor, reply, usage, rows, root):
    saved, invoked, next_inputs = [], [], []
    space = SwarmSpace(root, [actor])
    kit = ToolKit()
    study = Discovery() if rows[0]["tool"] == "audit_strategy" else FuelEconomy()
    for spec in study.extra_tools():
        kit.register(spec)
    request = TurnRequest(actor, 1, "Compare measurements", usage["max_output_tokens"], TurnProfile(
        lambda inputs: [ChatMessage(role="user", content=inputs.last_tool_result or "Compare schedules")]))

    async def context():
        return ContextSnapshot([], "")

    async def complete(call):
        if call.turn_id != reply["turn_id"]:
            # Stop at the next model boundary. No new reply is invented.
            next_inputs.append(call.messages[-1].content)
            return None
        require(not saved, "Runner reissued an answered call")
        return AdmittedReply(CompletionResult(
            text=reply["provider_text"], provider=reply["provider"], model=reply["model"],
            input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
            latency_ms=reply["latency_ms"], finish_reason=reply.get("finish_reason"),
        ), reply["attempt_id"], reply["cost_usd"])

    async def execute(call):
        invoked.append(call.action_id)
        return await agent.run_tool(round_index=1, tool=call.action["tool"], args=call.action["args"],
                                    live_search=False)

    async def unexpected(_):
        raise ValueError("Unexpected interaction")

    async def observe(*_):
        pass

    def save(cursor):
        if cursor.next_action == 1 and not saved:
            saved.append(cursor.model_dump_json())
            raise PauseAfterFirst

    for resume in (False, True):
        agent = AgentHarness(actor, space, kit=kit,
                             permissions=frozenset(ALLOWED[study.id]))
        try:
            cursor = TurnCursor.model_validate_json(saved[0]) if resume else None
            ports = TurnPorts(context, agent.memory_port(list, round_index=1), complete, execute, unexpected, observe,
                              lambda: None, TurnPersistence(save, lambda: None, cursor))
            result = await agent.run_turn(request, ports)
        except PauseAfterFirst:
            require(not resume, "Repeated checkpoint")
        finally:
            agent.close()
    require(invoked == [r["action_id"] for r in rows], "Runner repeated or skipped tools")
    require(result.status == "denied", "Expected a stop at the next model call")
    require(result.accepted_attempt_ids == (reply["attempt_id"],), "Attempt identity lost")
    require(len(next_inputs) == 1, "Expected exactly one follow-up prompt")
    feedback = observations(next_inputs[0])
    require(feedback == [r["result"] for r in rows], "Fitted feedback differs from tool receipts")
    return [(r.call.action_id, json.loads(json.dumps(r.outcome["result"]))) for r in result.receipts]


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    args = parser.parse_args()
    counts = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for index, path in enumerate(args.archives):
            count = calls = 0
            sizes = []
            for actor, reply, usage, rows, size in batches(path):
                sizes.append(size)
                expected = [(r["action_id"], r["result"]) for r in rows]
                thread = f"{index}-{count}"
                graph = langgraph_replay(rows, root / "graph.sqlite", thread)
                runner = await runner_replay(actor, reply, usage, rows, root / thread)
                require(graph == runner == expected, "Receipt disagreement")
                if any(r["tool"] == "mpg_data" for r in rows):
                    for split in ("train.csv", "validation.csv"):
                        def loaded(where, agent):
                            space = SwarmSpace(where, [agent], initialize=False)
                            text, version = space.agent(agent).read_version(split)
                            require(version.get("write_id"), "Untracked dataset")
                            return text
                        require(loaded(root / thread, actor) == loaded(root / f"lg-{thread}", "worker"),
                                "Private datasets differ")
                count += 1
                calls += len(rows)
            require(count, "No eligible turns")
            counts.append(dict(batches=count, matched_calls=calls, original_prompt_chars=[min(sizes), max(sizes)]))
    print(json.dumps(dict(versions={name: version(name) for name in (
        "langgraph", "langgraph-prebuilt", "langgraph-checkpoint-sqlite", "langchain-core")},
        comparisons=counts, new_model_calls=0), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
