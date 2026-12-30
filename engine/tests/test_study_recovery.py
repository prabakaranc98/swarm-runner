"""Crash and restart the same lab runs through the normal manager and API."""

import json
import runpy
import select
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.planner.plugin import SCHEMA_EXAMPLE, PlannerPlugin
from swarm_lab.harness.skills import Skill
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.workspace import Workspace
from swarm_lab.main import app
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.schemas import CompletionResult, ProviderStatus

SLIDES = """---
marp: true
---
# Lab briefing

Observed behavior in 2026.

---
# Scenario for 2027

The road ahead has measurable milestones.
"""


class CursorProvider:
    name = "openai"
    default_model = "fixture"

    def __init__(self, first_batch=False, experiment="capstone_roundup", with_board=False):
        self.first_batch = first_batch
        self.with_board = with_board
        self.deliverables = {
            "capstone_roundup": {"slides.md": SLIDES},
            "mobile_planner": {"planner.json": SCHEMA_EXAMPLE.model_dump_json()},
            "lunchbox_design": {
                "design.md": "# Design\nAn inset latch keeps the front face clear.",
                "lunchbox.html": "<svg><title>Tray plan</title><rect width='45' height='32'/></svg>",
            },
        }[experiment]
        self.calls = 0

    def available(self):
        return True

    def status(self):
        return ProviderStatus(name=self.name, available=True, default_model=self.default_model)

    def strict_bound(self, model, max_tokens):
        return 2000

    async def complete(self, messages, *, model, max_tokens):
        self.calls += 1
        actions = [{"action": "pass"}]
        if self.first_batch and self.calls == 1:
            actions = []
            for path, content in self.deliverables.items():
                actions.extend([
                    {"action": "tool", "tool": "fs_write", "args": {"path": path, "scope": "private", "content": content}},
                    {"action": "tool", "tool": "publish", "args": {"path": path}},
                ])
            if self.with_board:
                actions.insert(0, {"action": "tool", "tool": "work_update", "args": {"operation": "post", "title": "Review the planner"}})
        return CompletionResult(
            text=json.dumps({"actions": actions}), provider="openai", model=model,
            input_tokens=72, output_tokens=24, latency_ms=1,
        )

    async def complete_once(self, messages, *, model, max_tokens):
        response = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (72, 24), None, response)


class PhaseProvider(CursorProvider):
    async def complete(self, messages, *, model, max_tokens):
        if messages[-1].content.startswith("Critique round "):
            self.calls += 1
            return CompletionResult(
                text="Give the forecast a more specific signal.", provider=self.name, model=model,
                input_tokens=72, output_tokens=24, latency_ms=1,
            )
        return await super().complete(messages, model=model, max_tokens=max_tokens)


