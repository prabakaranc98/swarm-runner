"""Reparse rejected field replies without executing any tool or printing any generated content."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "engine"))
from swarm_lab.harness.agent_turn import parse_actions


def audit(path):
    counts = Counter()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for raw, in db.execute("SELECT payload_json FROM events WHERE kind='reply' ORDER BY seq"):
            item = json.loads(raw)
            if (item["provider"], item["model"]) != ("anthropic", "claude-sonnet-5-6"):
                raise ValueError("Unexpected provider or model")
            counts["replies"] += 1
            if item.get("parse") != "invalid":
                continue
            counts["invalid"] += 1
            if item.get("provider_text_truncated"):
                counts["archive_clipped"] += 1
                continue
            parsed = parse_actions(item["provider_text"], shorthand=True)
            if parsed["actions"] or parsed.get("reason") != "invalid_json":
                raise ValueError("Previously rejected syntax changed classification")
            counts["replayed"] += 1
            counts["replayed_input_and_output_tokens"] += item["tokens"]
            counts["wrong_closer"] += "Unexpected closing" in parsed["error"]
            counts["specific_feedback"] += "open container" in parsed["error"]
    if not counts["replies"]:
        raise ValueError("No replies in study")
    return dict(counts)


if __name__ == "__main__":
    trials = ROOT / ".swarm-lab/field-trials"
    names = ["dispatch_search-0", "dispatch_search-1", "fuel_economy-0", "fuel_economy-1", "newsletter"]
    print(json.dumps({name: audit(trials / name / "runs.sqlite") for name in names}, indent=2))
