"""Offline review. Run with the project's Python, from any directory. No live provider."""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sqlite3
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
ENGINE = PROJECT / "engine"
sys.path.insert(0, str(ENGINE))
os.environ.update(OPENAI_API_KEY="", MISTRAL_API_KEY="", PYTHONPATH=str(ENGINE))

from swarm_lab.config import Settings
from swarm_lab.experiments.catalog import experiment_catalog
from swarm_lab.experiments.plugin import required_artifact_report
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult

# Group only named deterministic checks. Do not count the full regression suite twice.
CHECKS = {
    "primitives": ["fs_write_scope", "unfulfilled_claim", "ledger_cache"],
    "agent_harness": ["agent_capabilities", "budget_admission"],
    "agent_runtime": ["agent_turn", "no_progress_schedule"],
    "communication": ["collaboration", "harness_units::test_bus_delivers_only_to_recipients"],
    "independent_execution": ["scheduler", "durable_activations"],
    "collaboration": ["work_board", "study_registration::test_shared_board_dependency_with_perturbed_and_withheld_input"],
    "social_dynamics": ["experiments::test_majority_committed_minority_holds",
                        "experiments::test_public_goods_individual_reward_free_rides_more",
                        "experiments::test_competing_incentives_neighbor_and_global"],
    "release": ["release"],
    "evidence": ["runtime_telemetry", "teamwork_analysis_evidence"],
}


def regressions(root):
    cases = {}
    for layer, names in CHECKS.items():
        for name in names:
            file, _, test = name.partition("::")
            cases["test_" + file, test] = layer
    report = root / "cases.xml"
    args = ["engine/tests/" + file + ".py" + ("::" + test if test else "") for file, test in cases]
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", *args, "--junitxml", str(report)],
                          cwd=PROJECT, capture_output=True, text=True, timeout=300)
    if proc.returncode not in (0, 1) or not report.is_file():
        raise RuntimeError((proc.stdout + proc.stderr)[-2200:])
    groups = {layer: Counter() for layer in CHECKS}
    failures = []
    for case in ET.parse(report).iter("testcase"):
        file = case.attrib["classname"].split(".")[-1]
        name = case.attrib["name"].split("[")[0]
        layer = cases.get((file, name)) or cases[file, ""]
        result = next((tag for tag in ("failure", "error", "skipped") if case.find(tag) is not None), "passed")
        groups[layer][result] += 1
        if result != "passed":
            failures.append([layer, case.attrib["name"], result])
    if any(not value for value in groups.values()) or (proc.returncode and not failures):
        raise RuntimeError("Incomplete test collection")
    return {"by_layer": groups, "exceptions": failures}


class LocalPolicy:
    """Send known actions through the real study engine with an in-process provider."""
    name = "openai"
    default_model = "local-fixture"

    def __init__(self, actions):
        self.actions = actions
        self.prompts = {}
        self.calls = Counter()

    def available(self):
        return True

    async def complete(self, messages, *, model=None, max_tokens=2048):
        identity = re.search(r"You are (a\d+)", messages[0].content)[1]
        self.prompts.setdefault(identity, []).append(messages[-1].content)
        self.calls[identity] += 1
        actions = [{"action": "pass"}]
        if isinstance(self.actions, dict):
            plan = self.actions.get(identity, [])
            if self.calls[identity] <= len(plan):
                actions = plan[self.calls[identity] - 1]
        elif identity == "a000" and self.calls[identity] == 1:
            actions = self.actions
        return CompletionResult(text=json.dumps({"actions": actions}), provider=self.name,
                                model=self.default_model, input_tokens=30, output_tokens=10, latency_ms=1)


