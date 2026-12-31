"""A shared deliverable with a private tool and a public measurement projection."""
import argparse
import asyncio
import json
from pathlib import Path

from programme import SESSIONS, check, points
from scaling import MODEL, launch
from swarm_lab.sdk import ToolSpec, preview, register_document


def evaluate(*, args, **_):
    codes = args.get("codes")
    return {"points": points(codes), "codes": codes, "slots": [SESSIONS[k] for k in codes]}


def public_score(result):
    return {"codes": sorted(result["codes"])}, {"points": result["points"]}


def plans():
    study = register_document("session_selection", output="programme.json", check=check, version="1",
        goal="Choose exactly three non-overlapping sessions maximizing audience points. Touching boundaries "
             "are valid. Each session gives start, end and points. " + json.dumps(SESSIONS) +
             " Save programme.json with codes (array), points (number), and rationale (at least 40 characters) "
             "explaining a tradeoff. Use score_sessions to test proposed schedules.",
        tools=(ToolSpec("score_sessions", evaluate, "private",
                        'Test three sessions with {"codes":["A","D","F"]}. Zero means overlap.', effect="local_read"),),
        evidence_tool="score_sessions", trial_projection=public_score)
    base = dict(experiment=study, provider="anthropic", model=MODEL, n_agents=5, concurrency=5,
                rounds=3, seed=71, scheduling="rounds", topology="broadcast_board", speak_policy="all",
                purpose="work", budget_usd=.95, budget_tokens=400000, max_tokens=1600, retry_attempts=1,
                tool_permissions={f"a{i:03d}":["score_sessions","fs_list","fs_read","fs_write","inbox_read"]
                                  for i in range(5)})
    return {mode:dict(base, context_policy=dict(trial_snapshot=mode)) for mode in ("self","team")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--directory", type=Path, default=Path(".swarm-lab/programme-pair"))
    args = parser.parse_args()
    configs = plans()
    for mode, cfg in configs.items():
        print(mode, preview(**cfg)["outputs"], cfg["budget_usd"], flush=True)
    if args.live:
        asyncio.run(launch(configs, args.directory, 1))
