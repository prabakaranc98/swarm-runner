import asyncio
import json
import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from swarm_lab.config import Settings
from swarm_lab.experiments.planner.plugin import SCHEMA_EXAMPLE
from swarm_lab.harness.activation_store import ActivationStore
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.work_board import WorkBoard
from swarm_lab.harness.workspace import Workspace
from swarm_lab.providers.bounded import AttemptReply
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult


def test_board_serializes_claims_and_keeps_receipts_after_reopening(tmp_path):
    shared = Workspace(tmp_path / "shared")
    path = tmp_path / "board.sqlite"
    agents = ["a000", "a001", "a002"]
    board, peer_board = (WorkBoard(path, agents) for _ in range(2))
    post = {"operation": "post", "title": "Make a design", "suggested_peer": "a002", "_operation_id": "post"}
    try:
        initial = board.update("a000", shared, post)

        def claim(instance, agent):
            return instance.update(agent, shared, {"operation": "claim", "id": 1, "revision": 1, "_operation_id": agent})

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(claim, instance, agent) for instance, agent in ((board, "a001"), (peer_board, "a002"))]
        winner, = [task.result()["work_item"]["owner"] for task in futures if task.exception() is None]
        conflict, = [task.exception() for task in futures if task.exception() is not None]
        assert isinstance(conflict, ValueError) and "revision 2" in str(conflict)
        complete = {"operation": "complete", "id": 1, "revision": 2, "path": "answer.md", "_operation_id": "finish"}
        with pytest.raises(ValueError, match="current owner"):
            board.update("a000", shared, complete)
        with pytest.raises(ValueError, match="Publish answer.md"):
            board.update(winner, shared, complete)
        written = shared.write("answer.md", "Results", agent_id=winner, round_index=1)
        done = board.update(winner, shared, complete)
        assert done["work_item"]["artifact"]["write_id"] == written["write_id"]
    finally:
        board.close()
        peer_board.close()

    reopened = WorkBoard(path, agents)
    try:
        assert reopened.update("a000", shared, post) == initial
        assert reopened.update(winner, shared, complete) == done
        with pytest.raises(ValueError, match="different work"):
            reopened.update("a000", shared, {**post, "title": "Different design"})
        assert reopened.list_items({"state": "done"}) == {"items": [done["work_item"]], "next_after": None}
        assert [item["id"] for item in reopened.list_items({})["items"]] == [1]
    finally:
        reopened.close()


OUTPUTS = {
    "capstone_roundup": {"slides.md": "---\nmarp: true\n---\n# 2026\nObserved results.\n\n---\n# 2027\nConditional forecast.\n"},
    "mobile_planner": {"planner.json": SCHEMA_EXAMPLE.model_dump_json()},
    "lunchbox_design": {"design.md": "# Design\nChild-sized split tray.", "lunchbox.html": "<!doctype html><canvas></canvas>"},
}
TITLE = "Prepare the shared deliverable"
DETAIL = "Publish the result under the study's artifact name."