CHILD = r"""
import asyncio
import json
import runpy
import sys
import time

from swarm_lab.config import Settings
from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.providers.registry import ProviderRegistry

database, experiment, cut = sys.argv[1:]
store_seal = ActivationStore.seal_checkpoint
seal_turn = ActivationStore.seal_active_turn
claim_ready = ActivationStore.claim_ready
turn = TeamworkEngine._timed_turn
dispatch = TeamworkEngine._dispatch_action
mentor = TeamworkEngine._mentor_critique
send_signal = ActivationStore.signal

def report(run_id, stage):
    print(json.dumps({"run": run_id, "stage": stage}), flush=True)
    time.sleep(45)

def seal(self, run_id, phase, payload):
    result = store_seal(self, run_id, phase, payload)
    if cut == "sealed" and result and phase == "main" and sum(payload["positions"].values()) >= 3:
        report(run_id, cut)
    if cut == "wait_settled" and result and phase == "main" and self.status(run_id).get("waiting") == 1:
        report(run_id, cut)
    if result and phase == "between_phases":
        progress = payload["phase_progress"]
        checkpoint = (progress["next_phase"], progress["blog_rounds_completed"], len(progress["mentor_rounds"]))
        if checkpoint == {
            "main_complete": ("main_summary", 0, 0),
            "blog_start": ("blog", 0, 0),
            "blog_round": ("blog", 1, 0),
            "mentor_start": ("mentor", 0, 0),
            "mentor_cycle": ("mentor", 0, 1),
            "accounted_mentor": ("mentor", 0, 1),
            "before_finalize": ("finalization", 0, 2),
        }.get(cut):
            report(run_id, cut)
    return result

def after_cursor(self, activation, phase, snapshot):
    result = seal_turn(self, activation, phase, snapshot)
    if result and cut in {"reply_cursor", "action_cursor", "work_cursor"}:
        cursor = self.active_checkpoint(activation.run_id, phase)["turn_cursor"]
        if cursor["next_action"] == (0 if cut == "reply_cursor" else 1):
            report(activation.run_id, cut)
    if result and cut == "wait_cursor":
        cursor = self.active_checkpoint(activation.run_id, phase)["turn_cursor"]
        if cursor["receipts"] and cursor["receipts"][-1]["outcome"].get("yield_turn"):
            report(activation.run_id, cut)
    return result

async def after_effect(self, **kwargs):
    outcome = await turn(self, **kwargs)
    if cut == "unsettled" and kwargs["round_index"] == 1 and kwargs["agent"].id == "a000":
        report(kwargs["run_id"], cut)
    if cut == "blog_inflight" and kwargs["phase"] == "blog" and kwargs["follow_round"] == 2:
        report(kwargs["run_id"], cut)
    return outcome

async def after_critique(self, **kwargs):
    outcome = await mentor(self, **kwargs)
    if cut == "mentor_inflight":
        report(kwargs["run_id"], cut)
    return outcome

def after_reserving(self, run_id, **kwargs):
    claims = claim_ready(self, run_id, **kwargs)
    if cut == "reserved" and claims:
        assert kwargs["defer_start"]
        report(run_id, cut)
    return claims

async def before_receipt(self, **kwargs):
    result = await dispatch(self, **kwargs)
    if cut == "tool_effect" and kwargs["action"].get("tool") == "publish" and result["ok"]:
        report(kwargs["run_id"], cut)
    if cut == "live_tool_effect" and kwargs["action"].get("tool") == "fs_write" and result["ok"]:
        report(kwargs["run_id"], cut)
    if cut == "wait_after_projection" and kwargs["action"].get("tool") == "work_update" and result["ok"]:
        if result["result"]["work_item"]["revision"] == 2:
            report(kwargs["run_id"], cut)
    return result

def before_signal(self, run_id, topic, revision):
    peer_claim = topic == "work:1" and revision == 2
    if cut == "wait_signal_gap" and peer_claim:
        report(run_id, cut)
    result = send_signal(self, run_id, topic, revision)
    if cut == "wait_after_signal" and peer_claim:
        report(run_id, cut)
    return result

ActivationStore.seal_checkpoint = seal
ActivationStore.seal_active_turn = after_cursor
ActivationStore.claim_ready = after_reserving
TeamworkEngine._timed_turn = after_effect
TeamworkEngine._dispatch_action = before_receipt
TeamworkEngine._mentor_critique = after_critique
ActivationStore.signal = before_signal

class LostProvider:
    name = "openai"

    def available(self):
        return True

    def strict_bound(self, model, max_tokens):
        return 2000

    async def complete_once(self, *args, **kwargs):
        report(self.run_id, cut)

async def run():
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = LostProvider()
    if cut == "provider_effect":
        registry._providers["openai"] = provider
    if cut in {"reply_cursor", "action_cursor", "live_tool_effect", "work_cursor"}:
        provider = runpy.run_path("tests/test_study_recovery.py")["CursorProvider"](
            first_batch=True, experiment=json.loads(experiment)["experiment"], with_board=cut == "work_cursor",
        )
        registry._providers["openai"] = provider
    if cut == "accounted_mentor":
        provider = runpy.run_path("tests/test_study_recovery.py")["PhaseProvider"](first_batch=True)
        registry._providers["openai"] = provider
    if cut.startswith("wait_"):
        fixture = runpy.run_path("tests/test_work_board.py")
        provider = fixture["WorkBoardProvider"](fixture["OUTPUTS"]["mobile_planner"], wait_seconds=30)
        registry._providers["openai"] = provider
    manager = RunManager(database, registry)
    record = await manager.start(json.loads(experiment))
    provider.run_id = record.id
    await manager._tasks[record.id]

asyncio.run(run())
"""


def config(experiment):
    return {
        "experiment": experiment, "provider": "mock", "n_agents": 3, "scheduling": "independent",
        "concurrency": 1, "rounds": 8, "seed": 7, "purpose": "work", "mentor_enabled": False, "blog_rounds": 1,
    }


