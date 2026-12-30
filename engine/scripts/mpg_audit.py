"""Export model selection, per-agent contributions and tool use from named Auto MPG runs."""

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.parallel import measure


def audit(db, run):
    status, raw = db.execute(
        "select status,config_json from runs where id=?", (run,)
    ).fetchone()
    config = json.loads(raw)
    if config["experiment"] != "fuel_economy":
        raise ValueError("Only Auto MPG run ids are supported")
    actors = {key: Counter() for key in config["agent_models"]}
    configs = set()
    for kind, payload in db.execute(
        "select kind,payload_json from traces where run_id=? and kind in ('tool_call','file_write','communication') order by seq",
        (run,),
    ):
        p = json.loads(payload)
        actor = p.get("agent_id") or p.get("sender")
        if actor not in actors:
            continue
        counts = actors[actor]
        if kind == "communication":
            counts["messages"] += 1
        elif (
            kind == "file_write"
            and p.get("scope") == "shared"
            and p.get("tool") == "fs_write"
        ):
            counts["shared_writes"] += 1
        elif kind == "tool_call":
            result = p.get("result") or {}
            if (
                p["tool"] == "fs_read"
                and result.get("scope") == "shared"
                and result.get("author") not in (None, actor)
            ):
                counts["peer_reads"] += 1
            if not p.get("ok") or result.get("exit_code", 0):
                counts["tool_errors"] += 1
            else:
                counts[p["tool"]] += 1
                if p["tool"] == "fit_mpg":
                    configs.add(
                        (tuple(result["features"]), result["ridge"], result["radius"])
                    )
    for agent, raw in db.execute(
        "select agent_id,payload_json from events where run_id=? and kind='reply'",
        (run,),
    ):
        actors[agent]["replies"] += 1
        if json.loads(raw).get("parse") == "invalid":
            actors[agent]["invalid"] += 1
    row = db.execute(
        "select payload_json from teamwork_artifacts where run_id=?", (run,)
    ).fetchone()
    obs = json.loads(row[0]) if row else {}
    timing = measure(db, run)
    return dict(
        id=run,
        status=status,
        peak_calls=timing["peak_calls"],
        seconds=timing["seconds"],
        observed_models=timing["models"],
        agents=actors,
        distinct_fits=len(configs),
        models=obs.get("regression_models", []),
        test=obs.get("regression_test"),
        report=obs.get("deck_markdown"),
    )


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "data/runs.sqlite"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        print(json.dumps([audit(db, run) for run in sys.argv[1:]], indent=2))