class WorkBoardProvider:
    """Same board-driven policy for either teammate, exercised through normal provider turns."""

    name = "openai"
    default_model = "fixture"

    def __init__(self, files, *, wait_seconds=None, solo=False):
        self.files = files
        self.artifact = next(reversed(files))
        self.wait_seconds = wait_seconds
        self.solo = solo

    def available(self):
        return True

    def strict_bound(self, model, max_tokens):
        return 1700

    async def complete_once(self, messages, *, model, max_tokens):
        result = await self.complete(messages, model=model, max_tokens=max_tokens)
        return AttemptReply(model, (50, 30), None, result)

    async def complete(self, messages, *, model, max_tokens):
        prompt = "\n".join(message.content for message in messages)
        system = messages[0].content
        identity = re.search(r"You are (a\d+)", system)[1]
        peer = "a001" if identity == "a000" else "a000"
        active = re.search(r"(?m)^- #(\d+) v(\d+) · ([^·]+) · " + TITLE + "$", prompt)
        actions = [{"action": "pass"}]
        if "Work wait expired for item #1" in prompt and self.solo:
            if f"- {self.artifact} (author " not in prompt:
                actions = [self.tool("fs_write", path=name, scope="shared", content=content) for name, content in self.files.items()]
        elif "Work item #1 reached revision" in prompt and not active:
            if '"items": [' not in prompt:
                actions = [self.tool("work_list", id=1)]
        elif active:
            item, revision = int(active[1]), int(active[2])
            state = active[3].strip()
            if state == f"open for {identity} to consider":
                actions = [self.tool("work_list", id=item)]
                if DETAIL in prompt:
                    actions = [self.tool("work_update", operation="claim", id=item, revision=revision)]
            elif state == f"claimed by {identity}":
                actions = [self.tool("fs_write", path=name, scope="shared", content=content) for name, content in self.files.items()]
                actions.append(self.tool("work_update", operation="complete", id=item, revision=revision, path=self.artifact))
            elif self.wait_seconds is not None and (state == "open" or state == f"open for {peer} to consider"):
                actions = [
                    self.tool("work_wait", id=item, revision=revision, timeout_seconds=self.wait_seconds),
                    self.tool("fs_write", path="after-wait.md", scope="shared", content="A wait must end the turn."),
                ]
        elif "Follow-up objective:" not in prompt and f"- {self.artifact} (author " not in prompt:
            actions = [self.tool("work_update", operation="post", title=TITLE, details=DETAIL,
                                 suggested_peer=None if self.solo else peer)]
        return CompletionResult(
            text=json.dumps({"actions": actions}), provider="openai", model=model,
            input_tokens=50, output_tokens=30, latency_ms=1,
        )

    @staticmethod
    def tool(name, **args):
        return {"action": "tool", "tool": name, "args": args}


async def test_round_robin_rejects_wait_when_agent_has_no_later_assignment(tmp_path):
    class FinalTurnProvider(WorkBoardProvider):
        async def complete(self, messages, *, model, max_tokens):
            reply = await super().complete(messages, model=model, max_tokens=max_tokens)
            actions = json.loads(reply.text)["actions"]
            if any(action.get("args", {}).get("operation") == "claim" for action in actions):
                assert "Tool work_wait:" not in messages[0].content
                actions.insert(0, self.tool("work_wait", id=1, revision=1, timeout_seconds=30))
            return reply.model_copy(update={"text": json.dumps({"actions": actions})})

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = FinalTurnProvider(OUTPUTS["mobile_planner"], wait_seconds=30)
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        started = await manager.start({
            **_wait_config("mobile_planner"), "speak_policy": "round_robin", "rounds": 3,
        })
        await asyncio.wait_for(manager._tasks[started.id], timeout=5)
        replay = manager.replay(started.id)
        assert replay["run"]["status"] == "completed"
        [denied] = [
            row["payload"] for row in replay["trace"]
            if row["kind"] == "tool_call" and row["payload"]["tool"] == "work_wait"
            and row["payload"]["agent_id"] == "a001"
        ]
        assert not denied["ok"] and "later scheduled main turn" in denied["error"]
        assert replay["teamwork"]["work_board"]["counts"] == {"done": 1}
    finally:
        manager.close()


@pytest.mark.parametrize("study", OUTPUTS)
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
async def test_work_request_crosses_agent_prompts_and_finishes_with_artifact(tmp_path, study, scheduling):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    fixture = WorkBoardProvider(OUTPUTS[study])
    registry._providers["openai"] = fixture
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        started = await manager.start({
            "experiment": study, "provider": "openai", "model": "fixture", "n_agents": 2,
            "scheduling": scheduling, "rounds": 1, "concurrency": 1, "max_tokens": 1024,
            "mentor_enabled": False, "prompt_condition": "implicit", "purpose": "work",
        })
        await asyncio.wait_for(manager._tasks[started.id], timeout=20)
        replay = manager.replay(started.id, view="summary")
        assert replay["run"]["status"] == "completed", replay["run"]["error"]
        teamwork = replay["teamwork"]
        assert teamwork["deck_produced"]
        board = teamwork["work_board"]
        assert board["counts"] == {"done": 1}
        item, = board["items"]
        assert (item["creator"], item["owner"], item["revision"]) == ("a000", "a001", 3)
        assert (item["artifact"]["path"], item["artifact"]["version"]) == (fixture.artifact, 1)
        effects = manager.effects(started.id, offset=0, limit=50, unresolved=False)["effects"]
        items = [effect["receipt"]["work_item"] for effect in effects if effect.get("receipt", {}).get("work_item")]
        assert [row["state"] for row in reversed(items)] == ["open", "claimed", "done"]
        reads = [effect for effect in effects if effect["operation"] == "work_list"]
        assert len(reads) == 1 and reads[0]["agent_id"] == "a001"
        assert reads[0]["receipt"]["read_ref"] == reads[0]["action_id"]
    finally:
        manager.close()


