"""Export anonymous pair counts for the schematic from one archived run.

Use routing metadata and prompt receipts, never message or prompt text.
Count a message once per recipient, regardless of later rereading.
"""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path


def counts(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        [(run_id, size)] = db.execute("SELECT id, json_extract(config_json, '$.n_agents') FROM runs")
        labels = {f"a{i:03d}": f"A{i+1}" for i in range(size)}
        seen = {}
        routes = []
        group = 0
        last_prompt = {}
        shown = set()
        for seq, agent, refs in db.execute("""
            SELECT seq, agent_id, json_extract(payload_json,'$.message_inputs')
            FROM events WHERE kind='prompt' AND run_id=? ORDER BY seq
        """, (run_id,)):
            if refs is None:
                raise ValueError("This trace does not record prompt receipts")
            last_prompt[agent] = seq
            shown.update((key, agent) for key in json.loads(refs))
        deliveries = set()
        visibility = {"direct": Counter(), "group": Counter()}
        rows = db.execute("""
            SELECT seq, json_extract(payload_json,'$.message_id'), json_extract(payload_json,'$.sender'),
                   json_extract(payload_json,'$.recipients')
            FROM events WHERE kind='message' AND run_id=? ORDER BY seq
        """, (run_id,))
        for seq, key, sender, raw in rows:
            recipients = sorted(set(json.loads(raw)))
            if not key or sender not in labels or sender in recipients or not labels.keys() >= set(recipients):
                raise ValueError("Unrecognized message identity or route")
            if key in seen:
                if seen[key] != (sender, recipients):
                    raise ValueError("Inconsistent routing for one message")
                continue
            seen[key] = sender, recipients
            if len(recipients) == 1:
                routes.append([labels[sender], labels[recipients[0]]])
            elif recipients:
                group += 1
            totals = visibility["direct" if len(recipients) == 1 else "group"]
            for recipient in recipients:
                deliveries.add((key, recipient))
                totals["addressed"] += 1
                if (key, recipient) in shown:
                    totals["in_prompt"] += 1
                elif last_prompt.get(recipient, -1) <= seq:
                    totals["no_later_prompt"] += 1
                else:
                    totals["missing_with_later_prompt"] += 1
        if shown - deliveries:
            raise ValueError("Prompt receipts without matching recipients")
    return dict(agents=list(labels.values()), group_messages=group,
                direct_routes=routes, visibility=visibility)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    print(json.dumps(counts(parser.parse_args().database), indent=2))
