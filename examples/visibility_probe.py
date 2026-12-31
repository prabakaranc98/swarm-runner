"""Paired Sonnet experiment. Without --live this only previews the cells."""
import argparse
import asyncio
from functools import partial
from itertools import product
import json
from pathlib import Path
from random import Random

from matched_decisions import (AnthropicProvider, Meter, SONNET, SwarmSpace, TASKS, evaluate,
                               get_settings, messages, turn)
from swarm_lab.sdk import EvidenceSnapshot

SIZES = (5, 6, 7)
MODES = ("self", "neighbors", "team")
ARMS = ("runner", "langgraph")
CAP, LIMIT = 3.50, 640


def roster(size):
    return tuple(f"a{i:03d}" for i in range(size))


def snapshot(actors, measurements, mode):
    if mode == "neighbors":
        mode = {who: (actors[i-1], actors[(i+1) % len(actors)]) for i, who in enumerate(actors)}
    return EvidenceSnapshot(actors, measurements, audience=mode)


def build(size):
    return partial(messages, size=size)


class RunMeter(Meter):
    def record(self, **event):
        super().record(cell=self.cell, **event)


async def batch(task, size, arm, mode, meter, board):
    actors = roster(size)
    meter.cell = f"{task.plugin.id}/{size}/{arm}/{mode}"
    space = SwarmSpace(meter.root / meter.cell, list(actors))
    start, meter.peak = len(meter.rows), 0
    snap = snapshot(actors, board, mode) if board is not None else None
    replies = await asyncio.gather(*(turn(task, arm, actor, space, 2 if snap else 1,
                       snap.view(actor) if snap else {}, meter, build_messages=build(size))
                       for actor in actors), return_exceptions=True)
    for result in replies:
        if isinstance(result, BaseException):
            raise result
    calls = meter.rows[start:]
    row = dict(peak=meter.peak, calls=len(calls), usd=round(sum(c["cost"] for c in calls), 8),
               limited=sum(c["finish"] == "max_tokens" for c in calls),
               errors=sum(not r["tool_ok"] for r in replies))
    if snap:
        row.update(evaluate(task, space, board))
        row["sources"] = {who: list(snap.view(who)) for who in actors}
    else:
        board = {r["actor"]: r["measurement"] for r in replies if "measurement" in r}
        row["measurements"] = len(board)
    meter.record(summary=row)
    print(meter.cell, "delivered", row.get("submissions", len(board)), "estimated", round(meter.commitment, 6),
          flush=True)
    return board


def design(seed):
    rng = Random(seed)
    cohorts = list(product(TASKS, SIZES))
    rng.shuffle(cohorts)
    for task, size in cohorts:
        cells = list(product(ARMS, MODES))
        rng.shuffle(cells)
        yield task, size, cells


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--seed", type=int, default=71, help="Randomizes cell order, not model output")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/visibility-71"))
    args = parser.parse_args()
    cells = list(design(args.seed))
    plan = dict(model=SONNET, seed=args.seed, limit=LIMIT, estimated_cap=CAP,
                calls=sum(size*(1+len(arms)) for _, size, arms in cells),
                order=[[task.plugin.id, size, arms] for task, size, arms in cells])
    print(json.dumps(plan), flush=True)
    if not args.live:
        return
    provider = AnthropicProvider(get_settings())
    if not provider.available():
        parser.error("Anthropic is unavailable")
    args.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    meter = RunMeter(args.directory, provider, LIMIT, CAP, direct=True)
    meter.cell = "plan"
    meter.record(plan=plan)
    try:
        for task, size, arms in cells:
            board = await batch(task, size, "runner", "measure", meter, None)
            if not board:
                raise ValueError("No usable measurements")
            for arm, mode in arms:
                await batch(task, size, arm, mode, meter, board)
    finally:
        print("Estimate including reservations", round(meter.commitment, 8), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
