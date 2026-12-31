"""Single-call diagnostic. Replay failed final prompts unchanged via the provider, outside team scores."""

import argparse
import asyncio
import fcntl
import json
from pathlib import Path
import time

import anthropic
import httpx

from audit import audit, digest, journal, rows
from extended_grants import extended_grants
from protocol import compact, decode
from run import Budget, CAP, SONNET, get_settings, token_cost


def report(root, plan, prompts, limit):
    recorded = json.loads((root / "limit-replay" / "plan.json").read_text())
    expected = dict(
        cap=plan["cap"], model=SONNET, max_output=limit, keys=sorted(prompts)
    )
    if recorded != expected:
        raise ValueError("Replay plan mismatch")
    events = journal(
        root / "limit-replay", dict(model=SONNET, max_output=limit, cap=plan["cap"])
    )
    if set(events) != set(prompts):
        raise ValueError("Missing or extra replay")
    task = extended_grants()
    scores = []
    for key, event in events.items():
        if digest(prompts[key]) != event["digest"]:
            raise ValueError("Replay input changed")
        args, error = decode(event["text"], "final", task, {})
        if event["finish"] != "end_turn":
            error = event["finish"]
        answer = None if error else args["answer"]
        scores.append(
            dict(
                key=key,
                answer=answer,
                error=error,
                inputs=event["inputs"],
                outputs=event["outputs"],
                cost=event["cost"],
                **task.score(answer),
            )
        )
    return dict(limit=limit, model=SONNET, scores=scores)


async def run_probe(root, limit, live):
    with (root / "plan.json").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        verified = audit(root)
        plan = json.load(lock)
        if plan["cap"] != CAP or plan["model"] != SONNET or limit <= plan["max_output"]:
            raise ValueError("Expected the original campaign and a higher limit")
        candidates = [
            t
            for t in verified["teams"]
            if t["task"] == "grantsXL" and t["pattern"] == "lead"
        ]
        keys = {t["id"] + "/final/a0" for t in candidates}
        log = list(rows(root / "usage.jsonl"))
        prompts = {
            e["key"]: e["prompt"]
            for e in log
            if e["key"] in keys and e["event"] == "start"
        }
        failed = {
            e["key"] for e in log if e["event"] == "end" and e["finish"] == "max_tokens"
        }
        if not keys or set(prompts) != keys or not keys <= failed:
            raise ValueError("Require a matched block of truncated final prompts")
        left = round(CAP - sum(t["cost"] for t in verified["teams"]), 8)
        costs = {
            key: token_cost(
                "anthropic", len(json.dumps(p).encode()) + 512, limit, SONNET
            )
            for key, p in prompts.items()
        }
        folder = root / "limit-replay"
        if not live:
            if folder.exists():
                return report(root, dict(cap=left), prompts, limit)
            return dict(
                prompts=len(prompts), reserve=sum(costs.values()), remaining=left
            )
        if sum(costs.values()) > left:
            raise ValueError("Insufficient estimated budget for whole block")
        key = get_settings().anthropic_api_key
        if not key:
            raise RuntimeError("Missing provider credentials")
        folder.mkdir(mode=0o700, exist_ok=False)
        (folder / "plan.json").write_text(
            compact(dict(cap=left, model=SONNET, max_output=limit, keys=sorted(keys)))
        )
        budget = Budget(folder / "usage.jsonl", left)
        for name, prompt in prompts.items():
            budget.record(
                dict(
                    event="start",
                    key=name,
                    prompt=prompt,
                    digest=digest(prompt),
                    reserve=costs[name],
                    time=time.time(),
                )
            )
        async with httpx.AsyncClient(timeout=180, trust_env=False) as http:
            client = anthropic.AsyncAnthropic(
                api_key=key,
                base_url="https://api.anthropic.com",
                http_client=http,
                max_retries=0,
            )

            async def replay(name, prompt):
                start = time.time()
                msg = await client.messages.create(
                    model=SONNET,
                    max_tokens=limit,
                    messages=[dict(role="user", content=prompt)],
                )
                usage = msg.usage
                if (
                    msg.model != SONNET
                    or not usage.input_tokens
                    or not usage.output_tokens
                    or usage.cache_creation_input_tokens
                    or usage.cache_read_input_tokens
                ):
                    raise ValueError("Usage or model mismatch")
                budget.record(
                    dict(
                        event="end",
                        key=name,
                        digest=digest(prompt),
                        started=start,
                        time=time.time(),
                        model=msg.model,
                        inputs=usage.input_tokens,
                        outputs=usage.output_tokens,
                        text="".join(b.text for b in msg.content if b.type == "text"),
                        finish=msg.stop_reason,
                        cost=token_cost(
                            "anthropic", usage.input_tokens, usage.output_tokens, SONNET
                        ),
                    )
                )

            results = await asyncio.gather(
                *(replay(k, p) for k, p in prompts.items()), return_exceptions=True
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
        return report(root, dict(cap=left), prompts, limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int, default=8192)
    args = parser.parse_args()
    print(compact(asyncio.run(run_probe(args.root, args.limit, args.live))))
