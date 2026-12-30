"""Audit fitted passages against earlier, versioned shared reads. No raw content leaves the process."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3


def results(event):
    for message in event.get("messages", ()):
        if message["role"] != "user":
            continue
        for line in message["content"].split("\n"):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict) or item.get("tool") != "fs_read" or not item.get("ok"):
                continue
            result = item.get("result")
            if isinstance(result, dict) and isinstance(result.get("read_ref"), str):
                yield line, result


def audit(db, run):
    row = db.execute("SELECT config_json,status FROM runs WHERE id=?", (run,)).fetchone()
    if not row:
        raise ValueError("No such run")
    config = json.loads(row[0])
    if config["provider"] == "mock":
        raise ValueError("Use an original provider-backed study")
    policy = config["context_policy"]
    if not policy.get("recall_pages"):
        raise ValueError("This run did not enable passage recall")
    reads, pages, shown, issues = {}, {}, {}, Counter()
    complete_pages = set()
    stats, agents = Counter(), Counter()
    for seq, raw in db.execute("SELECT seq,payload_json FROM traces WHERE run_id=? AND kind='tool_call' ORDER BY seq", (run,)):
        p = json.loads(raw)
        result = p.get("result")
        if p.get("tool") != "fs_read" or not p.get("ok") or p.get("scope") != "shared" or not isinstance(result,dict):
            continue
        ref = p.get("action_id")
        if not ref or result.get("read_ref") != ref:
            continue
        key = p["agent_id"], p["round"], ref
        if key in reads:
            issues["duplicate_read_ref"] += 1
        prefix = result.get("content") or ""
        # Tool trace previews use the last three positions for the omission marker.
        if len(prefix) == 800 and prefix.endswith("..."):
            prefix = prefix[:-3]
        reads[key] = (p["turn_id"], result["path"], result.get("write_id"), p["args"].get("offset",0), prefix)

    for actor, raw in db.execute("SELECT agent_id,payload_json FROM events WHERE run_id=? AND kind='prompt' ORDER BY seq", (run,)):
        e = json.loads(raw)
        if "recalled_pages" not in e:
            continue
        tick, turn = e["round"], e["turn_id"]
        stats["prompts"] += 1
        fragments = e["recalled_pages"]
        stats["selected"] += e["recall_candidates"]
        stats["prompts_with_passages"] += bool(fragments)
        if len(fragments) > e["recall_candidates"]:
            issues["extra_passage"] += 1
        items = {result["read_ref"]:(line,result) for line,result in results(e)}
        used = (e.get("rejected_draft") or {}).get("chars", 0)
        used += int(used > 0)
        for mark in fragments:
            stats["shown"] += 1
            agents[actor] += 1
            ref = mark["ref"]
            key = actor, tick, ref
            if key not in reads or ref not in items or ref not in e.get("input_refs", ()):
                issues["missing_read_or_input"] += 1
                continue
            prior, path, write, offset, prefix = reads[key]
            if (int(prior.rsplit(".",1)[-1]) >= int(turn.rsplit(".",1)[-1]) or
                    not prior.startswith(f"{tick}.{actor}.") or not ref.startswith(prior+".")):
                issues["wrong_activation"] += 1
                continue
            line, item = items[ref]
            text = item.get("excerpt")
            used += len(line)+1
            complete = bool(mark.get("complete"))
            if complete and (not policy.get("focus_work") or key not in complete_pages or pages.get(key) != text
                             or not any(t["path"] == path for t in e.get("review_progress", ()))):
                issues["unverified_complete_target"] += 1
            expected_partial = not complete
            if (not isinstance(text,str) or item.get("partial") is not expected_partial or not write or
                    item.get("path") != path or item.get("write_id") != write or mark["write_id"] != write
                    or mark["path"] != path or mark["chars"] != len(text)
                    or (not complete and len(text) > policy["excerpt_chars"])
                    or item.get("offset") != mark["offset"] or mark["offset"] < offset):
                issues["incorrect_version_or_range"] += 1
                continue
            source = pages.get(key, prefix)
            start = mark["offset"]-offset
            if start+len(text) > len(source):
                # Trace previews may be shorter than the original tool result.
                stats["unverifiable"] += 1
            elif source[start:start+len(text)] != text:
                issues["excerpt_mismatch"] += 1
            else:
                stats["verified"] += 1
            stats["characters"] += len(text)
            shown.setdefault((actor, turn), set()).add(ref)
        if used > policy["evidence_chars"]:
            issues["budget_exceeded"] += 1
        for mark in e.get("shared_pages", ()):
            ref = mark["ref"]
            key = actor, tick, ref
            if key not in reads or ref not in items:
                continue
            _, path, write, offset, prefix = reads[key]
            result = items[ref][1]
            source = result.get("content")
            if (isinstance(source,str) and source.startswith(prefix) and path == result.get("path")
                    and write == result.get("write_id") and offset == mark["offset"]):
                end = mark.get("next_offset")
                pages[key] = source[:end-offset] if end is not None else source
                if not offset and end is None:
                    complete_pages.add(key)
    for raw, in db.execute("SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'", (run,)):
        p = json.loads(raw)
        refs = shown.get((p.get("agent_id"),p.get("turn_id")))
        if refs and p.get("ok"):
            stats["peer_checks_with_passages"] += p.get("tool") == "peer_check"
            stats["tools_citing_passages"] += any(isinstance(v,str) and v in refs for v in (p.get("uses") or []))
    fields = ("prompts","prompts_with_passages","selected","shown","verified","unverifiable","characters",
              "peer_checks_with_passages","tools_citing_passages")
    return dict(run=run, study=config["experiment"], status=row[1], violations=dict(issues),
                shown_by_agent=dict(agents), **{key:stats[key] for key in fields})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--db",type=Path,default=Path(__file__).resolve().parents[1]/"data/runs.sqlite")
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        print(json.dumps([audit(db,run) for run in args.runs], indent=2))
    finally:
        db.close()
