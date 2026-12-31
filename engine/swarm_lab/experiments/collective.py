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


def confirm_exchange(*, agent_id, space, args, **_):
    """Record only the caller's attestation. Replay validates routing and reciprocity."""
    trade, peer, received = (args.get(k) for k in ("trade", "peer", "received"))
    if (set(args) - {"scope", "trade", "peer", "received"} or agent_id not in space.private
            or not isinstance(peer, str) or peer not in space.private or peer == agent_id):
        raise ValueError("Name a different enrolled peer. Only the caller may attest.")
    if not isinstance(trade, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", trade):
        raise ValueError("Agree on a trade label of 1 to 40 letters, digits, underscores or hyphens.")
    if not isinstance(received, str) or not re.fullmatch(r"(?:msg-)?[0-9a-f]{32}", received):
        raise ValueError("Supply the message reference from the peer who delivered your item.")
    return dict(trade=trade, peer=peer, received=received.removeprefix("msg-"), state="attested")


RECEIPT = ToolSpec("confirm_exchange", confirm_exchange, "shared",
                   'After receiving the actual item, attest publicly with {"trade":"agreed-label","peer":"a001",'
                   '"received":"msg-<their delivery ID>"}. Both sides must attest separately.', effect="board")


def settlement(identities, ledger, traces, *, include_pairs=False):
    """Count reciprocal attestations to prior routed deliveries recorded in the final ledger."""
    enrolled = set(identities)
    sections = re.split(r"(?m)^##[ \t]+([^\n]+)$", ledger)
    entries = set()
    for heading, body in zip(sections[1::2], sections[2::2]):
        if heading.strip().casefold() == "settlement":
            for line in body.splitlines():
                fields = line.split()
                if len(fields) == 4 and fields[0] == "Trade":
                    entries.add((fields[1], *sorted(fields[2:])))
    messages, confirmations, used = {}, set(), set()
    rejected = 0
    for row in sorted(traces, key=lambda item: item.seq):
        p = row.payload
        if row.kind == "communication" and p.get("message_id"):
            messages[p["message_id"]] = (p.get("sender"), p.get("recipients") or ())
        if row.kind != "tool_call" or p.get("tool") != RECEIPT.name:
            continue
        result = p.get("result")
        if not p.get("ok") or not isinstance(result, dict) or result.get("state") != "attested":
            rejected += 1
            continue
        actor = p.get("agent_id")
        trade, peer, received = (result.get(k) for k in ("trade", "peer", "received"))
        if not all(isinstance(item, str) and item for item in (actor, trade, peer, received)):
            rejected += 1
            continue
        sender, recipients = messages.get(received, (None, ()))
        if (sender != peer or actor not in recipients or actor == peer or actor not in enrolled
                or peer not in enrolled or (actor, received) in used):
            rejected += 1
            continue
        used.add((actor, received))
        confirmations.add((trade, actor, peer))
    pairs = {(label, a, b) for label, a, b in confirmations
             if a < b and (label, b, a) in confirmations}
    report = dict(attestations=len(confirmations), rejected=rejected, reciprocal=len(pairs),
                  recorded=len(pairs & entries), unverified_entries=len(entries - pairs))
    if include_pairs:
        report["pairs"] = sorted(pairs)
    return report


def exchange_status(*, space, args, **_):
    offset = args.get("offset", 0)
    if set(args) - {"scope", "offset"} or type(offset) is not int or offset < 0:
        raise ValueError("Use only an optional nonnegative offset")
    if space.board_history is None:
        raise ValueError("Receipt history unavailable")
    snapshot = settlement(space.private, "", space.board_history(RECEIPT.name), include_pairs=True)
    pairs = snapshot["pairs"]
    return dict(reciprocal=len(pairs), ledger_lines=["Trade " + " ".join(pair) for pair in pairs[offset:offset+5]],
                next_offset=offset+5 if offset+5 < len(pairs) else None)


EXCHANGE_STATUS = ToolSpec("exchange_status", exchange_status, "shared",
                           "List verified reciprocal receipt pairs before updating the settlement ledger. "
                           "Optional offset for more. Check what the agents actually exchanged. Avoid polling.", effect="local_read", default_enabled=False)
