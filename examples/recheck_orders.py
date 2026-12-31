"""Recheck only recorded, interrupted final reviews. Never edit the original study or repeat a paid attempt."""
import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from scaling import MODEL, register, schedule, score_file
from swarm_lab.experiments.registry import get_teamwork_plugin
from swarm_lab.harness.agent_turn import AdmittedReply
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.final_check import FinalChecks
from swarm_lab.harness.policy import complete_admitted
from swarm_lab.harness.types import RunConfig
from swarm_lab.harness.workspace import Workspace
from swarm_lab.providers import ProviderRegistry


def pending(folder, case):
    db_path = folder / "runs.sqlite"
    if not db_path.exists() or (folder / "recheck.jsonl").exists():
        return
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        record = db.execute("SELECT id,config_json,budget_json,error FROM runs WHERE status='failed'").fetchone()
        if not record or "omit_tools" not in (record[3] or ""):
            return
        key, cfg, spent, _ = record
        config = RunConfig.model_validate_json(cfg)
        if (config.model != MODEL or config.provider != "anthropic" or config.experiment != "supply_" + case
                or config.agent_models or not config.context_policy.final_check or json.loads(spent)["unknown_attempts"]):
            raise ValueError("Expected the registered Sonnet study and fully settled prior attempts")
        if db.execute("""SELECT 1 FROM traces WHERE kind='model_attempt' AND run_id=?
                    AND json_extract(payload_json,'$.round')=?""", (key,config.rounds)).fetchone():
            raise ValueError("A review attempt already ran")
        event = db.execute("""SELECT payload_json FROM events WHERE kind='round_started' AND run_id=?
                    AND json_extract(payload_json,'$.round')=?""", (key,config.rounds)).fetchone()
        job, = json.loads(event[0])["final_checks"]["items"]
        actor = job["reviewer"]
        if (job["path"] != "order.json" or job["author"] == actor or "fs_read" not in config.tool_permissions[actor]
                or config.topology != "broadcast_board"):
            raise ValueError("Unverified assignment")
        shared = Workspace(folder / "workspaces" / key / "shared", initialize=False)
        text, version = shared.read_version(job["path"])
        if version.get("write_id") != job["write_id"] or shared.last_author(job["path"]) != job["author"]:
            raise ValueError("The assigned file changed")
        checks = FinalChecks()
        checks.valid = score_file(case, text)["state"] == "optimal"
        checks.targets[job["path"]] = checks.jobs[actor] = job
        return key, checks, shared, actor, config.model_copy(update={"budget_usd":.03})


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, default=Path(".swarm-lab/scaling-comparison"))
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    goals = {c:get_teamwork_plugin(register(c)).common_goal for c in ("harbor","ridge")}
    for name, case, _, _ in schedule():
        folder = args.directory / name
        job = pending(folder,case)
        if not job:
            continue
        key, checks, shared, actor, config = job
        print(name, actor, key, flush=True)
        if not args.live:
            continue
        provider = ProviderRegistry().get("anthropic")
        budget = Budget(config)
        with (folder / "recheck.jsonl").open("x") as f:
            attempts = []
            def log(event):
                print(json.dumps(event), file=f, flush=True)

            def trace(data):
                log(data)
                if data.get("state") == "settled" and not data.get("error"):
                    attempts.append(data["attempt_id"])

            async def observe(kind, data):
                log({"kind":kind, "payload":data})

            async def complete(call):
                result = await complete_admitted(provider, call.messages, model=MODEL, max_tokens=1000, attempts=1,
                    budget=budget, lock=asyncio.Lock(), provider_name="anthropic", should_stop=lambda:False,
                    attempt_trace=trace, attempt_context=dict(round=config.rounds, agent_id=actor, turn_id=call.turn_id))
                return AdmittedReply(result, attempts[-1], budget.cost_usd) if result else None

            await checks.review(actor, shared, config, goals[case], complete, observe)
            report = checks.report(shared, closed=True)
            log(dict(kind="result", run=key, report=report, budget=budget.snapshot().model_dump()))
            print(report["items"][0]["verdict"], budget.cost_usd, flush=True)
            if budget.unknown_attempts or budget.cost_usd > .03:
                break


if __name__ == "__main__":
    asyncio.run(main())
