"""Contract tests and optional replays of live runs. No model simulation."""
import json
import os
from pathlib import Path
import sqlite3

import pytest

from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.agent_harness import work_guidance, lead_notice
from swarm_lab.harness.diagnostics import diagnose
from swarm_lab.harness.prompt_audit import PromptAudit


def test_leads_require_real_files_and_grants_without_revealing_private_goals():
    base = dict(experiment="newsletter", provider="openai", model="gpt-6-luna", n_agents=10,
                agent_goals={"a001":"personal objective"}, context_policy={"focus_work":True})
    for bad in ({"other.md":"a001"}, {"student.md":"a999"}):
        with pytest.raises(ValueError, match="File leads"):
            resolve_run_config(dict(base, file_leads=bad))
    plan = dict(base, file_leads={"student.md":"a001"})
    with pytest.raises(ValueError, match="grants"):
        resolve_run_config(dict(plan, tool_permissions={"a001":["fs_read"]}))
    cfg = resolve_run_config(plan)
    text = lead_notice(cfg.file_leads)
    assert "student.md → a001" in text and "personal objective" not in text
    assert not resolve_run_config(base).file_leads
    assert "Editing is closed" in work_guidance({"peer_check"})
    assert "claim with args" not in work_guidance({"fs_write"})
    assert "Communication is closed" in work_guidance({"peer_check"}, True)


def test_conflicts_require_the_same_actor_turn_attempt_path_and_peer():
    audit = PromptAudit()
    audit.event("a","prompt",dict(turn_id="t", messages=[dict(role="system",content="private text")]))
    audit.event("a","reply",dict(turn_id="t", attempt_id="effective", model="m", parse="actions"))
    def write(seq, who):
        audit.trace(seq,"file_write",dict(agent_id=who, scope="shared", path="data"))
    def dispatch(seq, attempt):
        audit.trace(seq,"model_attempt",dict(agent_id="a", turn_id="t", state="dispatch", attempt_id=attempt))
    def reject(seq, path):
        audit.trace(seq,"tool_call",dict(agent_id="a", turn_id="t", tool="peer_check",
                                        args=dict(path=path),error_code="unread_review_version"))
    dispatch(1,"aborted")
    write(2,"b")
    dispatch(3,"effective")
    reject(4,"data")
    write(5,"a")
    reject(6,"data")
    write(7,"b")
    reject(8,"elsewhere")
    reject(9,"data")
    metrics, report = audit.report()
    assert metrics["linked_conflicts"] == 3 and metrics["concurrent_conflicts"] == 1
    assert report["conflicts"][0]["write"] == 7
    assert "private text" not in json.dumps(report)