async def probe(root, actions, *, study="mobile_planner", n=4, steps=1, schedule="rounds"):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    policy = LocalPolicy(actions)
    registry._providers["openai"] = policy
    manager = RunManager(root / "runs.sqlite", registry)
    try:
        rec = await manager.start(dict(experiment=study, provider="openai", model=policy.default_model,
                                       n_agents=n, rounds=steps, scheduling=schedule, topology="ring",
                                       purpose="work", mentor_enabled=False, concurrency=1))
        await asyncio.wait_for(manager._tasks[rec.id], timeout=30)
        run = manager.get(rec.id)
        if run.stop_reason in {"provider_error", "error"}:
            raise RuntimeError(run.error)
        msgs = manager.store.list_messages(rec.id)
        delivered = sorted({peer for m in msgs if m.sender == "a000" for peer in m.recipients})
        seen = sorted(a for a, prompts in policy.prompts.items() if a != "a000" and
                      any("marker-6789" in prompt for prompt in prompts))
        events = manager.store.list_events(rec.id)
        receipts = [e.payload for e in events if e.kind == "action" and e.agent_id == "a000"]
        writes = [t.payload for t in manager.store.list_traces(rec.id, kind="file_write")]
        return dict(status=run.status, stop=run.stop_reason,
                    writes=[[w.get("agent_id"), w.get("path")] for w in writes if w.get("scope") == "shared"],
                    task_success=run.metrics.task_success if run.metrics else None,
                    winner=run.metrics.convention_winner if run.metrics else None,
                    recipients=delivered, seen_in_peer_prompts=seen, sender_calls=policy.calls["a000"],
                    receipts=[{"action": x["tried"].get("tool") or x["tried"]["action"], "ok": x["ok"]} for x in receipts],
                    agents_called=sorted(policy.calls))
    finally:
        manager.close()


def decision_controls():
    """External grading examples only. A fixed rule lets us test decisions separately from text."""
    eligible = {"a000", "a001", "a002"}
    choices = {"A", "B"}
    def grade(ballots):
        votes = {}
        for voter, revision, choice in ballots:
            if voter not in eligible or revision != 1 or choice not in choices | {"abstain"}:
                return "invalid"
            if voter in votes:
                return "invalid"
            votes[voter] = choice
        if len(votes) < 2:
            return "no_quorum"
        tally = Counter(votes.values())
        return next((option for option in sorted(choices) if tally[option] >= 2), "undecided")

    a,b,c = ("a000",1,"A"), ("a001",1,"A"), ("a002",1,"B")
    cases = {
        "empty": ([], "no_quorum"), "one": ([a], "no_quorum"),
        "majority": ([a,b,c], "A"), "permuted": ([c,b,a], "A"),
        "pivotal_vote_changed": ([a,("a001",1,"B"),c], "B"),
        "pivotal_vote_withheld": ([a,c], "undecided"),
        "abstention": ([a,("a001",1,"abstain"),c], "undecided"),
        "duplicate": ([a,a,c], "invalid"), "foreign_voter": ([a,("a003",1,"A")], "invalid"),
        "stale_proposal": ([a,("a001",0,"A")], "invalid"),
    }
    return {name: {"expected": expected, "actual": grade(ballots)} for name,(ballots,expected) in cases.items()}


def live_summary():
    # Optional, read-only. Use the two recorded run IDs, never search unrelated databases.
    manifest = json.loads((PROJECT / "docs/evaluations/live-smoke-campaign.json").read_text())
    db = Path(manifest["workspace"]) / "runs.sqlite"
    if not db.is_file():
        return {"available": False}
    result = {}
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        for run in manifest["results"]:
            events = [(seq, kind, agent, json.loads(payload)) for seq,kind,agent,payload in conn.execute(
                "SELECT seq,kind,agent_id,payload_json FROM events WHERE run_id=? ORDER BY seq", (run["id"],))]
            if not events:
                result[run["id"]] = {"available": False}
                continue
            prompts = [(s,a,p["messages"][-1]["content"]) for s,k,a,p in events if k=="prompt"]
            pairs = [(s,a,r,p["text"]) for s,k,a,p in events if k=="message" for r in p["recipients"]]
            matched = sum(any(i > s and b == r and f"{a}: {text}" in q for i,b,q in prompts)
                          for s,a,r,text in pairs)
            calls = Counter((p["tried"].get("tool") or p["tried"]["action"])
                            for s,k,a,p in events if k=="action" and p.get("ok"))
            result[run["id"]] = dict(recorded_recipient_pairs=len(pairs), exact_later_prompt_matches=matched,
                                     successful_actions=calls, provider_prompts=len(prompts),
                                     budget_exhausted=run["budget"]["exhausted"], stop=run["stop_reason"])
    finally:
        conn.close()
    return result