def _wait_config(study, population=2):
    return {
        "experiment": study, "provider": "openai", "model": "fixture", "n_agents": population,
        "scheduling": "independent", "rounds": 2, "concurrency": 1, "max_tokens": 1024,
        "mentor_enabled": False, "purpose": "work",
    }


@pytest.mark.parametrize("study", OUTPUTS)
@pytest.mark.parametrize("speak_policy", ["all", "round_robin"])
async def test_work_wait_releases_the_only_slot_and_reactivates_on_peer_update(tmp_path, study, speak_policy):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = WorkBoardProvider(OUTPUTS[study], wait_seconds=30)
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        peer_tick, wake_tick = (2, 3) if speak_policy == "round_robin" else (1, 2)
        started = await manager.start({**_wait_config(study), "speak_policy": speak_policy, "rounds": wake_tick})
        await asyncio.wait_for(manager._tasks[started.id], timeout=5)
        replay = manager.replay(started.id)
        assert replay["run"]["status"] == "completed", replay["run"]["error"]
        assert replay["teamwork"]["work_board"]["counts"] == {"done": 1}
        turns = [entry for entry in replay["trace"] if entry["kind"] == "agent_turn"]
        [suspended] = [entry for entry in turns if entry["payload"]["outcome"] == "wait_requested"]
        [wake] = [entry for entry in turns if entry["payload"]["stage"] == "woke"]
        [peer] = [
            entry for entry in turns
            if entry["payload"]["assignment_id"] == f"main.{peer_tick}.a001" and entry["payload"]["stage"] == "started"
        ]
        assert suspended["seq"] < peer["seq"] < wake["seq"]
        assert wake["payload"]["assignment_id"] == f"main.{wake_tick}.a000"
        assert wake["payload"]["detail"] == {"topic": "work:1", "after_revision": 1, "revision": 2}
        effects = manager.effects(started.id, limit=100, offset=0, unresolved=False)["effects"]
        [receipt] = [effect for effect in effects if effect["operation"] == "work_wait"]
        assert receipt["receipt"]["work_wait"]["after_revision"] == 1
        assert not (manager.workspace_root / started.id / "shared" / "after-wait.md").exists()
        assert any(entry["payload"].get("tool") == "work_list" and entry["payload"].get("agent_id") == "a000"
                   for entry in replay["trace"] if entry["kind"] == "tool_call")
    finally:
        manager.close()


@pytest.mark.parametrize("stop", [False, True])
async def test_idle_study_deadline_and_stop_can_wake_the_scheduler(tmp_path, stop):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = WorkBoardProvider(OUTPUTS["mobile_planner"], wait_seconds=30 if stop else 1, solo=True)
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        started = await manager.start(_wait_config("mobile_planner", population=1))
        task = manager._tasks[started.id]
        if stop:
            path = manager.workspace_root / started.id / "activations.sqlite"
            for _ in range(120):
                await asyncio.sleep(.01)
                if not path.exists():
                    continue
                store = ActivationStore(path, read_only=True)
                try:
                    if store.status(started.id) == {"waiting": 1}:
                        break
                finally:
                    store.close()
            else:
                pytest.fail("Agent did not settle its wait")
            record = await asyncio.wait_for(manager.stop(started.id), timeout=2)
            assert record.status == "stopped"
        await asyncio.wait_for(task, timeout=5)
        replay = manager.replay(started.id)
        events = [entry["payload"] for entry in replay["trace"] if entry["kind"] == "agent_turn"]
        wakes = [event for event in events if event["stage"] == "woke"]
        if stop:
            assert wakes == []
            assert len([event for event in events if event["stage"] == "started"]) == 1
        else:
            assert replay["run"]["status"] == "completed", replay["run"]["error"]
            [wake] = wakes
            assert wake["outcome"] == "deadline" and wake["detail"]["revision"] is None
    finally:
        manager.close()
