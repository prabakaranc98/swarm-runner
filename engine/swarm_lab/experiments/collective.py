"""Structural contracts for collective studies and a replayable, public rule election."""

import re
from collections import Counter

from swarm_lab.harness.kit import ToolSpec

SECTIONS = {
    "open_collective": ("Goal", "Outcome"),
    "social_meetup": ("Discussion", "Reflection"),
    "market_exchange": ("Offers", "Settlement"),
    "mechanism_vote": ("Majority", "Consensus"),
}
OPTIONS = ("majority", "consensus", "abstain")


def check_report(space, path, sections):
    text = space.shared.artifact((path,)) or ""
    if not text.strip():
        return {"ok": False, "path": path, "reason": "missing", "detail": f"Publish {path}."}
    blocks = re.split(r"(?m)^##[ \t]+([^\n]+)$", text)
    present = {label.strip().casefold() for label, body in zip(blocks[1::2], blocks[2::2]) if body.strip()}
    missing = [name for name in sections if name.casefold() not in present]
    if missing:
        return {"ok": False, "path": path, "reason": "sections",
                "detail": "Add content under " + ", ".join(f"## {name}" for name in missing) + "."}
    return {"ok": True, "path": path, "reason": None, "detail": None}


def cast_vote(*, agent_id, space, args, **_):
    # The authenticated caller and trace sequence determine eligibility and precedence.
    if agent_id not in space.private or set(args) - {"choice", "revision", "scope"}:
        raise ValueError("Only the enrolled caller can vote. Supply choice and revision.")
    if type(args.get("revision")) is not int or args["revision"] != 1:
        raise ValueError("The rule election is at revision 1.")
    if args.get("choice") not in OPTIONS:
        raise ValueError("Choose majority, consensus or abstain.")
    return {"revision": 1, "choice": args["choice"], "policy": "First valid ballot per agent counts."}


BALLOT = ToolSpec("cast_vote", cast_vote, "shared",
                  'Public rule election. Use {"scope":"shared","revision":1,"choice":"majority"} '
                  'or choose consensus or abstain. Only your first valid ballot counts.', effect="board")


def tally(identities, traces):
    voters = set(identities)
    ballots = {}
    ignored = 0
    for row in sorted(traces, key=lambda t: t.seq):
        p = row.payload
        if row.kind != "tool_call" or p.get("tool") != BALLOT.name:
            continue
        result = p.get("result") or {}
        voter = p.get("agent_id")
        if (not p.get("ok") or voter not in voters or voter in ballots
                or type(result.get("revision")) is not int or result["revision"] != 1
                or result.get("choice") not in OPTIONS):
            ignored += 1
            continue
        ballots[voter] = result["choice"]
    counts = Counter(ballots.values())
    threshold = len(voters) // 2 + 1
    winner = next((name for name in OPTIONS[:2] if counts[name] >= threshold), None)
    return {
        "revision": 1, "eligible": len(voters), "threshold": threshold,
        "cast": len(ballots), "ignored": ignored, "counts": {k: counts[k] for k in OPTIONS},
        "winner": winner, "accepted": winner is not None,
        "state": "decided" if winner else "no_quorum" if len(ballots) < threshold else "undecided",
    }
