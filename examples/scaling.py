"""Matched live Sonnet trials. Preview by default. Each directory is single-use."""
import argparse
import asyncio
from itertools import product
import json
from pathlib import Path
import time

from swarm_lab.sdk import preview, register_document, run

# Each row contains units per crate, price per crate, crate cap and one-time freight.
CASES = {
    "harbor": (147, [(11, 14, 9, 12), (17, 23, 6, 4), (8, 10, 12, 17)]),
    "ridge": (193, [(12, 15, 11, 24), (19, 24, 7, 11), (7, 10, 18, 2)]),
}
MODEL = "claude-sonnet-5-6"
CAP = .65


def evaluate(case, quantities):
    demand, rows = CASES[case]
    if not isinstance(quantities, list) or len(quantities) != len(rows):
        return None
    if any(type(q) is not int or not 0 <= q <= row[2] for q, row in zip(quantities, rows)):
        return None
    units = sum(q * row[0] for q, row in zip(quantities, rows))
    cost = sum(q * row[1] + (row[3] if q else 0) for q, row in zip(quantities, rows))
    return (cost, units) if units >= demand else None


def optimum(case):
    return min(score for qs in product(*(range(r[2]+1) for r in CASES[case][1]))
               if (score := evaluate(case, list(qs))))


def score_file(case, raw):
    try:
        row = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return {"state": "invalid"}
    score = evaluate(case, row.get("crates")) if isinstance(row, dict) else None
    if not score:
        return {"state": "infeasible"}
    cost, units = score
    valid = (type(row.get("cost")) is int and type(row.get("units")) is int
             and (row["cost"], row["units"]) == score and row.get("demand") == CASES[case][0]
             and isinstance(row.get("reason"), str) and len(row["reason"].strip()) >= 30)
    state = "inconsistent" if not valid else "optimal" if score == optimum(case) else "suboptimal"
    return {"state":state, "cost":cost, "units":units, "gap":cost-optimum(case)[0]}


def register(case):
    def grade(raw):
        if score_file(case, raw)["state"] != "optimal":
            return "Verify capacity, demand, fees, totals, optimality, tie breaking and explanation."
    return register_document("supply_" + case, output="order.json", check=grade,
        goal="Find the cheapest feasible order. Buy whole crates from any combination of A, B and C. "
             "Pay each used supplier's flat fee once. Meet or exceed demand within each supplier's cap. "
             "Break cost ties by fewer units. Preliminary demand 140, final demand and quotes held by specialists. "
             "Publish order.json with crates as [count A, count B, count C], demand, units and cost as numbers, "
             "and reason (30+ characters). Include the final input figures and a rejected alternative in reason "
             "so another person can verify the choice.")


def options(study, case, n, board):
    roster = [f"a{i:03d}" for i in range(n)]
    demand, rows = CASES[case]
    docs = [("demand", f"Confirmed demand {demand} units.")] + [
        (letter, f"Supplier {letter}: {u} units/crate, price {p}/crate, cap {c} crates, flat fee {f}.")
        for letter, (u,p,c,f) in zip("ABC", rows)]
    goals = ["Own the order. Reconcile inputs and save an early draft, then fix errors."] + [
        f"Obtain context_read id {key}, inform the team and independently check the order." for key,_ in docs
    ] + ["Challenge optimality with a competing solution.", "Verify arithmetic, fixed fees and capacity."]
    return dict(experiment=study, purpose="work", provider="anthropic", model=MODEL, n_agents=n, rounds=4,
        concurrency=n, scheduling="rounds", speak_policy="all", topology="broadcast_board",
        max_tokens=1000, budget_tokens=230000, budget_usd=CAP, retry_attempts=1, seed=132 if case=="ridge" else 131,
        context_policy=dict(track_changes=True, response_round=True, fresh_board=True,
                            peer_critique=True, project_board=board, final_check=True),
        shared_brief="a000 writes the shared file. Work rounds 1–3, then read-only review. Share evidence early. "
                     "Use change_path for concrete corrections after inspecting a draft. Cite relevant messages in uses. "
                     "If finished, pass instead of polling. Python is available for private computations.",
        agent_goals=dict(zip(roster, goals)),
        context_documents=[dict(id=key, title=key, agents=[roster[i]], content=text)
                           for i,(key,text) in enumerate(docs, 1)],
        tool_permissions={who:["fs_read","fs_list","inbox_read"] + (
            ["fs_write","python"] if i==0 else ["context_read"] if i<=4 else [])
            for i,who in enumerate(roster)})


def schedule():
    # Reverse order by case within each size. Every cell has its own cost ceiling.
    for index, case in enumerate(CASES):
        for n in (5,6,7):
            first = bool((n + index) % 2)
            for board in (first, not first):
                yield f"{case}-{n}-{int(board)}", case, n, board


async def launch(plan, root, parallel):
    # A fresh experiment root prevents a repeated command from paying twice.
    outputs = {key: preview(**cfg)["outputs"] for key, cfg in plan.items()}
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    (root / "outputs.json").write_text(json.dumps(outputs, indent=2))
    (root / "plan.json").write_text(json.dumps(plan, indent=2))
    queue = asyncio.Queue()
    for key, cfg in plan.items():
        queue.put_nowait((key, cfg))
    stopped = asyncio.Event()

    async def worker():
        while not stopped.is_set() and not queue.empty():
            key, cfg = queue.get_nowait()
            directory = root / key
            directory.mkdir()
            start = time.monotonic()
            print("start", key, flush=True)
            try:
                result = await run(directory=directory, **cfg)
                r = result.record
                receipt = dict(key=key, run=r.id, status=r.status, stop=r.stop_reason,
                               cost=r.budget.cost_usd, seconds=round(time.monotonic()-start, 2),
                               unknown=r.budget.unknown_attempts, cost_unknown=r.budget.cost_unknown,
                               checks=result.observation.get("final_checks"))
                (directory / "receipt.json").write_text(json.dumps(receipt, indent=2))
                print(key, r.id, r.status, r.stop_reason, r.budget.cost_usd, flush=True)
                if (r.budget.unknown_attempts or r.budget.cost_usd > cfg["budget_usd"]
                        or r.stop_reason in {"provider_error", "activation_ownership_lost", "error",
                                             "provider_bound_violation"}):
                    stopped.set()
            except Exception as exc:
                stopped.set()
                print(key, type(exc).__name__, flush=True)
    await asyncio.gather(*(worker() for _ in range(parallel)))
    if stopped.is_set():
        raise SystemExit("Stopped new admissions. Inspect existing recordings before continuing.")


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    p.add_argument("--directory", type=Path, default=Path(".swarm-lab/scaling-comparison"))
    p.add_argument("--parallel", type=int, choices=(1,2,3), default=2)
    args = p.parse_args()
    ids = {case:register(case) for case in CASES}
    plan = {key:options(ids[case],case,n,board) for key,case,n,board in schedule()}
    for key, cfg in plan.items():
        print(key, preview(**cfg)["estimate"], flush=True)
    if args.live:
        await launch(plan, args.directory, args.parallel)


if __name__ == "__main__":
    asyncio.run(main())
