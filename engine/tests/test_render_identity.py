"""Render skip follows current source identity, not the previous writer."""

from pathlib import Path

from swarm_lab.config import Settings
from swarm_lab.experiments.artifact_review import deck_checks
from swarm_lab.harness.marp import render_html
from swarm_lab.harness.presentation import present_deck
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.teamwork import TeamworkEngine
from swarm_lab.harness.tools import run_agent_tool
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.providers.registry import ProviderRegistry


FIRST = "---\nmarp: true\n---\n\n# First deck\n"
SECOND = "---\nmarp: true\n---\n\n# Second deck\n"

RICH = """---
marp: true
title: Research briefing
color: "#ffffff"
background: "#ffffff"
---

<!-- kicker: Evidence -->
# Method and findings

Read **the method** and [primary report](https://example.org/report?first=1&second=2).

| Measure | Baseline |
| --- | --- |
| Latency | 8 ms |

<!-- Ignore this directive. -->

~~~
---
<!-- A literal comment in a code block. -->
~~~

---

# Outlook

:::diagram
Primary evidence -> testable claim
:::

The paragraph after the diagram stays visible.

![Chart description](https://example.org/image.png)
[Untrusted link](javascript:alert%281%29)
<img src=x onerror=alert(1)>
"""


def test_presentation_renders_semantic_blocks_without_fetching_remote_images():
    deck = present_deck(RICH.replace("\n", "\r\n"))
    evidence, outlook = deck["slides"]
    assert deck["title"] == "Research briefing"
    assert "--ink: #000000" in deck["style"]
    assert evidence["title"] == "Method and findings"
    assert "<strong>the method</strong>" in evidence["html"]
    assert "<table>" in evidence["html"]
    assert 'href="https://example.org/report?first=1&amp;second=2"' in evidence["html"]
    assert "Ignore this directive." not in evidence["html"]
    assert "A literal comment in a code block." in evidence["html"]
    assert '<div class="diagram">' in outlook["html"]
    assert "<p>The paragraph after the diagram stays visible.</p>" in outlook["html"]
    assert "Chart description" in outlook["html"]
    assert "<img" not in outlook["html"] and 'href="javascript:' not in outlook["html"]


def test_agent_can_inspect_the_rendered_text_of_one_slide(tmp_path):
    space = SwarmSpace(tmp_path / "run", ["a000"])
    space.shared.write("slides.md", RICH, agent_id="a000", round_index=1)
    result = run_agent_tool(
        space, agent_id="a000", round_index=1, tool="inspect_artifact",
        args={"path": "slides.md", "slide": 2}, live_search=False,
    )
    assert result["ok"] is True
    receipt = result["result"]
    assert receipt["slide_count"] == 2 and receipt["slide"] == 2
    assert "Primary evidence → testable claim" in receipt["rendered_excerpt"]
    assert "Method and findings" not in receipt["rendered_excerpt"]
    assert "font-family" not in receipt["rendered_excerpt"]


def test_deck_source_links_render_without_treating_briefing_ids_as_web_evidence():
    briefing = "# 2026\nRead [fixture](briefing:models-2026)."
    assert not deck_checks(briefing)[0]["met"]
    draft = briefing + "\n- [Report](https://example.org/report?first=1&second=2) and [Dataset](https://example.org/data)"
    assert deck_checks(draft)[0]["met"]
    rendered = render_html(draft + "\n[Unsafe](javascript:alert(1))")
    assert 'href="https://example.org/report?first=1&amp;second=2"' in rendered
    assert 'href="javascript:' not in rendered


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
    assert refreshed["result"]["wrote"] == space.shared.last_write("deck.html")
    assert space.shared.version("deck.html") == 2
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