def launched(database, payload, cut):
    return subprocess.Popen(
        [sys.executable, "-c", CHILD, str(database), json.dumps(payload), cut],
        cwd=Path(__file__).resolve().parents[1], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def at_cut(process, cut):
    ready, _, _ = select.select([process.stdout], [], [], 20)
    assert ready, "Child did not reach the injected crash point"
    result = process.stdout.readline()
    if not result and process.poll() is not None:
        pytest.fail(process.stderr.read())
    marker = json.loads(result)
    assert marker["stage"] == cut
    return marker["run"]


def kill(process):
    if process.poll() is None:
        process.kill()
    assert process.wait(timeout=5) < 0


def wait_for_completed(client, run_id):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        record = client.get(f"/runs/{run_id}").json()
        if record["status"] not in {"queued", "running", "stopping"}:
            assert record["status"] == "completed", record.get("error")
            return record
        time.sleep(.025)
    pytest.fail("Run did not reach a terminal state")


@pytest.mark.parametrize("experiment,artifact,speak_policy,planned", [
    ("capstone_roundup", "slides.md", "all", 24),
    ("mobile_planner", "planner.json", "all", 24),
    ("lunchbox_design", "lunchbox.html", "all", 24),
    ("mobile_planner", "planner.json", "round_robin", 8),
])
def test_resume_each_study_after_process_loss(tmp_path, experiment, artifact, speak_policy, planned):
    path = tmp_path / "runs.sqlite"
    payload = {**config(experiment), "speak_policy": speak_policy}
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, payload, "sealed") as child:
        try:
            run_id = at_cut(child, "sealed")
            manager = reset_run_manager(path, registry)
            with TestClient(app) as client:
                before = client.get(f"/runs/{run_id}/events").json()["events"]
                assert client.get(f"/runs/{run_id}/runtime").json()["recovery"] is None
                assert client.post(f"/runs/{run_id}/resume").status_code == 409
                kill(child)
                assert client.get(f"/runs/{run_id}/replay?view=summary").json()["recovery"]["available"]
                assert client.post(f"/runs/{run_id}/resume", headers={"sec-fetch-site": "cross-site"}).status_code == 403
                assert client.post(f"/runs/{run_id}/resume").status_code == 200
                resumed = wait_for_completed(client, run_id)
                replay = client.get(f"/runs/{run_id}/replay").json()
                control = client.post("/runs", json=payload).json()
                uninterrupted = wait_for_completed(client, control["id"])
                assert resumed["budget"] == uninterrupted["budget"]
                out = manager.workspace_root / run_id / "shared" / artifact
                expected = manager.workspace_root / control["id"] / "shared" / artifact
                assert out.read_bytes() == expected.read_bytes()
        finally:
            if child.poll() is None:
                kill(child)

    events = replay["events"]
    assert events[:len(before)] == before
    assert sum(row["kind"] == "run_started" for row in events) == 1
    assert sum(row["kind"] == "run_resumed" for row in events) == 1
    main = [row["payload"]["assignment_id"] for row in events
            if row["kind"] == "agent_turn" and row["payload"]["phase"] == "main" and row["payload"]["stage"] == "finished"]
    assert len(main) == len(set(main)) == planned
    assert replay["teamwork"]["execution"]["worker_backend"] == "durable_sqlite"
    assert replay["teamwork"]["execution"]["main_turns_planned"] == planned
    if speak_policy == "round_robin":
        assert set(main) == {f"main.{tick}.a{(tick - 1) % 3:03d}" for tick in range(1, 9)}
        completed = [row["payload"]["round"] for row in events if row["kind"] == "round_ended"]
        assert completed == list(range(1, 9))


def test_resume_holds_an_activation_with_unsettled_workspace_effects(tmp_path):
    path = tmp_path / "runs.sqlite"
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, config("mobile_planner"), "unsettled") as child:
        try:
            run_id = at_cut(child, "unsettled")
            kill(child)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        response = client.post(f"/runs/{run_id}/resume")
        assert response.status_code == 409
        assert "unfinished effects" in response.json()["detail"]
        assert not client.get(f"/runs/{run_id}/runtime").json()["recovery"]["available"]
        assert (manager.workspace_root / run_id / "shared" / "planner.json").is_file()
        assert not any(row.kind == "run_resumed" for row in manager.store.list_events(run_id))


