"""Run the local, scripted release demonstrations in the lab's configured run store."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.update(OPENAI_API_KEY="", MISTRAL_API_KEY="")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from swarm_lab.config import get_settings
from swarm_lab.experiments.catalog import experiment_catalog
from swarm_lab.harness.manager import RunManager
from swarm_lab.providers.registry import ProviderRegistry


def conditions():
    for study in experiment_catalog()["experiments"]:
        if study.get("live_only"):
            continue
        key = study["id"]
        team = study.get("runner") == "teamwork"
        if key == "public_goods":
            variants = [{"incentive": x} for x in ("shared", "individual")]
        elif key == "competing_incentives":
            variants = [{"topology": x} for x in ("ring", "broadcast_board")]
        elif key == "majority":
            variants = [{"committed_fraction": x} for x in (0, 0.25)]
        elif team:
            variants = [{"scheduling": mode} for mode in ("rounds", "independent")]
        else:
            variants = [{}]
        for variant in variants:
            yield dict(experiment=key, provider="mock", n_agents=10 if key == "curriculum_2027" else 3 if team else 8, seed=7,
                       purpose="experiment", concurrency=2, mentor_enabled=False, **variant)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a dashboard snapshot of all conditions.")
    parser.add_argument("--study", action="append", choices=[s["id"] for s in experiment_catalog()["experiments"]])
    args = parser.parse_args()
    cases = []
    settings = get_settings()
    manager = RunManager(settings.swarm_db_path, ProviderRegistry(settings))
    failed = False
    try:
        for payload in conditions():
            if args.study and payload["experiment"] not in args.study:
                continue
            run = await manager.start(payload)
            await manager._tasks[run.id]
            replay = manager.replay(run.id, view="dashboard")
            record = replay["run"]
            metrics = record["metrics"] or {}
            team = replay.get("teamwork") or {}
            result = dict(study=payload["experiment"], id=run.id, status=record["status"],
                          stop=record["stop_reason"], schedule=record["config"]["scheduling"],
                          agents=payload["n_agents"], incentive=record["config"]["incentive"],
                          topology=record["config"]["topology"], committed=record["config"]["committed_fraction"],
                          messages=metrics.get("message_volume"), goal=metrics.get("task_success"),
                          free_riding=metrics.get("free_riding"), payoff=metrics.get("mean_payoff"),
                          consensus=metrics.get("consensus_time"), polarization=metrics.get("polarization"),
                          result=team.get("deliverable"), behavior=team.get("behavior"), decision=team.get("decision"))
            if team.get("policy_trial"):
                result["trial"] = team["policy_trial"]
            cases.append(result)
            print(json.dumps(result), flush=True)
            failed |= record["status"] != "completed" or bool(team and not result["goal"])
    finally:
        manager.close()
    if args.output:
        args.output.write_text(json.dumps(dict(provider="mock", seed=7, cases=cases), indent=2) + "\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
