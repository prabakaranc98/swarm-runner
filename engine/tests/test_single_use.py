"""Check local admission and transfer integrity. No provider calls or synthetic agents."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.agent_store import AgentStore
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.tools import run_agent_tool, search_snapshot
from swarm_lab.harness.workspace import SwarmSpace
from swarm_lab.schemas import ChatMessage


def test_atomic_claim_survives_competing_connections_and_restart(tmp_path):
    path = tmp_path / "agent.sqlite"
    def reserve(_):
        db = AgentStore(path)
        try:
            return db.reserve_tool("catalog", 1)
        finally:
            db.close()
    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(reserve, range(12))) == 1
    db = AgentStore(path)
    assert db.tool_status("catalog") == ("unconfirmed", {})
    assert not db.reserve_tool("catalog", 2)
    assert db.reserve_tool("survey", 2)
    db.finish_tool("catalog", "empty", {})
    with pytest.raises(ValueError):
        db.finish_tool("catalog", "saved", {})
    db.close()


def test_recover_captured_hits_and_explicit_transfer(tmp_path, monkeypatch):
    # Restore the recorded tool inventory offline. The replay consumes only saved receipts.
    from swarm_lab.config import get_settings
    monkeypatch.setattr(get_settings(), "firecrawl_api_key", "offline-replay-only")
    run = os.getenv("SWARM_SEARCH_CASE")
    if not run:
        pytest.skip("Opt in with a local historical study")
    with sqlite3.connect((Path(__file__).resolve().parents[1] / "data/runs.sqlite").as_uri() + "?mode=ro",
                         uri=True) as db:
        event = next(e for p, in db.execute(
            "SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)
        ) if (e := json.loads(p))["tool"] == "firecrawl_search" and e["ok"] and e["result"]["hits"])
    space = SwarmSpace(tmp_path, ["first", "second"])
    grants = frozenset({"firecrawl_search", "fs_read"})
    kit = study_kit(None, enable_wait=False)
    agent = AgentHarness("first", space, kit=kit, permissions=grants)
    raw = event["result"]
    assert len(raw["hits"]) == 5
    assert agent.store.reserve_tool("firecrawl_search", 1)
    record = agent.private.write("evidence/old.md", search_snapshot(raw), agent_id="first", round_index=1)
    agent.store.finish_tool("firecrawl_search", "saved", record)
    agent.close()
    kit = study_kit(None, enable_wait=False)
    agent = AgentHarness("first", space, kit=kit, permissions=grants)
    peer = AgentHarness("second", space, kit=kit, permissions=grants)
    def prompt(harness, **kwargs):
        return harness.with_environment([ChatMessage(role="system", content="Study")],
                                        actions=True, **kwargs)[0].content
    text = prompt(agent)
    assert "evidence/old.md" in text and raw["query"] not in text
    assert "Tool firecrawl_search:" not in text and "Tool firecrawl_search:" in prompt(peer)
    assert "evidence/old.md" not in prompt(agent, independent_panel=True)
    assert "evidence/old.md" not in prompt(agent, omit_tools=("fs_read",))
    assert "evidence/old.md" not in prompt(peer) and not space.shared.list_files()
    transfer = space.handoff_file("first", "second", record["path"], round_index=2, handoff_id="2.first.1")
    assert transfer["source_write_id"] == record["write_id"]
    opened = run_agent_tool(space, agent_id="second", tool="fs_read", round_index=3, kit=kit,
                            args={"scope":"private", "path":transfer["path"]}, live_search=False,
                            search_fn=None, permissions=grants)["result"]
    assert opened["sha256"] == record["sha256"]
    assert all(hit["url"] in opened["content"] for hit in raw["hits"])
    from swarm_lab.harness.communication_audit import handoff_ack, record_transfer_pages
    from swarm_lab.harness.agent_turn import ActionCall, ActionReceipt, fitted_pages
    answer = {"handoff_id":"2.first.1","status":"accepted","note":"Checked transfer identity"}
    call = ActionCall(dict(tool="fs_read", args={"scope":"private","path":transfer["path"]}),
                      "3.second.1", "3.second.1.1", event["provider"], [], 0, 0, 0)
    receipt = ActionReceipt(call, dict(tool="fs_read", ok=True, result={**opened,"read_ref":call.action_id}))
    line = json.dumps(receipt.outcome)
    displayed = []
    fitted_pages([receipt], [(line,False)], line[:180], transfers=displayed)
    assert not displayed
    with pytest.raises(ValueError, match="wait"):
        handoff_ack(space=space, agent_id="second", args=answer)
    fitted_pages([receipt], [(line,False)], line, transfers=displayed)
    record_transfer_pages(space, "second", displayed)
    assert not handoff_ack(space=space, agent_id="second", args=answer).get("skipped")
    assert handoff_ack(space=space, agent_id="second", args=answer)["skipped"]
    assert not handoff_ack(space=space, agent_id="second", args={**answer,"status":"blocked"}).get("skipped")
    agent.private.write(record["path"], opened["content"], agent_id="first", round_index=4)
    assert "snapshot changed" in prompt(agent)
    agent.close()
    peer.close()
