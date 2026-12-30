import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient

from swarm_lab.config import Settings
from swarm_lab.experiments.catalog import experiment_catalog, get_experiment
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.experiments.registry import REGISTERED_STUDIES, TEAMWORK_PLUGINS, register_study
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.types import RunRecord
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.main import app
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import CompletionResult


@pytest.fixture
def registered():
    plugin = SwarmStudyPlugin(StudySpec(
        id="test_collective", kind="open_ended", name="Test collective",
        common_goal="Make one shared result without assigning jobs.", artifact="result.md",
        default_n_agents=3, voices=(), mock_artifact="# A shared result\n\nFixture only.\n",
        observation=ObservationSpec(subgoals=(), subgoal_patterns={}, file_hints={},
                                    artifact_names=("result.md",), artifact_kind="document"),
    ))
    register_study(plugin, name="Test collective", summary="An extensible study fixture.",
                   defaults={"rounds": 3, "mentor_enabled": False})
    try:
        yield plugin
    finally:
        REGISTERED_STUDIES.pop(plugin.id, None)
        TEAMWORK_PLUGINS.pop(plugin.id, None)


def test_registration_drives_catalog_api_defaults_and_dispatch(registered):
    spec = get_experiment(registered.id)
    assert spec["presets"][0]["rounds"] == 3
    assert spec["scheduling_modes"] == ["rounds", "independent"]
    spec["defaults"]["rounds"] = 99
    assert get_experiment(registered.id)["defaults"]["rounds"] == 3
    assert registered.id in {row["id"] for row in experiment_catalog()["experiments"]}
    with TestClient(app) as client:
        assert registered.id in client.get("/harness").json()["experiments"]
        assert client.get(f"/experiments/{registered.id}").json()["name"] == "Test collective"
    config = resolve_run_config({"experiment": registered.id, "provider": "mock"})
    assert config.n_agents == 3 and config.rounds == 3
    with pytest.raises(ValueError, match="duplicate"):
        register_study(registered, name="Duplicate", summary="Cannot replace an active study.")


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
async def test_registered_study_runs_without_core_id_or_ui_wiring(tmp_path, registered, scheduling):
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    try:
        record = await manager.start({"experiment": registered.id, "provider": "mock", "scheduling": scheduling})
        for _ in range(1000):
            current = manager.get(record.id)
            if current.status not in {"queued", "running"}:
                break
            await asyncio.sleep(.01)
        assert current.status == "completed", current.error
        replay = manager.replay(record.id)
        assert "result.md" in replay["teamwork"]["files"] or any(path.endswith("/result.md") for path in replay["teamwork"]["files"])
        runtime = replay["teamwork"]["runtime"]
        assert runtime["recorded"] and runtime["stages"]["finished"] == 9
        assert runtime["active_turns"] == 0
        assert runtime["outcomes"] == {"scripted": 9}
    finally:
        manager.close()


def test_unknown_studies_and_invalid_scheduling_fail_before_a_run():
    with pytest.raises(ValueError, match="unknown experiment"):
        resolve_run_config({"experiment": "missing_study"})
    with pytest.raises(ValueError, match="synchronized"):
        resolve_run_config({"experiment": "majority", "scheduling": "independent"})


@pytest.mark.asyncio
@pytest.mark.parametrize("scheduling", ["rounds", "independent"])
@pytest.mark.parametrize("blue,withheld", [(43, False), (47, False), (43, True)])
async def test_shared_board_dependency_with_perturbed_and_withheld_input(tmp_path, registered, scheduling, blue, withheld):
    """A context-driven protocol fixture, not evidence of model cooperation.

    Every agent uses the same policy. Private file names cue publishing, the
    shared listing cues reads, and only actual tool results expose values.
    Changing a private value must change the result; withholding it must fail.
    """
    registered.turn_protocol = "actions"

    class ProtocolFixture:
        name = "openai"
        default_model = "fixture"

        def available(self):
            return True

        async def complete(self, messages, *, model=None, max_tokens=2048):
            prompt = messages[-1].content
            private = prompt.split("Private workspace:", 1)[1].split("Shared context:", 1)[0]
            shared = prompt.split("Shared context:", 1)[1].split("Summarized memory:", 1)[0]
            own = re.search(r"facts/[a-z]+\.txt", private)[0]
            files = set(re.findall(r"facts/[a-z]+\.txt", shared))
            actions = [{"action": "pass"}]
            if own not in files:
                if not (withheld and own == "facts/blue.txt"):
                    actions = [{"action": "tool", "tool": "publish", "args": {"path": own}}]
            elif len(files) == 3 and "result.md" not in shared:
                values = dict(re.findall(r"code=([a-z]+);value=(\d+)", prompt))
                if len(values) == 3:
                    assert '"uses" array' in messages[0].content
                    refs = re.findall(r'"read_ref": "([^"]+)"', prompt)
                    actions = [{"action": "tool", "tool": "fs_write", "uses": refs, "args": {
                        "path": "result.md", "scope": "shared",
                        "content": f"# Result\n\n{sum(map(int, values.values()))}\n",
                    }}]
                else:
                    actions = [{"action": "tool", "tool": "fs_read", "args": {
                        "path": path, "scope": "shared",
                    }} for path in sorted(files)]
            return CompletionResult(text=json.dumps({"actions": actions}), provider="openai", model="fixture",
                                    input_tokens=30, output_tokens=20, latency_ms=1)

    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    registry._providers["openai"] = ProtocolFixture()
    manager = RunManager(tmp_path / "runs.sqlite", registry)
    config = resolve_run_config({"experiment": registered.id, "provider": "openai", "model": "fixture",
                                 "concurrency": 1, "rounds": 3, "scheduling": scheduling})
    manager.store.create_run(RunRecord(id="dependency", status="running", config=config, created_at="t"))
    space = SwarmSpace(manager.workspace_root / "dependency", ["a000", "a001", "a002"])
    for identity, code, value in zip(space.private, ("red", "blue", "green"), (17, blue, 91)):
        space.agent(identity).write(f"facts/{code}.txt", f"code={code};value={value}\n", agent_id=identity, round_index=0)
    try:
        status, _ = await manager.engine.run("dependency", config, should_stop=lambda: False)
        analysis = await manager.analyze("dependency")
        evidence = next(fact for fact in analysis.evidence if fact.label == "Peer inputs cited in shared writes")
        if withheld:
            assert status == "failed"
            assert not (space.shared.root / "result.md").exists()
            assert evidence.counts == {}
        else:
            assert status == "completed"
            assert (space.shared.root / "result.md").read_text() == f"# Result\n\n{17 + blue + 91}\n"
            reads = [entry for entry in manager.store.list_traces("dependency", kind="tool_call")
                     if entry.payload.get("tool") == "fs_read" and entry.payload.get("ok")]
            assert {entry.payload["result"]["path"] for entry in reads} >= {"facts/red.txt", "facts/blue.txt", "facts/green.txt"}
            assert evidence.counts == {"final artifact writes with a linked peer input": 1}
            assert [ref.kind for ref in evidence.trace_paths[0]] == ["file_write", "tool_call", "file_write"]
            assert "result.md" in evidence.trace_paths[0][-1].outcome
        runtime = manager.runtime("dependency")["runtime"]
        assert runtime["recorded"] and runtime["active_turns"] == 0
        assert runtime["peak_active_turns"] == 1
    finally:
        manager.close()