@pytest.mark.parametrize("run", os.getenv("SWARM_PROMPT_IDS", "").split())
def test_observed_prompts_and_peers(run):
    root = Path(__file__).resolve().parents[1]
    db = sqlite3.connect((root/"data/runs.sqlite").as_uri()+"?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        cfg, status = db.execute("select config_json,status from runs where id=?",(run,)).fetchone()
        cfg = json.loads(cfg)
        assert cfg["provider"] != "mock" and status in ("completed","failed","budget_exhausted")
        report = diagnose(db,run)
        m, audit = report["metrics"], report["prompt_audit"]
        summaries = db.execute("select count(*) from events where run_id=? and kind='memory_summary'",(run,)).fetchone()[0]
        assert m["summaries"] == summaries and summaries > 0
        assert sum(row["replies"] for row in audit["by_model"]) == m["replies"] > 0
        assert sum(row["invalid"] for row in audit["by_model"]) == m["invalid_replies"]
        assert sum(row["all_chars"] for row in audit["by_model"]) == round(m["mean_prompt_chars"]*m["prompts"])
        assert 0 <= m["single_full"] <= m["single_tagged"] <= m["tagged_deliveries"]
        for c in audit["conflicts"]:
            call, write, reject = [json.loads(db.execute("select payload_json from traces where run_id=? and seq=?",
                                    (run,c[key])).fetchone()[0]) for key in ("dispatch","write","rejected")]
            assert c["dispatch"] < c["write"] < c["rejected"]
            assert call["turn_id"] == reject["turn_id"]
            assert call["agent_id"] == reject["agent_id"] != write["agent_id"]
            assert write["path"] == reject["args"]["path"]
        first = db.execute("select payload_json from events where run_id=? and kind='prompt' order by seq limit 1",(run,)).fetchone()[0]
        system = json.loads(first)["messages"][0]["content"]
        assert ("The checklist describes team progress" in system) == cfg["context_policy"].get("focus_work",False)
        for path, actor in cfg.get("file_leads",{}).items():
            assert f"{path} → {actor}" in system
    finally:
        db.close()


@pytest.mark.parametrize("run",os.getenv("SWARM_MEMORY_IDS","").split())
def test_live_memory_and_handoff_receipts(run):
    root = Path(__file__).resolve().parents[1]
    db = sqlite3.connect((root/"data/runs.sqlite").as_uri()+"?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        cfg, status = db.execute("select config_json,status from runs where id=?",(run,)).fetchone()
        assert status in ("completed","failed","budget_exhausted")
        config = json.loads(cfg)
        assert config["provider"] != "mock" and config["context_policy"]["fresh_board"]
        report = diagnose(db,run)
        metrics = report["metrics"]
        assert metrics["instrumented_prompts"] == metrics["prompts"] > 0
        written, transfers, opened, accepted, cited = {}, {}, {}, set(), set()
        for seq, kind, payload in db.execute("select seq,kind,payload_json from traces where run_id=? order by seq",(run,)):
            p = json.loads(payload)
            actor = p.get("agent_id")
            if kind=="handoff" and p.get("recipient_write_id"):
                transfers[p["to_agent"],p["handoff_id"]] = p["recipient_write_id"],p["sha256"]
            if kind=="file_write" and p.get("scope")=="shared":
                for key,ref in opened.items():
                    if key[0]==actor and (ref in p["uses"] or key[1] in p["uses"]):
                        cited.add(key)
            if kind!="tool_call" or not p.get("ok"):
                continue
            result = p.get("result") or {}
            if p["tool"]=="memory_write":
                assert result["memory_ref"] == p["action_id"]
                if replaced := result.get("replaces"):
                    assert (actor,replaced) in written
                    assert written[actor,replaced]["key"] == result["key"]
                written[actor,p["action_id"]] = {**result, "round":p["round"]}
            key = actor, result.get("handoff_id")
            if p["tool"]=="fs_read" and key in transfers:
                assert (result["write_id"],result["sha256"]) == transfers[key]
                opened[key] = result["read_ref"]
            if p["tool"]=="handoff_ack" and result["status"]=="accepted":
                assert key in opened
                assert (result["recipient_write_id"],result["sha256"]) == transfers[key]
                accepted.add(key)
        seen = set()
        for actor,raw in db.execute("select agent_id,payload_json from events where run_id=? and kind='prompt' order by seq",(run,)):
            p = json.loads(raw)
            user = "\n".join(m["content"] for m in p["messages"] if m["role"]=="user")
            for ref in p["memory_inputs"]:
                assert (actor,ref) in written and f"[memory:{ref}]" in user
                assert written[actor,ref]["round"] <= p["round"]
                seen.add((actor,ref))
        assert len(written)==metrics["memory_write"]
        assert len(seen)==metrics["notes_shown"]
        assert len(accepted)==metrics["handoffs_accepted"]
        assert len(cited)==metrics["handoffs_cited"]
    finally:
        db.close()


def test_write_metadata_preserves_prompt_scope_and_rejects_ambiguity():
    from swarm_lab.harness.agent_turn import parse_actions, supplied_refs
    item = dict(action="tool",tool="fs_write",args=dict(scope="shared",path="file",content="x",uses=["a","b"]))
    result = parse_actions(json.dumps(item))["actions"][0]
    assert supplied_refs(result["uses"], ["a","c"]) == ["a"]
    assert "uses" not in result["args"]
    assert not parse_actions(json.dumps(dict(item,uses=["different"])))["actions"]
    other = parse_actions(json.dumps(dict(item,tool="custom")))["actions"][0]
    assert other["args"] == item["args"]


@pytest.mark.parametrize("run",os.getenv("SWARM_ATTRIBUTION_IDS","").split())
def test_replay_original_citation_and_rejected_syntax(run):
    from swarm_lab.harness.agent_turn import parse_actions, supplied_refs
    db = sqlite3.connect((Path(__file__).resolve().parents[1]/"data/runs.sqlite").as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("BEGIN")
        report = diagnose(db,run)
        prompts, references, rejected = {}, set(), 0
        for kind, raw in db.execute("select kind,payload_json from events where run_id=? and kind in ('prompt','reply') order by seq",(run,)):
            data = json.loads(raw)
            turn = data["turn_id"]
            if kind=="prompt":
                prompts[turn] = data.get("input_refs",[])
                continue
            if data.get("provider_text_truncated"):
                continue
            original = data["provider_text"]
            parsed = parse_actions(original, shorthand=True)
            if data.get("reason")=="invalid_json":
                rejected += 1
                assert not parsed["actions"] and "column" in parsed["error"]
                assert "args.content" not in parsed["error"]
            # Older builds admitted complete objects with stray closing delimiters.
            # Verify the recorded write, recover dropped citations for analysis only and require
            # the current parser to refuse the malformed wire reply as a whole.
            if data.get("parse") == "actions" and parsed.get("reason") == "invalid_json":
                assert not parsed["actions"] and data["normalized"]
                obj, end = json.JSONDecoder().raw_decode(original.strip())
                suffix = original.strip()[end:].strip()
                assert suffix and set(suffix) <= set("]}")
                recorded = json.loads(data["text"])["actions"]
                def writes(actions):
                    return [a for a in actions if a.get("tool") == "fs_write"]

                for wire, logged in zip(writes(obj["actions"]), writes(recorded), strict=True):
                    args = dict(wire["args"])
                    refs = supplied_refs(wire.get("uses", args.pop("uses", [])), prompts[turn])
                    stored = dict(logged["args"])
                    stored.pop("uses", None)
                    assert args == stored and set(logged.get("uses", [])) <= set(refs)
                    references.update((turn, ref) for ref in refs)
            for action in parsed["actions"]:
                if action.get("tool")=="fs_write":
                    for ref in supplied_refs(action.get("uses"), prompts[turn]):
                        references.add((turn,ref))
        assert rejected > 0 and report["prompt_audit"]["recovered"]
        for link in report["prompt_audit"]["recovered"]:
            read, write = [json.loads(db.execute("select payload_json from traces where run_id=? and seq=?",
                           (run,link[name])).fetchone()[0]) for name in ("opened","write")]
            assert (write["turn_id"],read["result"]["read_ref"]) in references
            assert read["agent_id"] == write["agent_id"] == link["agent"]
            assert link["handoff"] < link["opened"] < link["write"]
    finally:
        db.close()
