"""Audit real run IDs without launching a study or spending credits."""
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.parallel import measure


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "data/runs.sqlite"
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    print(json.dumps([measure(db, run) for run in sys.argv[1:]], indent=2))
    db.close()
