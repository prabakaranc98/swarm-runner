"""A bounded policy search. Agents submit data. Only the fixed evaluator runs code."""

import json
import random
from math import gcd
from dataclasses import replace
from functools import lru_cache
from statistics import mean

from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin, VOICES, _obs
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.contributions import ContributionRule
from swarm_lab.harness.skills import Skill

BRIEF = (
    "Minimize the total weighted completion time for a single worker. A job lasts d units and has priority w. "
    "A scheduling skill sorts jobs by ascending a*d + b*w. Experiment with integer weights a,b from -8 to 8. "
    "Call audit_strategy with a and b. Publish your best candidate in strategies/<your agent ID>.json "
    "as a JSON object with exactly three fields, integer a, integer b and a lesson string describing audit evidence. "
    "Compare notes and revise after auditing. The best validated score qualifies for a held-out trial."
)


@lru_cache(maxsize=1024)
def score(a, b, split):
    """Each split uses disjoint, fixed instances. Lower is better."""
    costs = []
    for case in range(12):
        rng = random.Random(f"dispatch-v1/{split}/{case}")
        jobs = [(rng.randint(1, 16), rng.randint(1, 9)) for _ in range(10)]
        elapsed = cost = 0
        for d, w in sorted(jobs, key=lambda job: a * job[0] + b * job[1]):
            elapsed += d
            cost += w * elapsed
        costs.append(cost)
    return round(mean(costs), 3)


def weights(data):
    if not isinstance(data, dict) or any(type(data.get(k)) is not int or abs(data[k]) > 8 for k in ("a", "b")):
        raise ValueError("Supply two integer weights a and b in [-8, 8].")
    return data["a"], data["b"]


def audit(*, args, **_):
    if set(args) - {"a", "b", "scope"}:
        raise ValueError("Only training instances are available.")
    a, b = weights(args)
    return dict(a=a, b=b, cost=score(a, b, "train"), baseline=score(0, 0, "train"))


def parse_policy(raw):
    data = json.loads(raw)
    a, b = weights(data)
    if (set(data) != {"a", "b", "lesson"} or not isinstance(data["lesson"], str)
            or not 10 <= len(data["lesson"].strip()) <= 480):
        raise ValueError("Invalid policy lesson")
    return a, b, data["lesson"]


