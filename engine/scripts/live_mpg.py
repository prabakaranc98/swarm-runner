"""Live Auto MPG experiment. Preview unless --live is supplied."""

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.models import mixed_ten
from swarm_lab.providers import ProviderRegistry


def plan():
    goals = [
        "Investigate missing horsepower with Python. Test sensitivity.",
        "Investigate nonlinearity in weight with Python. Quantify errors.",
        "Test a deliberately parsimonious challenger and compare its signed bias.",
        "Analyze time trends and distribution shift with Python. Publish quantitative evidence.",
        "Assess whether acceleration and displacement add predictive value.",
        "Own shared report.md. Write an early analysis with validation numbers then incorporate peers' results and limitations.",
        "Challenge country indicator effects and generalization.",
        "Test interval calibration with Python. Compare coverage and penalty by year.",
        "Critique the leading model and look for underprediction. Send concrete feedback to a005.",
        "Independently verify a peer's validation result and warn the editor of unsupported claims.",
    ]
    actors = list(mixed_ten())
    tools = [
        "mpg_data",
        "fit_mpg",
        "fs_list",
        "fs_read",
        "fs_write",
        "python",
        "bash",
        "inbox_read",
        "memory_write",
        "memory_read",
        "handoff_ack",
    ]
    return dict(
        experiment="fuel_economy",
        provider="openai",
        model="gpt-6-luna",
        agent_models=mixed_ten(),
        n_agents=10,
        seed=7,
        rounds=2,
        scheduling="rounds",
        concurrency=10,
        topology="broadcast_board",
        max_tokens=1600,
        budget_usd=1.25,
        budget_tokens=750000,
        retry_attempts=1,
        purpose="work",
        prompt_condition="explicit",
        agent_goals=dict(zip(actors, goals)),
        shared_brief="Think independently before comparing evidence. Test your own hypothesis. "
        "Use fit_mpg and submit a candidate in the first round. Publish measured results even when worse. "
        "Send the editor a005 your evidence. In the second round critique, retest or revise. Use pass when finished.",
        tool_permissions={a: tools for a in actors},
    )


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    resolve_run_config(plan())
    print("10 mixed agents. Estimated cap $1.25.", flush=True)
    if args.live:
        manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
        try:
            record = await manager.start(plan())
            print(record.id, flush=True)
            await manager._tasks[record.id]
            print(manager.get(record.id).status, flush=True)
        finally:
            manager.close()


if __name__ == "__main__":
    asyncio.run(main())
