"""Render skip follows current source identity, not the previous writer."""

from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.registry import ProviderRegistry


FIRST = "---\nmarp: true\n---\n\n# First deck\n"
SECOND = "---\nmarp: true\n---\n\n# Second deck\n"


def _engine(tmp_path: Path) -> TeamworkEngine:
    store = RunStore(tmp_path / "runs.sqlite")
    registry = ProviderRegistry(Settings(_env_file=None, openai_api_key=None, mistral_api_key=None))
    return TeamworkEngine(store, registry, tmp_path / "ws")


def _render(space: SwarmSpace, agent_id: str) -> dict:
    return run_agent_tool(
        space,
        agent_id=agent_id,
        round_index=1,
        tool="marp_render",
        args={"path": "slides.md", "scope": "shared"},
        live_search=False,
    )


def test_unchanged_teammate_render_is_skipped(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.shared.write("slides.md", FIRST, agent_id="a000", round_index=1)
    assert _render(space, "a000")["ok"] is True
    guard = _engine(tmp_path)._shared_write_guard(
        space, None, "a001", "marp_render", {"path": "slides.md"}, "shared"
    )
    assert guard is not None
    assert guard["result"]["skipped"] is True
    assert "First deck" in space.shared.read("deck.html", limit=0)


def test_teammate_can_refresh_deck_after_source_changes(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.shared.write("slides.md", FIRST, agent_id="a000", round_index=1)
    assert _render(space, "a000")["ok"] is True
    space.shared.write("slides.md", SECOND, agent_id="a000", round_index=2)
    engine = _engine(tmp_path)
    guard = engine._shared_write_guard(
        space, None, "a001", "marp_render", {"path": "slides.md"}, "shared"
    )
    assert guard is None
    refreshed = _render(space, "a001")
    assert refreshed["ok"] is True
    deck = space.shared.read("deck.html", limit=0)
    assert "Second deck" in deck
    assert "First deck" not in deck


def test_source_change_during_render_does_not_keep_stale_deck(tmp_path, monkeypatch) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write("slides.md", FIRST, agent_id="a000", round_index=1)
    from swarm_lab.harness import tools as tools_module

    calls = {"n": 0}
    real = tools_module.render_html

    def flaky(markdown: str, title: str = "Capstone deck") -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            space.shared.write("slides.md", SECOND, agent_id="a000", round_index=2)
        return real(markdown, title)

    monkeypatch.setattr(tools_module, "render_html", flaky)
    outcome = _render(space, "a000")
    assert outcome["ok"] is True
    deck = space.shared.read("deck.html", limit=0)
    assert "Second deck" in deck
    assert "First deck" not in deck


def test_teammate_refresh_does_not_allow_arbitrary_shared_write(tmp_path) -> None:
    space = SwarmSpace(tmp_path / "run", ["a000", "a001"])
    space.shared.write("slides.md", FIRST, agent_id="a000", round_index=1)
    refused = run_agent_tool(
        space,
        agent_id="a001",
        round_index=2,
        tool="fs_write",
        args={"path": "slides.md", "scope": "shared", "content": SECOND},
        live_search=False,
    )
    class _Harness:
        def remember(self, note: str, round_index: int) -> str:
            return note

    engine = _engine(tmp_path)
    guard = engine._shared_write_guard(
        space,
        _Harness(),
        "a001",
        "fs_write",
        {"path": "slides.md", "scope": "shared", "content": SECOND},
        "shared",
    )
    assert guard is not None
    assert guard["ok"] is False
    assert "a000" in str(guard.get("error") or "")
    assert space.shared.read("slides.md", limit=0) == FIRST
    assert refused is not None
