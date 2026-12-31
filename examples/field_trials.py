"""Two matched sharing comparisons and a staged editorial team. Preview unless --live."""
import argparse
import asyncio
from pathlib import Path

from scaling import MODEL, launch
from swarm_lab.sdk import preview


def field_plan():
    plan = {}
    base = dict(provider="anthropic", model=MODEL, purpose="work", topology="broadcast_board",
                seed=71, scheduling="rounds", rounds=2, concurrency=5, n_agents=5, retry_attempts=1,
                budget_tokens=550000, max_tokens=1600, prompt_condition="explicit")
    actors = [f"a{i:03d}" for i in range(5)]
    common = ["fs_list", "fs_read", "fs_write", "memory_read", "memory_write", "context_focus",
              "plan_update", "inbox_read", "handoff_ack", "work_list", "work_update", "claim"]
    for study, tools, cap, order, brief, goals in [
        ("dispatch_search", ["audit_strategy", "skill_read"], 1.05, (False, True),
         "Test rival policies and publish your measured candidate in round one. Compare in round two. "
         "Check a competing hypothesis. Explain whether a repeated trial verifies a claim. Pass when finished.",
         ["Investigate short jobs.", "Investigate high priorities.", "Study the ratio of duration to priority.",
          "Assess sensitivity to ties and propose a robust tradeoff.", "Look for a counterexample to the leading policy."]),
        ("fuel_economy", ["fit_mpg", "mpg_data"], 1.15, (True, False),
         "Submit a measured model in round one. Send quantitative evidence to a000. In round two compare "
         "and critique. Only a000 writes report.md. Reconcile the selection line after changes. Pass when done.",
         ["Submit a model and own report.md. Compare validation scores, discuss interval calibration and temporal drift.",
          "Investigate nonlinearity in weight.", "Investigate horsepower and imputation.",
          "Compare interval calibration with a narrower interval.", "Challenge time trend assumptions and bias."])
    ]:
        for share in order:
            cfg = dict(base, experiment=study, budget_usd=cap, shared_brief=brief, min_contributors=3,
                       context_policy=dict(project_board=True, fresh_board=True, share_trials=share,
                                           evidence_board=study=="dispatch_search"),
                       agent_goals=dict(zip(actors, goals)),
                       tool_permissions={a:common + ["python","bash"] + tools for a in actors})
            plan[f"{study}-{int(share)}"] = cfg

    leads = dict(zip(("pitch.md", "student.md", "owner.md", "teacher.md"), actors))
    editors = actors + ["a005", "a006"]
    plan["newsletter"] = dict(base, experiment="newsletter", n_agents=7, concurrency=7, rounds=5,
        staged_review=True, repair_rounds=1, file_leads=leads, budget_usd=1.60, max_tokens=2100,
        shared_brief="Invent a weekly newsletter with a practical idea about using AI without a paid subscription. "
                     "Give each audience an original 10-minute experiment and a concrete success test. "
                     "Choose your own concept. Each edition must be 90 to 180 words. Publish early. "
                     "Challenge generic advice. Keep all work private. Pass when no further action is warranted.",
        agent_goals=dict(zip(editors, ["Own pitch.md. Reconcile feedback and define how to test return interest.",
            "Write student.md for someone with a phone and no paid tools.", "Write owner.md for a busy shop owner.",
            "Write teacher.md for a mixed-ability class, with an offline option.",
            "Challenge the weakest reader benefit and verify the repair.", "Test whether the worked examples actually work.",
            "Check the three issues for repetition, feasibility and adherence to the promise."])),
        output_constraints=[dict(path=p, unit="words", minimum=90, maximum=180) for p in list(leads)[1:]],
        context_policy=dict(project_board=True, fresh_board=True, focus_work=True, recall_pages=True),
        tool_permissions={a:common + ["skill_read","peer_check"] for a in editors})
    return plan


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/field-trials"))
    args = parser.parse_args()
    plan = field_plan()
    for key, config in plan.items():
        print(key, preview(**config)["estimate"], flush=True)
    if args.live:
        await launch(plan, args.directory, 2)


if __name__ == "__main__":
    asyncio.run(main())
