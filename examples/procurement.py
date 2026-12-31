"""Study how distributed evidence reaches a single procurement decision."""
import argparse
import asyncio
import json

from swarm_lab.sdk import audit_messages, preview, register_document, run

QUOTES = {"ash": (12, 17), "elm": (20, 29), "oak": (8, 12)}
DEMAND = 126
FEES = {"ash": 17, "elm": 8, "oak": 0}


def bid(vendor):
    units, price = QUOTES[vendor]
    crates = (DEMAND + units - 1) // units
    return crates * price + FEES[vendor], vendor, crates


def grade(raw):
    try:
        p = json.loads(raw)
        if not isinstance(p, dict):
            raise ValueError
    except (ValueError, RecursionError):
        return "Submit a JSON object."
    if (p.get("cost"), p.get("vendor"), p.get("crates")) != min(map(bid, QUOTES)):
        return "Recheck the minimum delivered cost using both current updates, whole crates and one vendor."
    if p.get("demand") != DEMAND or p.get("fee") != FEES[p["vendor"]]:
        return "Verify the exact demand and fee for the chosen vendor."
    if not isinstance(p.get("reason"), str) or len(p["reason"].strip()) < 40:
        return "Explain the calculation and a rejected alternative."
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--control", action="store_true", help="Use ordinary direct messages only")
    parser.add_argument("--writer-last", action="store_true", help="Let the designated writer finish after peers")
    parser.add_argument("--rounds", type=int, default=3, choices=(2, 3))
    flags = parser.parse_args()
    study = register_document("market_order", output="order.json", check=grade, stop_when_valid=True,
        goal="Buy whole crates from one vendor to cover a festival order at lowest delivered cost. "
             "Vendor quotes [units per crate, price per crate] are " + json.dumps(QUOTES) +
             ". Preliminary estimate 100 units before freight. Two specialists have updated documents. "
             "Submit order.json with vendor, crates, demand, fee, cost and reason (40+ characters describing "
             "the arithmetic and a rejected alternative). Confirm the updates with the team.")
    roster = dict.fromkeys(("a000", "a001", "a002"), "gpt-6-luna")
    config = dict(
        experiment=study, purpose="work", provider="openai", model=roster["a000"],
        n_agents=3, rounds=flags.rounds, concurrency=3, budget_usd=0.15, budget_tokens=300000,
        agent_models=roster, max_tokens=1800, retry_attempts=1,
        context_policy={"track_changes": not flags.control, "fresh_board": True},
        final_writer="a000" if flags.writer_last else None,
        shared_brief="a000 owns order.json. Specialists should inspect the writer's draft, challenge "
                     "specific defects with evidence and verify the new version. Use versioned change "
                     "requests when available. Cite the messages you use to revise the order.",
        agent_goals={"a000": "Publish an initial estimate early, then reconcile both updates in the file.",
                     "a001": "Check the order against context_read id attendance. Explain the implications to the writer.",
                     "a002": "Check the order against context_read id freight. Flag errors to the writer."},
        context_documents=[
            dict(id="attendance", title="Final attendance", agents=["a001"],
                 content=f"Confirmed demand is {DEMAND} units. Report this to the writer."),
            dict(id="freight", title="Freight costs", agents=["a002"],
                 content=f"Add one flat fee per order, by vendor: {json.dumps(FEES)}. Inform the writer.")],
        tool_permissions={who: ["fs_read", "fs_list", "inbox_read"] +
                          (["fs_write"] if who == "a000" else ["context_read"]) for who in roster},
    )
    plan = preview(**config)
    print(plan["estimate"], plan["notice"], flush=True)
    if flags.live:
        result = asyncio.run(run(**config))
        print(result.record.id, result.record.status, result.record.stop_reason)
        print(result.files.get("order.json", "No shared output"))
        for key, route in audit_messages(result.record.id)["messages"].items():
            if "change" in route or "writes" in route:
                print(key, route)
        if not result.record.metrics or not result.record.metrics.task_success:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