@pytest.mark.parametrize("cut,next_phase", [
    ("main_complete", "main_summary"),
    ("blog_start", "blog"),
    ("blog_round", "blog"),
    ("mentor_start", "mentor"),
    ("mentor_cycle", "mentor"),
    ("before_finalize", "finalization"),
])
def test_capstone_continues_after_completed_phase_work(tmp_path, cut, next_phase):
    path = tmp_path / "runs.sqlite"
    payload = {**config("capstone_roundup"), "blog_rounds": 2, "mentor_enabled": True,
               "mentor_critique_rounds": 2, "mentor_revision_rounds": 1}
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, payload, cut) as child:
        try:
            run_id = at_cut(child, cut)
            kill(child)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        before = client.get(f"/runs/{run_id}/events").json()["events"]
        recovery = client.get(f"/runs/{run_id}/runtime").json()["recovery"]
        assert recovery["available"] and recovery["next_phase"] == next_phase
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        resumed = wait_for_completed(client, run_id)
        replay = client.get(f"/runs/{run_id}/replay").json()
        control = client.post("/runs", json=payload).json()["id"]
        uninterrupted = wait_for_completed(client, control)
        control_view = client.get(f"/runs/{control}/replay").json()

    assert resumed["budget"] == uninterrupted["budget"]
    for relative in ("slides.md", "blog/a000.md", "blog/a001.md", "blog/a002.md"):
        output = manager.workspace_root / run_id / "shared" / relative
        expected = manager.workspace_root / control / "shared" / relative
        assert output.read_bytes() == expected.read_bytes()

    events = replay["events"]
    assert events[:len(before)] == before
    assert [row["payload"]["next_phase"] for row in events if row["kind"] == "run_resumed"] == [next_phase]
    assert sum(row["kind"] == "follow_up_started" for row in events) == 1
    assert sum(row["kind"] == "mentor_critique" for row in events) == 2
    finished = [row["payload"]["assignment_id"] for row in events
                if row["kind"] == "agent_turn" and row["payload"]["stage"] == "finished"]
    assert len(finished) == len(set(finished)) == 36
    assert replay["teamwork"]["mentor_rounds"] == control_view["teamwork"]["mentor_rounds"]
    assert replay["teamwork"]["memory"]["summaries"] == control_view["teamwork"]["memory"]["summaries"]
    assert replay["phases"] == control_view["phases"]
    assert [(item["id"], item["completed"], item["last_round"]) for item in replay["phases"]] == [
        ("main", 8, 8), ("blog", 2, 10), ("mentor.1", 1, 11), ("mentor.2", 1, 12),
    ]
    assert all(item["state"] == "complete" for item in replay["phases"])


@pytest.mark.parametrize("cut", ["blog_inflight", "mentor_inflight"])
def test_in_progress_follow_up_is_fenced_against_replay(tmp_path, cut):
    path = tmp_path / "runs.sqlite"
    payload = {**config("capstone_roundup"), "blog_rounds": 2, "mentor_enabled": True}
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, payload, cut) as child:
        try:
            run_id = at_cut(child, cut)
            kill(child)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        assert client.get(f"/runs/{run_id}/runtime").json()["recovery"]["available"] is False
        assert client.post(f"/runs/{run_id}/resume").status_code == 409
        assert not any(event.kind == "run_resumed" for event in manager.store.list_events(run_id))


def test_resume_does_not_reissue_a_settled_critique(tmp_path):
    path = tmp_path / "runs.sqlite"
    payload = {**config("capstone_roundup"), "provider": "openai", "model": "fixture",
               "n_agents": 1, "rounds": 2, "mentor_enabled": True,
               "mentor_critique_rounds": 2, "mentor_revision_rounds": 1}
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = PhaseProvider()
    with launched(path, payload, "accounted_mentor") as child:
        try:
            run_id = at_cut(child, "accounted_mentor")
            kill(child)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        resumed = wait_for_completed(client, run_id)
        registry._providers["openai"] = PhaseProvider(first_batch=True)
        control = client.post("/runs", json=payload).json()["id"]
        uninterrupted = wait_for_completed(client, control)

    assert resumed["budget"] == uninterrupted["budget"]
    attempts = [row.payload for row in manager.store.list_traces(run_id, kind="model_attempt")
                if row.payload["state"] == "settled"]
    assert len({row["attempt_id"] for row in attempts}) == len(attempts)
    assert [row["turn_id"] for row in attempts if row.get("phase") == "mentor"] == ["mentor.1", "mentor.2"]
    assert resumed["budget"]["tokens_used"] == 96 * len(attempts)


