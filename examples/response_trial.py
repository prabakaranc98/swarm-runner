"""Matched five-person procurement trial. Only --live contacts Anthropic."""
import argparse
import asyncio
from pathlib import Path

from procurement import DEMAND, FEES, QUOTES, grade
from swarm_lab.sdk import audit_messages, preview, register_document, run


def options(study, response_round):
    roster = [f"a{i:03d}" for i in range(5)]
    return dict(experiment=study, provider="anthropic", model="claude-sonnet-5-6", n_agents=5,
                rounds=3, concurrency=5, scheduling="rounds", speak_policy="all",
                topology="broadcast_board", max_tokens=800, budget_tokens=180000, budget_usd=.40,
                seed=71, retry_attempts=1, purpose="work",
                context_policy=dict(track_changes=True, fresh_board=True, response_round=response_round),
                shared_brief="a000 owns order.json. Publish an early draft with assumptions. "
                             "Peers should inspect the shared draft, check the numbers independently and "
                             "request specific corrections with evidence when warranted. Cite the messages "
                             "used to revise the file. Verify the saved order if time permits.",
                agent_goals=dict(zip(roster, [
                    "Draft the order and reconcile updates. Explain which quotes lose and why.",
                    "Check demand against context_read id attendance and tell the author.",
                    "Check delivered prices against context_read id freight and tell the author.",
                    "Check crate rounding and quantity constraints using the team's evidence.",
                    "Independently challenge the vendor selection and arithmetic."
                ])),
                context_documents=[
                    dict(id="attendance", title="Final attendance", agents=["a001"],
                         content=f"Confirmed demand is {DEMAND} units."),
                    dict(id="freight", title="Freight costs", agents=["a002"],
                         content=f"Flat fee once per order by vendor: {FEES}")],
                tool_permissions={who: ["fs_read", "fs_list", "inbox_read"] +
                    (["fs_write"] if who == "a000" else ["context_read"] if who in roster[1:3] else [])
                    for who in roster})


def register():
    return register_document("response_order", output="order.json", check=grade,
        goal="Buy whole crates from one vendor at minimum delivered cost. Quotes [units per crate, unit price per crate] "
             f"are {QUOTES}. Preliminary estimate 100 units before freight. Two specialists have updates. "
             "Submit order.json with vendor, crates, demand, fee, cost and reason (40+ characters describing "
             "the arithmetic and a rejected alternative).")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--critique", action="store_true", help="Only the project board and peer review condition")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/response-trial"))
    args = parser.parse_args()
    study = register()
    trials = [options(study, flag) for flag in (False, True)]
    if args.critique:
        config = trials[1]
        config["context_policy"].update(project_board=True, peer_critique=True)
        config["budget_usd"] = .38
        trials = [config]
    for config in trials:
        print(config["context_policy"], preview(**config)["estimate"], flush=True)
    if not args.live:
        return
    for config in trials:
        result = await run(directory=args.directory, **config)
        record = result.record
        print(record.id, record.status, record.stop_reason, record.budget.cost_usd, flush=True)
        print(result.files.get("order.json", "No order"))
        print(audit_messages(record.id, directory=args.directory)["totals"], flush=True)
        if record.stop_reason == "provider_error" or record.budget.cost_usd > config["budget_usd"]:
            break


if __name__ == "__main__":
    asyncio.run(main())
