"""Read-only replay. Print aggregate telemetry and numerical grades without message bodies."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from scaling import score_file
from swarm_lab.harness.campaign import campaigns


def tool_use(path, run):
    """Count distinct actors and repeated tool listings. Exposure alone cannot prove use."""
    granted, listed, used = set(), set(), set()
    listings, clipped = Counter(), Counter()
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        config, = db.execute("SELECT config_json FROM runs WHERE id=?", (run,)).fetchone()
        for actor, names in json.loads(config).get("tool_permissions", {}).items():
            granted.update((name, actor) for name in names)
        for actor, raw in db.execute(
            "SELECT agent_id,payload_json FROM events WHERE run_id=? AND kind='prompt'", (run,)
        ):
            for message in json.loads(raw).get("messages", []):
                if message["role"] != "system":
                    continue
                for name, detail in re.findall(r"^- Tool ([^:\s]+):(.*)$", message["content"], re.MULTILINE):
                    listed.add((name, actor))
                    listings[name] += 1
                    if detail.endswith("…"):
                        clipped[name] += 1
        for raw, in db.execute(
            "SELECT payload_json FROM traces WHERE run_id=? AND kind='tool_call'", (run,)
        ):
            call = json.loads(raw)
            used.add((call["tool"], call["agent_id"]))
    counts = {label: Counter(tool for tool, _ in pairs)
              for label, pairs in (("configured", granted), ("listed", listed), ("called", used))}
    counts.update(listings=listings, clipped=clipped)
    return {name: {label: count[name] for label, count in counts.items()}
            for name in sorted(set().union(*counts.values()))}


def exposure(path, run, actor="a000"):
    """Count distinct quote holders presented together in a single writer prompt."""
    seen, senders = set(), {}
    peak = retained = 0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        for kind, raw in db.execute("""SELECT kind,payload_json FROM events WHERE run_id=? AND
                (kind='message' OR (agent_id=? AND kind='prompt')) ORDER BY seq""", (run, actor)):
            data = json.loads(raw)
            if kind == "message":
                if actor in data.get("recipients", []) and data.get("sender") in {"a001","a002","a003","a004"}:
                    senders[data.get("message_id")] = data["sender"]
                continue
            inputs = data.get("message_inputs", {})
            sources = {senders[k] for k,v in inputs.items() if k in senders and v != "excerpt"}
            seen.update(sources)
            peak = max(peak, len(sources))
            retained += sum(v == "retained" for v in inputs.values())
    return dict(senders=len(seen), together=peak, retained=retained)


def audit(root):
    specs = json.loads((root / "campaign-index.json").read_text())
    groups = campaigns(root)
    for spec, group in zip(specs, groups, strict=True):
        for row in group["rows"]:
            key = row["name"]
            base = dict(group=spec["directory"], name=key, status=row["status"])
            if not row.get("id"):
                yield base
                continue
            delivery = row["coordination"]
            base["tool_use"] = tool_use(root / spec["directory"] / key / "runs.sqlite", row["id"])
            base.update({k:row[k] for k in ("cost","reserved","pending","peak","overlap","goal","calls",
                         "messages","measured","repeated","objective")})
            base.update({k:delivery[k] for k in ("addressed","shown","cited","late","handoffs")})
            progress = row["exploration"]
            base["exploration"] = {k:progress[k] for k in (
                "rounds","agents","settings","families","family_label","distinct_submissions","omitted")}
            base["truncated"] = sum(n for key,n in row["failures"].items() if key.endswith("reply truncated"))
            base.update(tasks=len(delivery["tasks"]), inbox=row["tools"].get("inbox_read", 0),
                        reviews=[j["verdict"] for j in (row["review"] or {}).get("items",[])],
                        separate=row["separate_review"])
            if key.startswith(("board-", "harbor-", "ridge-")):
                case = "ridge" if key.startswith("ridge-") else "harbor"
                raw = next((f["text"] for f in row["files"] if f["path"]=="order.json"), None)
                base["grade"] = score_file(case, raw) if raw else {"state":"missing"}
                base.update(exposure(root / spec["directory"] / key / "runs.sqlite", row["id"]))
            yield base


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab"))
    rows = list(audit(parser.parse_args().root))
    print(json.dumps(dict(rows=rows, totals={k:round(sum(r.get(k,0) for r in rows),6)
                     for k in ("cost","reserved","pending","calls","messages","addressed","shown","late","cited")}), indent=2))