def test_resume_can_reclaim_reserved_slots_that_never_began(tmp_path):
    path = tmp_path / "runs.sqlite"
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, {**config("mobile_planner"), "concurrency": 2}, "reserved") as child:
        try:
            run_id = at_cut(child, "reserved")
        finally:
            if child.poll() is None:
                kill(child)

    reset_run_manager(path, registry)
    with TestClient(app) as client:
        assert client.get(f"/runs/{run_id}/effects").json()["summary"]["total"] == 0
        assert client.get(f"/runs/{run_id}/runtime").json()["recovery"]["available"]
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        wait_for_completed(client, run_id)
        view = client.get(f"/runs/{run_id}/runtime").json()
        assert view["runtime"]["stages"]["finished"] == 24
        assert view["runtime"]["peak_active_turns"] == 2


def test_resume_refuses_a_changed_installed_skill_until_its_original_version_is_restored(tmp_path, monkeypatch):
    from swarm_lab.experiments.registry import get_teamwork_plugin

    path = tmp_path / "runs.sqlite"
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, config("mobile_planner"), "sealed") as child:
        try:
            run_id = at_cut(child, "sealed")
        finally:
            if child.poll() is None:
                kill(child)

    reset_run_manager(path, registry)
    plugin = get_teamwork_plugin(PlannerPlugin().id)
    original, = plugin.skills
    changed = Skill(original.name, original.version, original.description, "Use a different design criterion.")
    with TestClient(app) as client:
        with monkeypatch.context() as patched:
            patched.setattr(plugin, "skills", (changed,))
            runtime = client.get(f"/runs/{run_id}/runtime").json()
            assert runtime["recovery"]["available"] is False
            refused = client.post(f"/runs/{run_id}/resume")
            assert refused.status_code == 409 and "installed capabilities" in refused.json()["detail"]
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        wait_for_completed(client, run_id)


def test_resume_preserves_the_original_context_documents(tmp_path):
    path = tmp_path / "runs.sqlite"
    documents = [{"id": "brief", "title": "Design brief", "content": "Original research question.", "agents": ["a000"]}]
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, {**config("mobile_planner"), "context_documents": documents}, "sealed") as child:
        try:
            run_id = at_cut(child, "sealed")
            kill(child)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client, sqlite3.connect(path) as db:
        original, = db.execute("SELECT documents_json FROM run_context WHERE run_id = ?", (run_id,)).fetchone()
        assert client.get(f"/runs/{run_id}/runtime").json()["recovery"]["available"]
        changed = json.dumps([{**documents[0], "content": "Changed after process loss."}])
        for replacement in (changed, "{"):
            db.execute("UPDATE run_context SET documents_json = ? WHERE run_id = ?", (replacement, run_id))
            db.commit()
            assert client.get(f"/runs/{run_id}/runtime").json()["recovery"]["available"] is False
            response = client.post(f"/runs/{run_id}/resume")
            assert response.status_code == 409 and "context" in response.json()["detail"]
        db.execute("UPDATE run_context SET documents_json = ? WHERE run_id = ?", (original, run_id))
        db.commit()
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        wait_for_completed(client, run_id)
        assert [doc.model_dump() for doc in manager.store.context_documents(run_id)] == documents


@pytest.mark.parametrize("cut,kind", [("provider_effect", "provider"), ("tool_effect", "action")])
def test_effect_dispatch_survives_process_loss_without_a_receipt(tmp_path, cut, kind):
    config_data = config("capstone_roundup" if kind == "provider" else "mobile_planner")
    if kind == "provider":
        config_data.update(provider="openai", model="fixture", budget_tokens=10000)
    path = tmp_path / "runs.sqlite"
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    with launched(path, config_data, cut) as child:
        try:
            run_id = at_cut(child, cut)
        finally:
            if child.poll() is None:
                kill(child)

    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        projection = client.get(f"/runs/{run_id}/effects?unresolved=true").json()
        assert projection["total_matching"] == 1
        [entry] = projection["effects"]
        assert (entry["kind"], entry["state"]) == (kind, "open")
        assert client.post(f"/runs/{run_id}/resume").status_code == 409
        if kind == "provider":
            assert entry["reservation_kind"] == "verified" and entry["reserved_tokens"] == 2000
            assert projection["summary"]["open_verified_tokens"] == 2000
            assert "input_tokens" not in entry
        else:
            assert entry["operation"] == "publish" and "receipt" not in entry
            assert entry["resource"] == {"path": "planner.json", "scope": "shared"}
            assert (manager.workspace_root / run_id / "shared" / "planner.json").is_file()
            evidence = client.get(f"/runs/{run_id}/effects?limit=100").json()["effects"]
            assert any(row.get("receipt", {}).get("write", {}).get("sha256")
                       for row in evidence if row.get("receipt", {}).get("write"))


