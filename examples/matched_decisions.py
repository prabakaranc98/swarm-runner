"""Live, bounded decision comparison. No provider calls without --live. Use a new directory per trial."""
import argparse
import asyncio
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import time
from typing import TypedDict

os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
from langgraph.graph import END, START, StateGraph

from swarm_lab.config import get_settings
from swarm_lab.experiments import discovery, mpg
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_turn import (AdmittedReply, ContextSnapshot, TurnPorts, TurnProfile,
                                         TurnRequest, parse_actions)
from swarm_lab.harness.budget import token_cost
from swarm_lab.harness.kit import kit_for
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.anthropic_provider import AnthropicProvider, SONNET
from swarm_lab.schemas import ChatMessage

ACTORS = tuple(f"a{i:03d}" for i in range(5))
LIMIT = 288
CAP = .40


@dataclass(frozen=True)
class Task:
    plugin: object
    goal: str
    arguments: str
    content: str

    @property
    def rule(self):
        return self.plugin.contribution_rule


TASKS = [
    Task(discovery.Discovery(),
         "Minimize weighted completion time. Jobs with duration d (1..16) and priority w (1..9) "
         "are sorted by ascending a*d + b*w. Lower cost wins.",
         "integer a and b, each from -8 to 8",
         "a, b and lesson (a short string explaining your choice using the evidence)"),
    Task(mpg.FuelEconomy(),
         "Predict future cars' MPG with standardized ridge regression and a symmetric 90% interval. "
         "Minimize worst yearly MAE + 0.1 times interval score. Train 1970-78, validate 1979-80. "
         "The test years are hidden. Baseline uses weight and year, ridge 1, radius 7.",
         "features (unique nonempty subset of " + ", ".join(mpg.FEATURES) + "), "
         "ridge (0.01, 0.1, 1, 10 or 100) and radius (half width, number 1 to 15)",
         "features, ridge, radius and reason (a short string explaining your choice using the evidence)"),
]


def messages(task, who, stage, board, error=None, *, direct=False, size=None):
    action = '{"action":"tool","tool":"NAME","args":{}}'
    envelope = action if direct else '{"actions":[' + action + ']}'
    population = "five" if size is None else str(size)
    system = (f"You are {who} on a {population}-person team. " + task.goal +
              " Return exactly one JSON tool action, no surrounding prose. Format " + envelope + ".")
    if stage == 1:
        disclosure = ("All measured results will be shared before submission." if size is None
                      else "You will receive evidence before submission.")
        content = (f"Independently propose one candidate. Call {task.rule.evidence_tool} with "
                   f"{task.arguments}. {disclosure}")
    else:
        path = task.rule.pattern.format(agent=who)
        instruction = "Compare the team's measured trials." if size is None else "Use the available measurements."
        content = (f"{instruction} Submit your best candidate. You may revise it. "
                   f"Valid parameters are {task.arguments}. Call fs_write once with scope shared, path {path} "
                   f"and content as a JSON object containing exactly {task.content}. "
                   "The validation leader goes to hidden evaluation. Board data follows.\n" +
                   json.dumps(board, sort_keys=True, separators=(",", ":")))
    if error:
        content += "\nYour previous attempt was rejected. " + error
    return [ChatMessage(role="system", content=system), ChatMessage(role="user", content=content)]


