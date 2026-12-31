"""Compare previously recorded work using the SDK. No calls, plugins or transcript text."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from swarm_lab.sdk import audit_teamwork


def collect(root, names):
    root = root.resolve()
    index = json.loads((root / "campaign-index.json").read_text())
    groups = {g["directory"]: g["runs"] for g in index}
    rows = []
    for name in names:
        for case, paths in groups[name].items():
            folder = root / name / case
            db = folder / "runs.sqlite"
            if db.resolve() != db or folder.parent.parent != root or not db.is_file():
                raise ValueError("Invalid campaign path")
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                ((run, study, provider),) = conn.execute(
                    "SELECT id,json_extract(config_json,'$.experiment'),json_extract(config_json,'$.provider') FROM runs"
                )
            row = audit_teamwork(run, directory=folder, paths=paths)
            rows.append(dict(group=name, case=case, study=study, provider=provider, **row))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".swarm-lab"))
    parser.add_argument("groups", nargs="+")
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    rows = collect(args.root, args.groups)
    if args.html:
        from team_report import render

        args.html.write_text(render(rows))
    print(json.dumps(rows, indent=2))