def test_workspace_keeps_committed_version_if_process_dies_before_atomic_replace(tmp_path):
    workspace = Workspace(tmp_path)
    committed = workspace.write("draft.md", "A complete first version", agent_id="a000", round_index=1)
    child = r"""
import os
import sys
import time
from pathlib import Path
from swarm_lab.harness.workspace import Workspace

def stop_before_replace(source, _destination):
    assert Path(source).read_text() == "Updated version" * 1000
    print("replacement staged", flush=True)
    time.sleep(45)

os.replace = stop_before_replace
Workspace(Path(sys.argv[1])).write("draft.md", "Updated version" * 1000, agent_id="a000", round_index=2)
"""
    with subprocess.Popen(
        [sys.executable, "-c", child, str(tmp_path)], cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE, text=True,
    ) as process:
        try:
            ready, *_ = select.select([process.stdout], [], [], 10)
            assert ready and process.stdout.readline().strip() == "replacement staged"
        finally:
            if process.poll() is None:
                kill(process)

    data, provenance = workspace.read_version("draft.md")
    assert data == "A complete first version"
    assert provenance == {"write_id": committed["write_id"], "sha256": committed["sha256"]}
    assert workspace.list_files() == ["draft.md"]
    assert workspace.ledger() == [committed]


@pytest.mark.parametrize("experiment,cut,completed_actions,attempt_count", [
    ("capstone_roundup", "reply_cursor", 0, 3),
    ("capstone_roundup", "action_cursor", 1, 3),
    ("mobile_planner", "action_cursor", 1, 2),
    ("mobile_planner", "work_cursor", 1, 2),
    ("lunchbox_design", "reply_cursor", 0, 2),
    ("lunchbox_design", "action_cursor", 1, 2),
])
def test_resume_action_cursor_does_not_repeat_provider_call_or_acknowledged_effect(
    tmp_path, experiment, cut, completed_actions, attempt_count,
):
    path = tmp_path / "runs.sqlite"
    payload = {**config(experiment), "provider": "openai", "model": "fixture", "n_agents": 1, "rounds": 1}
    with launched(path, payload, cut) as child:
        try:
            run_id = at_cut(child, cut)
        finally:
            if child.poll() is None:
                kill(child)

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    provider = CursorProvider(experiment=experiment)
    registry._providers["openai"] = provider
    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        assert "saved action cursor" in client.get(f"/runs/{run_id}/runtime").json()["recovery"]["detail"]
        assert client.post(f"/runs/{run_id}/resume").status_code == 200
        record = wait_for_completed(client, run_id)
        assert record["budget"]["tokens_used"] == attempt_count * 96
        assert provider.calls == attempt_count - 1
        replay = client.get(f"/runs/{run_id}/replay").json()
        resumed = next(row["payload"] for row in replay["events"] if row["kind"] == "run_resumed")
        assert resumed["action_cursor"]["acknowledged_actions"] == completed_actions
        attempts = [row["payload"] for row in replay["trace"]
                    if row["kind"] == "model_attempt" and row["payload"]["state"] == "dispatch"]
        assert [row["attempt_id"] for row in attempts] == [f"r{i + 1}" for i in range(attempt_count)]
        actions = [row["payload"]["action_id"] for row in replay["trace"] if row["kind"] == "tool_call"]
        action_count = 2 * len(provider.deliverables) + (cut == "work_cursor")
        assert actions == [f"1.a000.1.{index}" for index in range(1, 1 + action_count)]
        if cut == "work_cursor":
            board = replay["teamwork"]["work_board"]
            assert board["counts"] == {"open": 1}
            assert board["items"][0]["title"] == "Review the planner"
        runtime = replay["teamwork"]["runtime"]
        assert runtime["stages"]["resumed"] == 1 and runtime["active_turns"] == 0
        for name, content in provider.deliverables.items():
            assert (manager.workspace_root / run_id / "shared" / name).read_text() == content