def weight_ratio(params):
    # Multiplying both weights by the same positive factor preserves the ordering and ties.
    a, b = weights(params)
    factor = gcd(a, b) or 1
    return [a // factor, b // factor]


SUBMISSION = ContributionRule(
    "strategies/{agent}.json", "audit_strategy",
    "Use fs_write in shared scope with your measured a, b and lesson. Explain the evidence. "
    "Compare alternatives after publishing.",
    parse_policy,
    family_label="weight ratios", family=weight_ratio,
    proposal=lambda data: (dict(a=data[0], b=data[1]), data[2]),
    selected_actor=lambda obs: (obs.get("policy_trial") or {}).get("agent"),
    trial_projection=lambda r: (dict(a=r["a"], b=r["b"]), dict(training_cost=r["cost"])),
    public_measurement=lambda p: f"a={p[0]} b={p[1]} training cost={score(p[0], p[1], 'train')}",
)


def candidates(space):
    rows = [
        dict(agent=item["actor"], path=item["path"], version=item["write_id"], a=a, b=b,
             lesson=lesson, validation=score(a, b, "validation"))
        for item, (a, b, lesson) in SUBMISSION.submissions(space)
    ]
    return sorted(rows, key=lambda row: (row["validation"], row["agent"]))


class Discovery(SwarmStudyPlugin):
    contribution_rule = SUBMISSION
    turn_protocol = "actions"
    skills = (Skill("policy_audit", "1", "Audit one change at a time.",
                    "Record a baseline. Change a single weight and score it on identical jobs. "
                    "Keep the lower cost. Record the failed alternative and why you reverted it."),)

    def __init__(self):
        super().__init__(StudySpec(
            "dispatch_search", "discovery", "Scheduling policy search", BRIEF, "strategies/a000.json", 6,
            VOICES, replace(_obs(("audit", "compare", "revise"), "strategies/a000.json", ("cost", "lesson")),
                            artifact_kind="policies"), "",
        ))

    def extra_tools(self):
        return (ToolSpec("audit_strategy", audit, "private",
                         "Run the fixed training jobs with integer weights a and b. Lower cost is better.",
                         effect="local_read"),)

    def system_prompt(self, agent, config):
        start = f"\nStarting policy weights: {config.starting_weights}. Audit before revising." if config.starting_weights else ""
        return self.style_prompt(agent, config) + start + (
            '\nReturn a JSON object with an "actions" list. Use fs_write in shared scope. Read before revising. '
            'Example action {"action":"tool","tool":"audit_strategy","args":{"a":0,"b":0}}.'
        )

    def mock_plan(self, agent_index, config, round_index, context=None):
        state = context or {}
        path = f"strategies/a{agent_index:03d}.json"
        moves = [(1, 0), (0, -1), (1, -1), (2, -3), (1, -2), (-1, 1)]
        if config.starting_weights is not None:
            a, b = config.starting_weights
            moves = [(max(-8, min(8, a + x)), max(-8, min(8, b + y)))
                     for x, y in [(0, 0), (1, 0), (0, -1), (-1, 0), (0, 1), (1, -1)]]
        if round_index in (1, 3):
            a, b = moves[(agent_index + round_index // 2) % len(moves)]
            return [{"action": "tool", "tool": "audit_strategy", "args": {"a": a, "b": b}}]
        if round_index in (2, 4):
            receipt = json.loads(state.get("last_tool") or "{}")
            if receipt.get("tool") != "audit_strategy" or not receipt.get("ok"):
                return [{"action": "pass"}]
            r = receipt["result"]
            data = dict(a=r["a"], b=r["b"], lesson=f"Training cost {r['cost']} against baseline {r['baseline']}.")
            steps = []
            if path in state.get("shared_files", []):
                old = moves[agent_index % len(moves)]
                if score(*old, "train") <= r["cost"]:
                    return [{"action": "say", "text": "I retained my first policy after a second audit."}]
                steps.append({"action": "tool", "tool": "fs_read", "args": {"scope": "shared", "path": path}})
            return [*steps, {"action": "tool", "tool": "fs_write",
                             "args": {"path": path, "scope": "shared", "content": json.dumps(data)}},
                    {"action": "say", "text": f"I submitted {path} with training cost {r['cost']}."}]
        return [{"action": "pass"}]

    def is_submission_path(self, path):
        return path.startswith("strategies/") and path.endswith(".json")

    def required_artifact_report(self, space):
        rows = candidates(space)
        if not rows:
            return dict(ok=False, reason="missing", path="strategies/a000.json",
                        detail="Publish a valid policy under your own identity.")
        return dict(ok=True, path=min(r["path"] for r in rows), paths=[r["path"] for r in rows], reason=None,
                    detail="A candidate was submitted. Inspect validation and held-out scores separately.")

    def canonical_artifact(self, space):
        rows = candidates(space)
        return {"text": "\n\n".join(f"## {r['agent']} · weights {r['a']}, {r['b']}\n{r['lesson']}" for r in rows)}

    def annotate_observation(self, space, observation):
        rows = candidates(space)
        observation["policies"] = rows
        observation["deck_markdown"] = self.canonical_artifact(space)["text"]
        observation["deck_produced"] = bool(rows)


    def finalize_observation(self, observation, config):
        if not observation.get("policies"):
            return
        best = observation["policies"][0]
        baseline = config.starting_weights or (0, 0)
        # Freeze the validation winner before testing. The tool cannot access this split.
        split = f"heldout/{config.seed}"
        observation["policy_trial"] = dict(
            agent=best["agent"], weights=[best["a"], best["b"]], baseline=list(baseline),
            baseline_cost=score(*baseline, split), candidate_cost=score(best["a"], best["b"], split),
            split=split, instances=12,
        )
        trial = observation["policy_trial"]
        observation["objective_result"] = dict(
            name="Held-out scheduling cost", direction="lower",
            value=trial["candidate_cost"], baseline=trial["baseline_cost"],
            passed=trial["candidate_cost"] < trial["baseline_cost"],
        )