class Meter:
    """Each reservation is persisted before dispatch. Exceptions keep it charged and halt new calls."""
    def __init__(self, root, provider, limit=LIMIT, cap=CAP, direct=False):
        self.direct = direct
        self.limit, self.cap = limit, cap
        self.root = root
        self.provider = provider
        self.commitment = 0.0
        self.halted = False
        self.active = self.peak = 0
        self.rows = []

    def record(self, **event):
        with (self.root / "calls.jsonl").open("a") as stream:
            stream.write(json.dumps(event) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    async def call(self, key, prompt):
        encoded = json.dumps([m.model_dump() for m in prompt], ensure_ascii=False).encode()
        reserve = token_cost("anthropic", len(encoded) + 256, self.limit, SONNET)
        if self.halted or self.commitment + reserve > self.cap:
            self.halted = True
            raise RuntimeError("Campaign admission closed")
        self.commitment += reserve
        self.record(key=key, reserved=reserve, prompt=json.loads(encoded))
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            result = await self.provider.complete(prompt, model=SONNET, max_tokens=self.limit)
            if not result.input_tokens or not result.output_tokens or result.model != SONNET:
                raise ValueError("Missing usage or unexpected model")
            cost = token_cost("anthropic", result.input_tokens, result.output_tokens, SONNET)
            entry = dict(key=key, digest=sha256(encoded).hexdigest(), model=result.model,
                         input_tokens=result.input_tokens, output_tokens=result.output_tokens,
                         finish=result.finish_reason, seconds=round(result.latency_ms/1000, 3), cost=cost)
            self.record(**entry, text=result.text)
            self.rows.append(entry)
            self.commitment += cost - reserve
            if cost > reserve:
                raise RuntimeError("Reservation exceeded")
            return AdmittedReply(result, key, cost)
        except BaseException:
            self.halted = True
            raise
        finally:
            self.active -= 1


class State(TypedDict, total=False):
    attempt: int
    error: str
    action: dict
    outcome: dict


def reference_graph(complete, execute, tools, tries):
    async def decide(state):
        attempt = state["attempt"] + 1
        reply = await complete(attempt, state.get("error"))
        parsed = parse_actions(reply.completion.text, tools=tools)
        if parsed.get("broken"):
            return dict(attempt=attempt, error=json.dumps({"ok": False, "error": parsed["error"]}))
        return dict(attempt=attempt, error="", action=parsed["actions"][0])

    def route(state):
        if state.get("error"):
            return "decide" if state["attempt"] < tries else END
        return "execute" if state["action"]["action"] == "tool" else END

    async def dispatch(state):
        return dict(outcome=await execute(state["action"]))

    graph = StateGraph(State)
    graph.add_node("decide", decide)
    graph.add_node("execute", dispatch)
    graph.add_edge(START, "decide")
    graph.add_conditional_edges("decide", route)
    graph.add_edge("execute", END)
    return graph.compile()


async def turn(task, arm, actor, space, stage, board, meter, *, build_messages=messages):
    name = task.rule.evidence_tool if stage == 1 else "fs_write"
    tools = frozenset({name})
    agent = AgentHarness(actor, space, kit=kit_for(task.plugin, include_review=False), permissions=tools)
    key = f"{task.plugin.id}/{arm}/{stage}/{actor}"
    replies = []
    tries = 1 if meter.direct else 2
    whole = False

    async def invoke(attempt, error=None, actual=None):
        nonlocal whole
        prompt = build_messages(task, actor, stage, board, error, direct=meter.direct)
        if actual is not None and attempt == 1 and actual != prompt:
            raise ValueError("Unmatched prompt")
        reply = await meter.call(f"{key}/{attempt}", actual if actual is not None else prompt)
        parsed = parse_actions(reply.completion.text, tools=tools)
        try:
            decoded = json.loads(reply.completion.text)
            whole = isinstance(decoded, dict) and decoded.get("action") == "tool" and "actions" not in decoded
        except ValueError:
            whole = False
        reason = parsed.get("reason", "actions")
        if not reply.completion.text.strip() and reply.completion.finish_reason == "max_tokens":
            reason = "truncated"
        if meter.direct and not whole:
            reason = "invalid_envelope"
        replies.append(reason)
        return reply

    async def execute(action):
        if meter.direct and not whole:
            return {"ok": False, "error": "Expected one complete JSON action"}
        args = action.get("args")
        if (action.get("tool") != name or not isinstance(args, dict) or
                (stage == 2 and (args.get("path") != task.rule.pattern.format(agent=actor)
                                  or args.get("scope") != "shared"))):
            return {"ok": False, "error": "Outside study grant"}
        return await agent.run_tool(round_index=stage, tool=name, args=args, live_search=False)

    try:
        if arm == "langgraph":
            state = await reference_graph(invoke, execute, tools, tries).ainvoke({"attempt": 0})
            outcome = state.get("outcome", {})
        else:
            async def context():
                return ContextSnapshot([], "")

            async def interaction(_):
                return {"ok": False, "error": "No interaction port"}

            async def observe(*_):
                pass

            def build(inputs):
                return build_messages(task, actor, stage, board, inputs.last_tool_result, direct=meter.direct)

            async def complete(call):
                if len(replies) >= tries:
                    return None
                return await invoke(len(replies) + 1, actual=call.messages)

            request = TurnRequest(actor, stage, task.goal, meter.limit, TurnProfile(build, include_turn_guidance=False), max_work_steps=1)
            ports = TurnPorts(context, agent.memory_port(list, round_index=stage, isolated=True), complete,
                              lambda call: execute(call.action), interaction, observe, lambda: None)
            result = await agent.run_turn(request, ports)
            outcome = result.receipts[0].outcome if result.receipts else {}
        ok = bool(outcome.get("ok") and outcome.get("tool") == name)
        info = dict(actor=actor, responses=replies, tool_ok=ok)
        if ok and stage == 1:
            params, scores = task.rule.trial_projection(outcome["result"])
            info["measurement"] = dict(params=params, **scores)
        meter.record(key=key, observation=info)
        return info
    finally:
        agent.close()


def evaluate(task, space, board):
    from types import SimpleNamespace
    obs = {}
    task.plugin.annotate_observation(space, obs)
    task.plugin.finalize_observation(obs, SimpleNamespace(seed=71, starting_weights=None))
    submitted = {}
    for entry, parsed in task.rule.submissions(space):
        submitted[entry["actor"]] = task.rule.proposal(parsed)[0]
    def signature(p):
        return json.dumps(task.rule.family(p) if task.rule.family else p, sort_keys=True)
    families = [signature(row["params"]) for row in board.values()]
    return dict(measurements=len(board), trial_families=len(set(families)), submissions=len(submitted),
                submitted_families=len(set(map(signature, submitted.values()))),
                matches_other_only=sum(actor in board and params != board[actor]["params"] and any(
                    params == row["params"] for peer, row in board.items() if peer != actor)
                    for actor, params in submitted.items()),
                candidate_objective=obs.get("objective_result"), selected=task.rule.selected_actor(obs))


async def trial(task, arm, meter, frozen=None):
    space = SwarmSpace(meter.root / task.plugin.id / arm, list(ACTORS))
    board = {} if frozen is None else frozen
    attempts = []
    start = len(meter.rows)
    meter.peak = 0
    for stage in ((1, 2) if frozen is None else (2,)):
        results = await asyncio.gather(*(turn(task, arm, actor, space, stage, board, meter)
                                         for actor in ACTORS), return_exceptions=True)
        for row in results:
            if isinstance(row, BaseException):
                raise row
            attempts.append(row)
            if "measurement" in row:
                board[row["actor"]] = row["measurement"]
    calls = meter.rows[start:]
    return dict(study=task.plugin.id, arm=arm, peak=meter.peak, calls=len(calls),
                usd=round(sum(c["cost"] for c in calls), 8),
                inputs=sum(c["input_tokens"] for c in calls), outputs=sum(c["output_tokens"] for c in calls),
                invalid=sum(x != "actions" for r in attempts for x in r["responses"]),
                **evaluate(task, space, board))


def frozen_boards(source, order):
    """Only send measurements regenerated with the trusted local scorer. Never forward archived text."""
    with (source / "calls.jsonl").open() as stream:
        rows = [json.loads(line) for line in stream]
    starts = [r["key"] for r in rows if "reserved" in r]
    done = {r["key"]: r for r in rows if "cost" in r}
    if not starts or sorted(starts) != sorted(done) or len(done) != len(set(starts)):
        raise ValueError("Missing settlement or duplicate key")
    if any(r["model"] != SONNET for r in done.values()):
        raise ValueError("Mismatched provider model")
    balance = round(CAP - sum(r["cost"] for r in done.values()), 8)
    if not 0 < balance < CAP:
        raise ValueError("No remaining estimate")
    boards = {}
    for task, arm in order:
        board = {}
        prefix = f"{task.plugin.id}/{arm}"
        handler = next(s.handler for s in task.plugin.extra_tools() if s.name == task.rule.evidence_tool)
        for r in rows:
            if not r.get("key", "").startswith(prefix + "/1/") or "observation" not in r:
                continue
            o = r["observation"]
            if o["actor"] not in ACTORS or not o.get("measurement"):
                raise ValueError("Missing first-stage observation")
            params, scores = task.rule.trial_projection(handler(args=o["measurement"]["params"]))
            board[o["actor"]] = dict(params=params, **scores)
        if set(board) != set(ACTORS):
            raise ValueError("Missing actors")
        for actor in ACTORS:
            prompt = messages(task, actor, 2, board)
            encoded = json.dumps([m.model_dump() for m in prompt], ensure_ascii=False).encode()
            if sha256(encoded).hexdigest() != done[f"{prefix}/2/{actor}/1"]["digest"]:
                raise ValueError("Changed delivery prompt")
        boards[task.plugin.id, arm] = board
    return boards, min(.22, balance)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/matched-decisions"))
    parser.add_argument("--redeliver", type=Path, help="Freeze a completed first trial and repeat submission only")
    parser.add_argument("--direct", type=Path, help="Prior delivery run. Test one unwrapped action with no retries.")
    args = parser.parse_args()
    if args.direct and not args.redeliver:
        parser.error("--direct also requires --redeliver for the original boards")
    order = [(task, arm) for i, task in enumerate(TASKS)
             for arm in (("runner", "langgraph") if i == 0 else ("langgraph", "runner"))]
    boards, cap = frozen_boards(args.redeliver, order) if args.redeliver else ({}, CAP)
    if args.direct:
        with (args.direct / "calls.jsonl").open() as stream:
            previous = [json.loads(line) for line in stream]
        settled = [r for r in previous if "cost" in r]
        if (len([r for r in previous if "summary" in r]) != len(order)
                or sorted(r["key"] for r in settled) != sorted(r["key"] for r in previous if "reserved" in r)):
            parser.error("Incomplete paired delivery")
        cap = min(.12, round(cap - sum(r["cost"] for r in settled), 8))
        order = order[2:] + order[:2]
    limit = 576 if boards else LIMIT
    plan = dict(model=SONNET, agents=len(ACTORS), limit=limit, cap=cap, frozen=bool(boards), direct=bool(args.direct),
                order=[[task.plugin.id, arm] for task, arm in order])
    print(json.dumps(plan), flush=True)
    if not args.live:
        return
    provider = AnthropicProvider(get_settings())
    if not provider.available():
        parser.error("Anthropic is unavailable")
    args.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    meter = Meter(args.directory, provider, limit, cap, direct=bool(args.direct))
    meter.record(plan=plan)
    try:
        for task, arm in order:
            row = await trial(task, arm, meter, boards.get((task.plugin.id, arm)))
            meter.record(summary=row)
            print(json.dumps(row), flush=True)
    finally:
        print(json.dumps(dict(estimated_including_reservations=round(meter.commitment, 8))), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
