"""An external lab user defines a study, a tool and a grader. Run without flags for a free preview."""
import argparse
import asyncio
import itertools
import json

from swarm_lab.sdk import ToolSpec, preview, register_document, run

# Session code, start, end, audience points. Sessions may touch at a boundary.
SESSIONS = {"A": (9, 11, 10), "B": (9, 10, 6), "C": (10, 12, 12),
            "D": (11, 13, 11), "E": (12, 14, 9), "F": (13, 14, 5), "G": (10, 11, 4)}


def points(codes):
    if (not isinstance(codes, list) or len(codes) != 3 or
            not all(isinstance(k, str) and k in SESSIONS for k in codes) or len(set(codes)) != 3):
        raise ValueError("Supply three different session codes in codes")
    slots = sorted(SESSIONS[k] for k in codes)
    if any(a[1] > b[0] for a, b in zip(slots, slots[1:])):
        return 0
    return sum(slot[2] for slot in slots)


def score(*, args, **_):
    return {"points": points(args.get("codes"))}


def check(text):
    try:
        proposal = json.loads(text)
        total = points(proposal["codes"])
    except (KeyError, TypeError, ValueError, RecursionError):
        return "Supply JSON with codes, points and rationale."
    if proposal.get("points") != total or total != max(points(list(c)) for c in itertools.combinations(SESSIONS, 3)):
        return "Check the score and look for a higher scoring feasible triple."
    if not isinstance(proposal.get("rationale"), str) or len(proposal["rationale"].strip()) < 40:
        return "Explain the tradeoff in at least 40 characters."
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    study = register_document("event_programme", output="programme.json", check=check, evidence_tool="score_sessions",
        stop_when_valid=True,
        goal="Choose three non-overlapping sessions to maximize audience points. End may equal next start. "
             "Each entry is [start, end, points]. " + json.dumps(SESSIONS) +
             " Submit JSON with codes (array), points (number) and rationale (explain a tradeoff in 40+ characters).",
        tools=(ToolSpec("score_sessions", score, "private",
                        'Score {"codes":["A","D","F"]}. Zero means overlap.', effect="local_read"),))
    roster = {"a000":"gpt-6-luna", "a001":"mistral-5-0-flash", "a002":"mistral-5-0-nano"}
    options = dict(experiment=study, purpose="work", provider="openai", model="gpt-6-luna",
                   n_agents=len(roster), agent_models=roster, rounds=2, concurrency=3,
                   budget_usd=0.15, budget_tokens=300000, max_tokens=1800, retry_attempts=1,
                   shared_brief="Check alternatives independently and send measured findings. "
                                "a000 writes the shared file and revises after feedback. Others challenge the proposal.",
                   tool_permissions={who:["fs_read","fs_list","score_sessions","inbox_read"]
                                     + (["fs_write"] if who=="a000" else []) for who in roster})
    plan = preview(**options)
    print("Preview", plan["estimate"], "Budget USD", plan["budget_usd"], plan["notice"], flush=True)
    if args.live:
        result = asyncio.run(run(**options))
        print(result.record.id, result.record.status, result.record.stop_reason)
        print(result.files.get("programme.json", "No programme submitted"))
        if not result.record.metrics or not result.record.metrics.task_success:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
