"""Export anonymous pair counts for the schematic from one archived run.

Only message IDs and routing metadata are read. Exclude group deliveries, and
count a direct message once, regardless of later presentation or rereading.
"""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def counts(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        [(run_id, size)] = db.execute("SELECT id, json_extract(config_json, '$.n_agents') FROM runs")
        labels = {f"a{i:03d}": f"A{i+1}" for i in range(size)}
        seen = {}
        routes = []
        group = 0
        rows = db.execute("""
            SELECT json_extract(payload_json,'$.message_id'), json_extract(payload_json,'$.sender'),
                   json_extract(payload_json,'$.recipients')
            FROM events WHERE kind='message' AND run_id=? ORDER BY seq
        """, (run_id,))
        for key, sender, raw in rows:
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
    return dict(agents=list(labels.values()), group_messages=group,
                direct_routes=routes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    print(json.dumps(counts(parser.parse_args().database), indent=2))