async def evaluate(root):
    results = {}
    marker = "marker-6789"
    for kind in ("say", "meet"):
        for recipient in ("a001", "a002"):
            target = {"with": [recipient]} if kind == "meet" else {"to": recipient}
            name = f"{kind}_to_{recipient}"
            row = await probe(root, [{"action": kind, "text": marker, **target}])
            expected = ["a001"] if recipient == "a001" else []
            row["expected"] = expected
            row["audience_ok"] = row["recipients"] == row["seen_in_peer_prompts"] == expected
            row["dispatch_ok"] = any(r["action"] == kind and r["ok"] == bool(expected) for r in row["receipts"])
            results[name] = row
    for mode in ("rounds", "independent"):
        results["claim_then_message_" + mode] = await probe(root, {"a000": [
            [{"action": "tool", "tool": "claim", "args": {"key": "planner.json"}}],
            [{"action": "say", "text": marker}],
            [{"action": "tool", "tool": "fs_write", "args": {
                "path": "notes/after.md", "scope": "shared", "content": "Continuation."}}]
        ]}, schedule=mode)
        results["disjoint_work_" + mode] = await probe(root, {
            agent: [[{"action": "tool", "tool": "fs_write", "args": {
                "path": f"notes/{agent}.md", "scope": "shared", "content": f"Output from {agent}."}}]]
            for agent in ("a000", "a001", "a002", "a003")
        }, schedule=mode)
    results["rule_without_ballots"] = await probe(root, [
        {"action": "tool", "tool": "fs_write", "args": {
            "scope": "shared", "path": "mechanism.md", "content": "No decision was made."}}],
        study="mechanism_vote", n=3)
    results["report_without_ballots"] = await probe(root, [
        {"action": "tool", "tool": "fs_write", "args": {
            "scope": "shared", "path": "mechanism.md",
            "content": "## Majority\nMore than half suffice.\n## Consensus\nEveryone must agree."}}],
        study="mechanism_vote", n=3)
    gates = {}
    for spec in experiment_catalog()["experiments"]:
        if spec.get("runner") != "teamwork":
            continue
        study = get_teamwork_plugin(spec["id"])
        space = SwarmSpace(root / spec["id"], ["a000"])
        files = study.observation.artifact_names
        before = required_artifact_report(study, space)
        for path in files:
            space.shared.write(path, "No decision was made.", agent_id="a000", round_index=1)
        after = required_artifact_report(study, space)
        gates[spec["id"]] = {"protocol": study.turn_protocol, "files": list(files),
                             "empty_accepted": before["ok"], "placeholder_accepted": after["ok"]}
    return {"action_probes": results, "submission_gates": gates,
            "ui_default_strict_chat_models": experiment_catalog()["strict_capstone_models"]}


def main():
    with tempfile.TemporaryDirectory(prefix="swarm-check-") as directory:
        root = Path(directory)
        data = asyncio.run(evaluate(root))
        data["regressions"] = regressions(root)
    data["past_live_traces"] = live_summary()
    data["external_decision_grader_controls"] = decision_controls()
    data["classification"] = "Offline fixtures and structural gates. No live model quality measured."
    data["revision"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
    data["uncommitted"] = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=PROJECT))
    probes = data["action_probes"]
    gaps = [key for key,r in probes.items() if not r.get("audience_ok", True) or not r.get("dispatch_ok", True)]
    if any(case["actual"] != case["expected"] for case in data["external_decision_grader_controls"].values()):
        gaps.append("reference_grader")
    report = probes["report_without_ballots"]
    if report["status"] != "failed" or report["stop"] != "no_quorum" or report["task_success"] or report["winner"]:
        gaps.append("report_without_ballots")
    if probes["rule_without_ballots"]["task_success"]:
        gaps.append("unsubstantiated_decision")
    for mode in ("rounds", "independent"):
        if ["a000", "notes/after.md"] not in probes["claim_then_message_" + mode]["writes"]:
            gaps.append("claim_then_message_" + mode)
        actual = probes["disjoint_work_" + mode]["writes"]
        expected = [[f"a{i:03d}", f"notes/a{i:03d}.md"] for i in range(4)]
        if sorted(actual) != expected:
            gaps.append("disjoint_work_" + mode)
    for study, gate in data["submission_gates"].items():
        if gate["empty_accepted"] or gate["placeholder_accepted"]:
            gaps.append("invalid_artifact_" + study)
    data["behavioral_gaps"] = gaps
    print(json.dumps(data, indent=2))
    return int(bool(gaps or data["regressions"]["exceptions"]))


if __name__ == "__main__":
    sys.exit(main())
