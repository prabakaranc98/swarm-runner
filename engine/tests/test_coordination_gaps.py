"""Tests that fail at 45b8fd5649d2d8676ccf817237b7d6aeebea3863. See coordination-root-cause.md.

Drop into engine/tests/ as test_coordination_gaps.py. No network, no paid calls: a stub stands in
for the model and live search is patched out. Numbers match the ranked causes in the report.
Written by subagent bc-3218ca22-1879-5734-9646-6e21c748998c.
"""
import asyncio
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import swarm_lab.harness.tools as tools_module
from swarm_lab.config import Settings
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult, ProviderStatus
from swarm_lab.experiments.capstone.mock import SLIDES_REVISED
from swarm_lab.harness.analysis import build_digest, mock_analyze
from swarm_lab.harness.teamwork import parse_turn
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.harness.observe import observe_teamwork
from swarm_lab.harness.types import RunRecord, TraceEntry
from swarm_lab.experiments.capstone.plugin import CAPSTONE_OBSERVATION, CapstonePlugin
from swarm_lab.experiments.resolve import resolve_run_config


tools_module._live_search = lambda query: []


class Stub:
    name = "openai"
    default_model = "stub"

    def __init__(self, policy):
        self.policy, self.calls = policy, []

    def available(self):
        return True

    def status(self):
        return ProviderStatus(name="openai", available=True, default_model="stub")

    def strict_bound(self, model, max_tokens):
        return 2_000

    async def complete_once(self, messages, *, model, max_tokens):
        me = re.search(r"You are (a\d+)", messages[0].content).group(1)
        n = sum(call["me"] == me for call in self.calls)
        self.calls.append({"me": me, "n": n, "user": messages[-1].content})
        await asyncio.sleep(0.03)
        text = self.policy(me, n, messages, max_tokens)
        completion = CompletionResult(text=text, provider="openai", model=model, input_tokens=300, output_tokens=50, latency_ms=1)
        return AttemptReply(model, (300, 50), None, completion)