def test_active_tool_invalidates_saved_cursor_before_dispatch(tmp_path):
    path = tmp_path / "runs.sqlite"
    payload = {**config("capstone_roundup"), "provider": "openai", "model": "fixture", "n_agents": 1, "rounds": 1}
    with launched(path, payload, "live_tool_effect") as child:
        try:
            run_id = at_cut(child, "live_tool_effect")
        finally:
            if child.poll() is None:
                kill(child)

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        [open_effect] = client.get(f"/runs/{run_id}/effects?unresolved=true").json()["effects"]
        assert open_effect["operation"] == "fs_write" and open_effect["state"] == "open"
        assert client.post(f"/runs/{run_id}/resume").status_code == 409
    assert (manager.workspace_root / run_id / "agents" / "a000" / "slides.md").read_text() == SLIDES


@pytest.mark.parametrize("cut", ["wait_cursor", "wait_settled", "wait_signal_gap", "wait_after_signal", "wait_after_projection"])
def test_process_loss_during_work_wait_recovers_board_update_before_projection(tmp_path, cut):
    path = tmp_path / "runs.sqlite"
    payload = {**config("mobile_planner"), "provider": "openai", "model": "fixture", "n_agents": 2, "rounds": 2}
    with launched(path, payload, cut) as child:
        try:
            run_id = at_cut(child, cut)
        finally:
            if child.poll() is None:
                kill(child)

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    fixture = runpy.run_path(str(Path(__file__).with_name("test_work_board.py")))
    registry._providers["openai"] = fixture["WorkBoardProvider"](fixture["OUTPUTS"]["mobile_planner"], wait_seconds=30)
    manager = reset_run_manager(path, registry)
    with TestClient(app) as client:
        if cut in {"wait_signal_gap", "wait_after_signal", "wait_after_projection"}:
            [interrupted] = client.get(f"/runs/{run_id}/effects?unresolved=true").json()["effects"]
            assert (interrupted["operation"], interrupted["state"]) == ("work_update", "open")
            from swarm_lab.harness.work_board import WorkBoard

            board = WorkBoard(manager.workspace_root / run_id / "work-board.sqlite", {"a000", "a001"})
            try:
                [item] = board.list_items({"id": 1})["items"]
                assert (item["state"], item["revision"]) == ("claimed", 2)
            finally:
                board.close()
        response = client.post(f"/runs/{run_id}/resume")
        if cut == "wait_after_projection":
            assert response.status_code == 409
            return
        assert response.status_code == 200, response.json()
        wait_for_completed(client, run_id)
        replay = client.get(f"/runs/{run_id}/replay").json()
        assert replay["teamwork"]["work_board"]["counts"] == {"done": 1}
        waits = [row for row in replay["trace"] if row["kind"] == "tool_call" and row["payload"]["tool"] == "work_wait"]
        assert len(waits) == 1
        wakes = [row for row in replay["trace"] if row["kind"] == "agent_turn" and row["payload"]["stage"] == "woke"]
        assert len(wakes) == 1 and wakes[0]["payload"]["outcome"] == "board_revision"
        assert not (manager.workspace_root / run_id / "shared" / "after-wait.md").exists()
        effects = client.get(f"/runs/{run_id}/effects").json()["effects"]
        [claim] = [row for row in effects if (row.get("receipt", {}).get("work_item") or {}).get("revision") == 2]
        assert claim["state"] == "returned" and claim["receipt"]["work_item"]["owner"] == "a001"
        tool_calls = [row for row in replay["trace"] if row["kind"] == "tool_call" and row["payload"].get("action_id") == claim["action_id"]]
        assert len(tool_calls) == 1
        attempts = [row for row in replay["trace"] if row["kind"] == "model_attempt" and
                    row["payload"].get("turn_id") == claim["turn_id"] and row["payload"]["state"] == "dispatch"]
        assert len(attempts) == 1
        if cut in {"wait_signal_gap", "wait_after_signal"}:
            assert interrupted["dispatches"] == 1 and claim["dispatches"] == 2
            assert claim["id"] == interrupted["id"]
        assert client.get(f"/runs/{run_id}/effects?unresolved=true").json()["total_matching"] == 0
