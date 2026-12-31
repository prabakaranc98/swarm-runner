"""Live Auto MPG experiment. Preview unless --live is supplied."""

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.models import LUNA_MODEL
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
    actors = [f"a{i:03d}" for i in range(len(goals))]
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
        agent_models=dict.fromkeys(actors, LUNA_MODEL),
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


def reviewed_plan(*, focus=False):
    config = plan()
    config.update(
        rounds=4, staged_review=True, repair_rounds=1, file_leads={"report.md": "a005"},
        budget_usd=1.15, budget_tokens=1_500_000, max_tokens=2400, agent_max_tokens={"a005": 3600},
        context_policy=dict(pace_tokens=True, fresh_board=True, recall_pages=True, focus_work=focus),
        shared_brief="Independently test and publish your own candidate in the first round. "
        "Share measured evidence including negative results. In round two challenge and retest. "
        "Only the report lead edits report.md. Explain disagreements and risks for later years. "
        "Then follow review and correction assignments. Use peer_check for supported findings. "
        "Never claim to have tested hidden data.",
        tool_permissions={a: tools + ["peer_check", "plan_update"] for a, tools in config["tool_permissions"].items()},
    )
    return config


def comparison(n):
    """Identical specialist instructions and one fixed editor across population sizes."""
    source = reviewed_plan(focus=True)
    agents = [f"a{i:03d}" for i in range(n)]
    roles = {agent: "Test a distinct prediction or uncertainty hypothesis. Compare with another model. "
                    "Independently check the latest report against measured results." for agent in agents}
    roles["a000"] = source["agent_goals"]["a005"]
    return dict(source, n_agents=n, concurrency=n, agent_goals=roles,
                agent_models=dict.fromkeys(agents, LUNA_MODEL), agent_max_tokens={"a000": 3600},
                file_leads={"report.md": "a000"}, budget_usd=0.24,
                tool_permissions={a: source["tool_permissions"][a] for a in agents})


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--review", action="store_true", help="Reserve peer review and correction rounds")
    parser.add_argument("--focus", action="store_true", help="Use focused work with pending contribution reminders")
    parser.add_argument("--compare", action="store_true", help="Reviewed Luna trials with 5, 6 and 7 agents")
    args = parser.parse_args()
    if args.compare:
        from swarm_lab.sdk import preview, run
        for n in (5, 6, 7):
            study = comparison(n)
            print(n, preview(**study)["estimate"], "cap", study["budget_usd"], flush=True)
            if args.live:
                result = await run(**study)
                print(result.record.id, result.record.status, result.record.stop_reason, flush=True)
                if result.record.stop_reason == "provider_error":
                    break
        return
    if args.focus and not args.review:
        parser.error("--focus requires --review")
    study = reviewed_plan(focus=args.focus) if args.review else plan()
    config = resolve_run_config(study)
    print(f"{config.n_agents} {LUNA_MODEL} agents. Estimated cap ${config.budget_usd:.2f}.", flush=True)
    if args.live:
        manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
        try:
            record = await manager.start(study)
            print(record.id, flush=True)
            await manager._tasks[record.id]
            print(manager.get(record.id).status, flush=True)
        finally:
            manager.close()


if __name__ == "__main__":
    asyncio.run(main())
