"""Read-only compatibility count. Never execute found commands or emit text or run IDs."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "engine"))
from swarm_lab.harness.agent_turn import parse_actions


def audit(paths):
    seen = set()
    counts, affected = Counter(), Counter()
    for path in paths:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            for key, cfg in db.execute("SELECT id,config_json FROM runs WHERE finished_at IS NOT NULL"):
                if key in seen or json.loads(cfg)["provider"] == "mock":
                    continue
                seen.add(key)
                for raw, in db.execute("SELECT payload_json FROM events WHERE kind='reply' AND run_id=?", (key,)):
                    reply = json.loads(raw)
                    if reply.get("parse") != "actions" or reply.get("provider_text_truncated"):
                        continue
                    text = reply.get("provider_text")
                    if not text or reply.get("provider") == "mock":
                        continue
                    counts["recorded_action_replies"] += 1
                    parsed = parse_actions(text, shorthand=True)
                    if parsed.get("reason") == "invalid_json":
                        counts["now_invalid_json"] += 1
                        if "Extra closing delimiter" in parsed["error"]:
                            counts["stray_closer"] += 1
                            affected[reply["provider"]] += 1
                            commands = json.loads(reply["text"])["actions"]
                            counts["with_write"] += int(any(a.get("tool") == "fs_write" for a in commands))
    return dict(runs=len(seen), counts=counts, stray_by_provider=affected)


if __name__ == "__main__":
    print(json.dumps(audit(map(Path, sys.argv[1:])), indent=2, sort_keys=True))
