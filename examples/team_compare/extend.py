"""Optional changed-input block. One campaign, lock and spend journal across both plans."""

import argparse
import asyncio
import fcntl
import json
from pathlib import Path

import anthropic
import httpx

import run
from audit import audit, extension_plan
from extended_grants import extended_grants
from problems import TASKS
from protocol import compact


async def extend(root, live):
    with (root / "plan.json").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = json.load(lock)
        if base != run.manifest():
            raise ValueError("Original study changed")
        path = root / "extension.json"
        if path.exists():
            raise ValueError(
                "Extension already started. Reconcile before any further dispatch."
            )
        verified = audit(root)
        budget = run.Budget(root / "usage.jsonl", run.CAP)
        plan = extension_plan(base)
        print(
            len(plan["cases"]),
            "teams, remaining estimated USD",
            round(budget.cap - budget.spent, 6),
        )
        if not live:
            return
        key = run.get_settings().anthropic_api_key
        if not key:
            raise RuntimeError("Missing provider credentials")
        # Preserve all verified base scores even if the provider stops during the extension.
        (root / "base-verified.json").write_text(compact(verified))
        with path.open("x") as output:
            output.write(compact(plan))
        TASKS["grantsXL"] = extended_grants()
        try:
            await dispatch(root, plan, key, budget)
        finally:
            del TASKS["grantsXL"]


async def dispatch(root, plan, key, budget):
    async with httpx.AsyncClient(
        timeout=90,
        trust_env=False,
        event_hooks={"request": [run.before], "response": [run.after]},
    ) as http:
        client = anthropic.AsyncAnthropic(
            api_key=key,
            base_url="https://api.anthropic.com",
            http_client=http,
            max_retries=0,
        )
        for i in range(0, len(plan["cases"]), 2):
            results = await asyncio.gather(
                *(run.trial(root, client, budget, c) for c in plan["cases"][i : i + 2]),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
    print(
        "Settled estimate",
        round(budget.spent, 6),
        "held",
        sum(budget.held.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    asyncio.run(extend(args.root, args.live))