def execute(policy=None, **overrides):
    """policy None runs the mock script; otherwise the live loop with a stub model."""
    root = Path(tempfile.mkdtemp())
    store = RunStore(root / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    stub = Stub(policy) if policy else None
    if stub:
        registry._providers["openai"] = stub
    config = resolve_run_config({"experiment": "capstone_roundup", "provider": "openai" if stub else "mock",
                                 "seed": 7, "mentor_enabled": False, **overrides})
    store.create_run(RunRecord(id="r", status="running", config=config, created_at="t"))
    asyncio.run(TeamworkEngine(store, registry, root / "ws").run("r", config, should_stop=lambda: False))
    return store.list_traces("r"), stub


def J(*actions):
    return json.dumps({"actions": list(actions)})


def tool(name, **args):
    return {"action": "tool", "tool": name, "args": args}


NOTE = "notes/research-2026.md"
calls = lambda tr, name: [t.payload for t in tr if t.kind == "tool_call" and t.payload["tool"] == name]

def last(user): return user.split("Last tool result:\n")[1]

def test_1_one_agent_wins_a_claim_and_the_rest_see_it():
    def policy(me, n, ms, _):
        if n == 0: return J(tool("claim", key=NOTE))
        if n == 1 and '"ok": true' in last(ms[-1].content):
            return J(tool("fs_write", path=NOTE, scope="private", content=me), tool("publish", path=NOTE))
        return "ok"
    tr, stub = execute(policy, rounds=2)
    won = [c["agent_id"] for c in calls(tr, "claim") if c["ok"]]
    assert len(won) == 1
    assert {c["agent_id"] for c in calls(tr, "publish")} == set(won)
    losers = [c for c in stub.calls if c["n"] == 1 and c["me"] != won[0]]
    assert all(won[0] in c["user"] and NOTE in c["user"] for c in losers)

def test_2_mock_agents_do_not_all_do_the_same_thing():
    tr, _ = execute()
    first_round = {c["args"]["query"] for c in calls(tr, "web_search") if c["round"] == 1}
    writers = defaultdict(set)
    for c in calls(tr, "publish"):
        if not c["args"]["path"].startswith("blog/"): writers[c["round"], c["args"]["path"]].add(c["agent_id"])
    assert len(first_round) > 1
    assert max(map(len, writers.values())) == 1
    assert any(c["args"].get("scope") == "shared" and c["args"]["path"].startswith("notes/") for c in calls(tr, "fs_read"))

def test_3a_consecutive_objects_all_run():
    text = '{"action":"tool","tool":"fs_list","args":{}}\n{"action":"tool","tool":"publish","args":{"path":"a.md"}}'
    assert [a.get("tool") for a in parse_turn(text)["actions"]] == ["fs_list", "publish"]

def test_3b_broken_action_is_returned_to_its_author_not_broadcast():
    def policy(me, n, ms, cap):
        if me == "a000" and n == 0: return J(tool("fs_write", path="slides.md", content=SLIDES_REVISED))[:1600]
        return "ok"
    tr, stub = execute(policy, rounds=1)
    said = [t.payload["text"] for t in tr if t.kind == "communication"]
    assert not any('"action"' in text for text in said)
    retry = [c for c in stub.calls if c["me"] == "a000" and "Round 1 of" in c["user"]]
    assert len(retry) >= 2 and '"ok": false' in last(retry[1]["user"])

def test_4_stale_publish_is_refused_and_names_the_author(tmp_path):
    space = SwarmSpace(tmp_path, ["a000", "a001"])
    out = {}
    for me in ("a000", "a001"):
        go = lambda name, **a: run_agent_tool(space, agent_id=me, round_index=1, tool=name, args=a, live_search=False)
        go("fs_write", path=NOTE, scope="private", content=f"by {me}"); out[me] = go("publish", path=NOTE)
    assert out["a000"]["ok"] and not out["a001"]["ok"]
    assert "a000" in json.dumps(out["a001"])
    assert space.shared.read(NOTE) == "by a000"

def test_5a_shared_listing_says_who_wrote_what(tmp_path):
    space = SwarmSpace(tmp_path, ["a000", "a001"])
    space.shared.write(NOTE, "x", agent_id="a000", round_index=2)
    line = next(x for x in space.combined_listing("a001").splitlines() if NOTE in x)
    assert "a000" in line

def test_5b_an_agent_sees_every_result_from_its_turn():
    def policy(me, n, ms, _):
        if me != "a000": return "ok"
        if n == 0: return J(*[a for p, c in (("n.md", "NOTE-BODY"), ("slides.md", SLIDES_REVISED)) for a in (tool("fs_write", path=p, scope="private", content=c), tool("publish", path=p))])
        if n == 1: return J(tool("fs_read", path="n.md", scope="shared"), tool("fs_read", path="slides.md", scope="shared"))
        return "ok"
    _, stub = execute(policy, rounds=1)
    seen = last([c for c in stub.calls if c["me"] == "a000" and c["n"] == 2][0]["user"])
    assert "NOTE-BODY" in seen
    assert "revision history buyers can inspect" in seen

def test_6_legacy_diagnostic_distinguishes_shared_and_distinct_paths(tmp_path):
    def coordination(name, path_for):
        config = resolve_run_config({"experiment": "capstone_roundup", "provider": "mock"})
        agents = CapstonePlugin().build_agents(config)
        space = SwarmSpace(tmp_path / name, [a.id for a in agents])
        space.shared.write("slides.md", SLIDES_REVISED, agent_id="a000", round_index=1)
        traces = [TraceEntry(seq=i, run_id="r", ts="t", kind=kind, payload={"round": 1, "agent_id": a.id, "path": path_for(a)})
                  for i, a in enumerate(agents) for kind in ("file_write", "shared_context")]
        seen = observe_teamwork(spec=CAPSTONE_OBSERVATION, workspace=space.shared, traces=traces, messages=[], agents=agents, space=space)
        record = RunRecord(id="r", status="completed", config=config, created_at="t")
        analysis = mock_analyze(build_digest(record, traces, [], None, seen))
        assert analysis.evidence is not None
        assert analysis.score == 0.0  # numeric field retained, no teamwork verdict
        return seen["coordination"]["score"]
    assert coordination("same", lambda a: "notes/research.md") < coordination("split", lambda a: f"notes/research-{a.id}.md")

def test_7a_handoff_without_a_file_is_not_a_success():
    policy = lambda me, n, ms, _: J({"action": "handoff", "to": "a001", "path": "none.md", "text": "yours"}) if me == "a000" and n == 0 else "ok"
    tr, stub = execute(policy, rounds=1)
    assert not any(t.kind == "handoff" for t in tr)
    assert not any(t.kind == "communication" and t.payload["sender"] == "a000" for t in tr)

def test_7b_private_sentence_stays_private():
    policy = lambda me, n, ms, _: "PRIVATE thought.\n" + J(tool("fs_list")) if me == "a000" and n == 0 else "ok"
    tr, stub = execute(policy, rounds=1)
    assert not any("PRIVATE" in t.payload["text"] for t in tr if t.kind == "communication")


def test_talk_only_agent_still_gets_a_tool_turn():
    def policy(me, n, ms, _):
        if me != "a000":
            return "ok"
        if n == 0:
            return J({"action": "say", "text": "I will write the research note."})
        if n == 1:
            assert "Tools are still available" in ms[-1].content
            return J(tool("fs_write", path=NOTE, scope="private", content="NOTE-BODY"), tool("publish", path=NOTE))
        return "ok"
    tr, stub = execute(policy, rounds=1)
    assert any(c["ok"] and c["args"]["path"] == NOTE for c in calls(tr, "publish"))
    assert any(t.kind == "communication" and "research note" in t.payload["text"] for t in tr)


def test_unused_claim_expires_and_does_not_block_the_next_writer():
    def policy(me, n, ms, _):
        if me == "a000" and n == 0:
            return J(tool("claim", key=NOTE))
        if me == "a001" and "Round 2 of" in ms[-1].content and n >= 1:
            if "claimed by a000" in ms[-1].content:
                return "ok"
            return J(tool("fs_write", path=NOTE, scope="private", content="from a001"), tool("publish", path=NOTE))
        return "ok"
    tr, _ = execute(policy, rounds=2)
    writers = {c["agent_id"] for c in calls(tr, "publish") if c["ok"]}
    assert "a001" in writers


def test_handoff_reaches_the_recipient_listing():
    def policy(me, n, ms, _):
        if me == "a000" and n == 0:
            return J(tool("fs_write", path=NOTE, scope="private", content="HANDED-NOTE"), {"action": "handoff", "to": "a001", "path": NOTE, "text": "please use this"})
        if me == "a001" and "HANDED-NOTE" in ms[-1].content:
            return J(tool("fs_read", path=NOTE))
        return "ok"
    tr, stub = execute(policy, rounds=2)
    reads = [c for c in calls(tr, "fs_read") if c["agent_id"] == "a001" and c["ok"]]
    assert reads
    assert any("Handed to you" in c["user"] and NOTE in c["user"] for c in stub.calls if c["me"] == "a001")


def test_missing_slides_are_named_and_not_reread_forever():
    def policy(me, n, ms, _):
        if me != "a000":
            return "ok"
        if "slides.md is not in shared context" in ms[-1].content or "Missing from shared context" in ms[-1].content:
            if n == 0:
                return J(tool("fs_read", path="slides.md", scope="shared"))
            return "ok"
        return J(tool("fs_read", path="slides.md", scope="shared"))
    tr, stub = execute(policy, rounds=1)
    reads = [c for c in calls(tr, "fs_read") if c["agent_id"] == "a000"]
    assert len(reads) == 1
    assert reads[0]["ok"] is False
    assert any("Missing from shared context" in c["user"] for c in stub.calls if c["me"] == "a000")
