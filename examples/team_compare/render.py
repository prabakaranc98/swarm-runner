"""Render a self-contained report from a locally audited comparison study."""

import argparse
import json
from pathlib import Path

from audit import audit, pilot_summary


def render(study):
    template = Path(__file__).with_name("viewer.html").read_text()
    # Omit all arbitrary strings from the journal. Actors, IDs and stages come from the plan.
    payload = json.dumps(study, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    return template.replace("__PAYLOAD__", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--pilot", type=Path)
    args = parser.parse_args()
    study = audit(args.root)
    if args.pilot:
        study["pilot"] = pilot_summary(args.pilot)
    args.destination.write_text(render(study))
