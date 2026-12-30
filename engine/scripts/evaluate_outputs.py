"""Preview a private, read-only evaluator's evidence coverage. --live makes one paid call."""
import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.harness.budget import token_cost
from swarm_lab.harness.output_evaluator import evidence, validate_review
from swarm_lab.harness.store import RunStore
from swarm_lab.providers.mistral_provider import MistralProvider

LIMIT = 8000


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--model", choices=["mistral-large-latest", "mistral-5-0-flash", "mistral-5-0-nano"],
                        default="mistral-large-latest")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    path = Path(settings.swarm_db_path).resolve()
    root = Path(settings.swarm_workspace_path)
    root = root if root.is_absolute() else path.parent / "workspaces"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        messages, sources, meta = evidence(db, args.run, root)
    prompt_bytes = sum(len(m.content.encode()) for m in messages)
    reserve = token_cost("mistral", prompt_bytes + 1024, LIMIT, args.model)
    if reserve > 0.10:
        parser.error("Evaluator exceeded the $0.10 estimated limit")
    print(json.dumps(dict(run=args.run, requested=args.model, reserved_usd=reserve, **meta)), flush=True)
    if not args.live:
        return
    provider = MistralProvider(settings)
    if not provider.available():
        parser.error("Mistral is unavailable")
    # Record the attempt before dispatch. Unknown usage retains the full local reservation.
    with closing(RunStore(path)) as store:
        key = store.reserve_output_review(args.run, meta["snapshot"], reserve)
        reply = await asyncio.wait_for(provider.complete(messages, model=args.model, max_tokens=LIMIT,
                                                         structured_once=True), timeout=120)
        if not reply.input_tokens or not reply.output_tokens:
            parser.error("No metered answer. Reservation retained.")
        cost = token_cost("mistral", reply.input_tokens, reply.output_tokens, args.model)
        result = None
        try:
            if reply.finish_reason != "stop":
                parser.error(f"Incomplete review ({reply.finish_reason}). No evaluation published.")
            review = validate_review(reply.text, sources)
            if review.verdict == "ready" and (meta["omitted"] or meta["excerpts"]):
                parser.error("Readiness needs complete evidence. No evaluation published.")
            result = dict(**meta, **review.model_dump(), model=reply.model, cost_usd=cost,
                          input_tokens=reply.input_tokens, output_tokens=reply.output_tokens)
        except ValueError as exc:
            parser.error(str(exc).splitlines()[0])
        finally:
            store.settle_output_review(key, cost, result)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
