"""Replay social study messages and pre-decision exposure. No model calls or transcript exports."""
from collections import Counter, defaultdict, deque
from contextlib import closing
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.harness.topologies import neighbors_for_agent
from swarm_lab.harness.types import RunConfig


def legacy_timing(db, key):
    """Match old labels by exact sender, recipient and text. Repeats stay ambiguous."""
    sent = defaultdict(list)
    counts = Counter()
    for kind, raw in db.execute("""SELECT kind,payload_json FROM traces WHERE run_id=?
            AND kind IN ('communication','interaction') ORDER BY seq""", (key,)):
        item = json.loads(raw)
        if kind == "communication":
            for peer in item["recipients"]:
                sent[item["sender"], peer, item["text"]].append(item["round"])
        elif item.get("kind") == "influence":
            rounds = sent[item["sender"], item["recipient"], item["text"]]
            if len(rounds) != 1:
                counts["ambiguous"] += 1
            else:
                counts["prior" if rounds[0] < item["round"] else "too_late"] += 1
    return counts


def audit(db, key):
    raw, = db.execute("SELECT config_json FROM runs WHERE id=?", (key,)).fetchone()
    cfg = RunConfig.model_validate_json(raw)
    boxes = defaultdict(lambda: deque(maxlen=cfg.history_limit))
    earlier = {}
    rounds, previous = [], {}
    total = outside = exact = inputs = deliveries = 0
    roles = Counter()
    for who, kind, raw in db.execute("""SELECT agent_id,kind,payload_json FROM events WHERE run_id=?
                AND kind IN ('run_started','message','prompt','round_ended') ORDER BY seq""", (key,)):
        event = json.loads(raw)
        if kind == "run_started":
            previous = {a["id"]:a["stance"] for a in event["agents"]}
            roles.update(a["role"] for a in event["agents"])
            continue
        tick = event["round"]
        if kind == "prompt":
            text = next(m["content"] for m in event["messages"] if m["role"] == "user")
            observed = [m for m in boxes[who] if m["round"] < tick]
            lines = "\n".join(f"- {m['sender']}: {m['text']}" for m in observed) or "- (no messages yet)"
            prefix = "Recent messages:\n" + lines
            if prefix+"\n" in text or text.endswith(prefix):
                exact += 1
                earlier[who, tick] = {m["stance"] for m in observed}
            inputs += 1
        elif kind == "message":
            total += 1
            allowed = set(neighbors_for_agent(cfg, tick, event["sender"]))
            for peer in event["recipients"]:
                outside += int(peer not in allowed)
                deliveries += 1
                boxes[peer].append(event)
        else:
            current = event["stances"]
            changed = [a for a,v in current.items() if a in previous and previous[a] != v]
            rounds.append(dict(round=tick, stances=dict(sorted(current.items())), changes=len(changed),
                               matched=sum(current[a] in earlier.get((a,tick),set()) for a in changed)))
            previous = current
    return dict(id=key, legacy_timing=legacy_timing(db, key), topology=cfg.topology, agents=cfg.n_agents, roles=roles, messages=total,
                deliveries=deliveries, outside=outside, prompts=inputs, history_matches=exact, rounds=rounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parents[1] / "data/runs.sqlite")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
        keys = conn.execute("""SELECT id FROM runs WHERE status='completed'
                AND json_extract(config_json,'$.provider') != 'mock'
                AND json_extract(config_json,'$.topology') IN ('random_pairs','small_world','ring')
                AND json_extract(config_json,'$.experiment') IN ('majority','naming_game')""")
        print(json.dumps([audit(conn, key) for key, in keys], indent=2))
