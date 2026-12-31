"""Prompt visibility and handoff evidence. No claims about comprehension or intent."""
from bisect import bisect_left
from collections import defaultdict
import json


DELIVERY = ("addressed", "prompt_matches", "no_later_prompt", "tagged_deliveries", "prompt_ids",
            "excerpt_only", "inbox_shown", "replied", "cited_deliveries",
            "single_tagged", "single_full", "single_no_later_prompt", "repeat_board_inputs")
HANDOFF = ("handoffs_in", "acknowledged", "handoffs_read", "verified_handoffs",
           "handoffs_accepted", "handoffs_cited")
TIMING = ("tagged_late_after_main", "tagged_late_during_main", "tagged_late_unknown")


def _late_timing(history, sent_at):
    """Locate a tagged delivery without a later prompt in the recipient's main-turn history.

    A finish is the last observed main transition, not proof of budget or schedule exhaustion.
    Only a matching pair of transitions establishes that a turn was active at send time.
    """
    index = bisect_left(history, (sent_at,))
    if index:
        _, stage, assignment = history[index - 1]
        if index == len(history) and stage == "finished":
            return "tagged_late_after_main"
        if index < len(history) and stage in ("started", "resumed") and assignment is not None:
            _, end, other = history[index]
            if other == assignment and end in ("finished", "cancelled", "failed"):
                return "tagged_late_during_main"
    return "tagged_late_unknown"


def communication_audit(db, run_id, *, routes=None, legacy_review=False):
    from swarm_lab.harness.change_audit import ChangeAudit
    # V3 evaluations counted unaddressed disagreement events and used three channels.
    visible = {"excerpt", "board", "inbox"}
    if not legacy_review:
        visible.update(("request", "direct_recall", "retained"))
    changes = ChangeAudit() if routes is not None else None
    delivery = DELIVERY if legacy_review else DELIVERY + TIMING
    by_agent = defaultdict(lambda: dict.fromkeys(delivery + HANDOFF, 0))
    main_turns = defaultdict(list)
    pending = defaultdict(lambda: defaultdict(list))
    last_prompt, sent, turns = {}, {}, {}
    channels = defaultdict(set)
    repeated = defaultdict(int)
    responded, cited = set(), set()
    messages = single = 0
    for seq, actor, kind, payload in db.execute(
        """SELECT seq,agent_id,kind,payload_json FROM events WHERE run_id=?
        AND kind IN ('message','prompt','reply',?) ORDER BY seq""", (run_id, None if legacy_review else "agent_turn"),
    ):
        if kind == "reply" and not turns:
            continue
        if kind == "prompt":
            last_prompt[actor] = seq
            if not pending.get(actor) and not sent:
                continue
        data = json.loads(payload)
        if kind == "agent_turn":
            if actor and data.get("phase") == "main":
                assignment = data.get("assignment_id") or data.get("round")
                main_turns[actor].append((seq, data.get("stage"), assignment))
            continue
        turn = (actor, data.get("turn_id"))
        if kind == "message":
            if not legacy_review and data.get("kind") == "disagreement" and not data.get("message_id"):
                continue
            recipients = frozenset(data.get("recipients", []))
            messages += 1
            single += len(recipients) == 1
            key = data.get("message_id")
            if key and data.get("tagged"):
                sent[key] = (seq, recipients)
                if changes:
                    changes.message(key, data)
                continue
            prefix = f"{data.get('sender',actor)}: " + str(data.get("text", ""))[:72]
            for person in recipients:
                by_agent[person]["addressed"] += 1
                pending[person][prefix].append(seq)
        elif kind == "reply":
            if changes:
                changes.reply(actor, data)
            for key in turns.get(turn, ()):
                responded.add((key, actor))
        elif actor:
            if changes:
                changes.prompt(actor, data)
            for key, channel in data.get("message_inputs", {}).items():
                if key in sent and actor in sent[key][1] and channel in visible:
                    if channel == "board" and "board" in channels[key, actor]:
                        repeated[key, actor] += 1
                    channels[key, actor].add(channel)
                    if turn[1]:
                        turns.setdefault(turn, set()).add(key)
            if not pending.get(actor):
                continue
            # Only for legacy messages. Credit at most one identical copy per prompt.
            content = "\n".join(m.get("content", "") for m in data.get("messages", []) if m.get("role") == "user")
            for prefix in list(pending[actor]):
                if prefix in content:
                    by_agent[actor]["prompt_matches"] += 1
                    pending[actor][prefix].pop()
                    if not pending[actor][prefix]:
                        del pending[actor][prefix]
    for person, groups in pending.items():
        by_agent[person]["no_later_prompt"] = sum(
            seq > last_prompt.get(person, 0) for seqs in groups.values() for seq in seqs)
    transfers, reads = {}, {}
    for seq, kind, payload in db.execute(
        """SELECT seq,kind,payload_json FROM traces WHERE run_id=? AND
        (kind IN ('handoff','file_write') OR (kind='tool_call' AND json_extract(payload_json,'$.tool') IN ('fs_read','handoff_ack','peer_check')))
        ORDER BY seq""", (run_id,),
    ):
        p = json.loads(payload)
        who = p.get("agent_id")
        if kind == "handoff" and p.get("to_agent"):
            who = p["to_agent"]
            by_agent[who]["handoffs_in"] += 1
            key = p.get("handoff_id")
            if key:
                transfers[who, key] = (p.get("recipient_write_id"), p.get("sha256"), set())
        if kind == "tool_call" and p.get("ok"):
            if changes and p.get("tool") == "peer_check":
                changes.review(p)
            result = p.get("result") or {}
            key = result.get("handoff_id")
            if (who, key) in transfers:
                version, digest, facts = transfers[who, key]
                if p.get("tool") == "handoff_ack":
                    if result.get("skipped"):
                        continue
                    facts.add("acknowledged")
                    if (result.get("status") == "accepted" and "verified_handoffs" in facts
                            and result.get("recipient_write_id") == version and result.get("sha256") == digest):
                        facts.add("handoffs_accepted")
                    continue
                if ((version and result.get("write_id") != version)
                        or (digest and result.get("sha256") != digest)):
                    continue
                facts.add("handoffs_read")
                if version and digest:
                    facts.add("verified_handoffs")
                if result.get("read_ref"):
                    reads[who, result["read_ref"]] = key
        if kind == "file_write" and p.get("scope") == "shared":
            linked = []
            for ref in p.get("uses") or []:
                if not isinstance(ref, str):
                    continue
                if ref.startswith("msg-") and ref[4:] in turns.get((who, p.get("turn_id")), ()):
                    cited.add((ref[4:], who))
                    linked.append(ref[4:])
                key = reads.get((who, ref), ref)
                if (who, key) in transfers and "handoffs_read" in transfers[who, key][2]:
                    transfers[who, key][2].add("handoffs_cited")
            if changes:
                changes.write(seq, p, linked)
    for (actor, _), (_, _, facts) in transfers.items():
        for field in facts:
            by_agent[actor][field] += 1
    for key, (seq, recipients) in sent.items():
        route = dict.fromkeys(delivery, 0)
        for actor in recipients:
            pair = (key, actor)
            by_agent[actor]["repeat_board_inputs"] += repeated.get(pair, 0)
            route["repeat_board_inputs"] += repeated.get(pair, 0)
            shown = channels.get(pair)
            fields = ["addressed", "tagged_deliveries"]
            if last_prompt.get(actor, 0 if legacy_review else -1) < seq:
                fields.append("no_later_prompt")
                if not legacy_review:
                    fields.append(_late_timing(main_turns[actor], seq))
            if len(recipients) == 1:
                fields.append("single_tagged")
                if shown and shown != {"excerpt"}:
                    fields.append("single_full")
                if "no_later_prompt" in fields:
                    fields.append("single_no_later_prompt")
            if shown:
                fields.extend(("prompt_matches", "prompt_ids"))
                if shown == {"excerpt"}:
                    fields.append("excerpt_only")
                if "inbox" in shown:
                    fields.append("inbox_shown")
                if pair in responded:
                    fields.append("replied")
                if pair in cited:
                    fields.append("cited_deliveries")
            for field in fields:
                by_agent[actor][field] += 1
                route[field] += 1
        if routes is not None:
            changes.attach(key, route)
            routes[key] = route
    totals = {key: sum(row[key] for row in by_agent.values()) for key in delivery + HANDOFF}
    return {"messages": messages, "single_recipient": single, **totals}, dict(by_agent)


def inbox_read(*, space, agent_id, args, **_):
    """The host binds recipient selection. A caller cannot inspect a peer's inbox."""
    if set(args) - {"offset", "scope"} or args.get("scope", "private") != "private":
        raise ValueError("Only private scope and an optional offset are supported")
    offset = args.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 1_000_000:
        raise ValueError("Use a non-negative integer offset")
    if not space.inbox_page or agent_id not in space.private:
        raise ValueError("Run inbox unavailable")
    records = space.inbox_page(agent_id, offset)
    return {"messages": [{"id": m.id, "from": m.sender, "step": m.round, "text": m.text, "ref": "msg-"+m.id}
                         for m in records[:3] if agent_id in m.recipients],
            "older_offset": offset + 3 if len(records) > 3 else None}


def record_transfer_pages(space, agent_id, pages):
    """Only a fitted first page followed by a model reply establishes exposure."""
    for page in pages:
        for item in space.received.get(agent_id, ()):
            if all(page.get(k) and item.get(k) == page[k] for k in ("handoff_id", "path", "write_id", "sha256")):
                item["shown_write_id"] = page["write_id"]
                item["shown_ref"] = page["read_ref"]


def handoff_ack(*, space, agent_id, args, **_):
    """An explicit response from the named recipient, distinct from a file read or citation."""
    key = args.get("handoff_id")
    status, note = args.get("status"), args.get("note")
    if not isinstance(key, str) or not key or status not in ("accepted", "blocked", "declined"):
        raise ValueError("Provide handoff_id, status accepted, blocked or declined and a short note")
    if not isinstance(note, str) or not 5 <= len(note.strip()) <= 360:
        raise ValueError("Give a 5 to 360 character note")
    item = next((r for r in space.received.get(agent_id, []) if r.get("handoff_id") == key), None)
    if not item:
        raise ValueError("No such file handoff for this recipient")
    if status == "accepted":
        if not item.get("write_id") or item.get("shown_write_id") != item["write_id"]:
            raise ValueError("Read the transferred file in private scope and wait for its first page before accepting it")
        _, provenance = space.agent(agent_id).read_version(item["path"])
        if provenance.get("write_id") != item["write_id"] or provenance.get("sha256") != item.get("sha256"):
            raise ValueError("Transferred file changed. Request a fresh handoff or report blocked.")
    if item.get("ack_status") == status:
        return {"handoff_id": key, "status": status, "skipped": True,
                "note": "Status already recorded. Continue the work or report a changed assessment."}
    item["ack_status"] = status
    return {"handoff_id": key, "to_agent": item["from_agent"], "path": item["path"],
            "shown_ref": item.get("shown_ref"),
            "recipient_write_id": item.get("write_id"), "sha256": item.get("sha256"),
            "status": status, "note": note.strip()}


def transfer_notice(agent, sender, recipient, path, key, answer, *, opened=False, grants=None):
    label = f"{sender} → {recipient} {path} [ref:{key}]"
    if agent == sender:
        return f"Sent {label}. " + (f"Recipient reported {answer}" if answer else "Awaiting their response.")
    if answer:
        return f"Received {label}. You already responded. If used, cite the read_ref or transfer ID in uses. Recorded response: {answer}"
    if grants is not None and "handoff_ack" not in grants:
        return f"Received {label}. No acknowledgment tool available."
    if not opened and grants is not None and "fs_read" not in grants:
        return f"Received {label}. Private reading unavailable. You can report blocked or declined with handoff_ack."
    step = "Copy opened." if opened else "Open the private copy with fs_read and wait for the result before accepting."
    return f"Received {label}. {step} You can use handoff_ack with the transfer ID and your assessment."


def handoff_notices(db, run_id, agent, *, opened=(), grants=None):
    if not db.execute("SELECT 1 FROM traces WHERE run_id=? AND kind='handoff' LIMIT 1", (run_id,)).fetchone():
        return []
    # A single reverse scan binds the most recent later response to the exact
    # recipient. Keep inbound requests ahead of recaps and outgoing transfers.
    rows = db.execute("""
      SELECT kind, payload_json FROM traces WHERE run_id=? AND (
        (kind='handoff' AND ? IN (json_extract(payload_json,'$.from_agent'),json_extract(payload_json,'$.to_agent')))
        OR (kind='tool_call' AND json_extract(payload_json,'$.tool')='handoff_ack'
         AND json_extract(payload_json,'$.ok')=1
         AND ? IN (json_extract(payload_json,'$.agent_id'),json_extract(payload_json,'$.result.to_agent'))))
      ORDER BY seq DESC""", (run_id, agent, agent))
    answers, waiting, rest = {}, [], []
    for kind, raw in rows:
        p = json.loads(raw)
        if kind == "tool_call":
            result = p.get("result") or {}
            if not result.get("skipped"):
                answers.setdefault((p.get("agent_id"), result.get("handoff_id")),
                                   f"{result.get('status')} {result.get('note')}")
            continue
        key, recipient = p.get("handoff_id"), p.get("to_agent")
        if not key or not p.get("path"):
            continue
        answer = answers.get((recipient, key))
        row = (p["from_agent"], recipient, p["path"], key, answer)
        if agent == recipient and not answer:
            waiting.append(row)
            if len(waiting) == 4:
                break
        elif len(rest) < 4:
            rest.append(row)
    return [transfer_notice(agent, sender, recipient, path, key, answer, opened=key in opened, grants=grants)
            for sender, recipient, path, key, answer in (waiting + rest)[:4]]


def message_flags(db, run_id):
    """Compare the message with the recorded shared state as of transmission."""
    import re
    from collections import deque
    # Use the trace clock for both writes and communication. Avoid treating
    # promises to write, private work, or a later write as shared delivery.
    paths = re.compile(r"(?<![\w/.-])(?:[\w-]+/)*[\w-]+\.(?:md|html|json|csv|py|txt)\b")
    done = re.compile(r"\b(?:published|written|wrote|uploaded|(?:I|we|I.ve|we.ve|I have|we have) shared|submitted|revised|updated|is ready)\b", re.I)
    versions, seen, flags = {}, defaultdict(lambda: deque(maxlen=6)), {}
    for kind, raw in db.execute("""SELECT kind,payload_json FROM traces WHERE run_id=? AND
           kind IN ('communication','file_write') ORDER BY seq""", (run_id,)):
        p = json.loads(raw)
        if kind == "file_write":
            if p.get("scope") == "shared":
                versions[p.get("path")] = p.get("bytes")
            continue
        key = p.get("message_id")
        if not key:
            continue
        text = str(p.get("text") or "").strip()
        route = (p.get("sender"), tuple(sorted(p.get("recipients") or [])))
        issues = []
        if not re.search(r"\w", text):
            issues.append("No words delivered")
        else:
            words = re.findall(r"\w+", text.casefold())
            normalized = " ".join(words)
            terms = set(words)
            for previous, tokens in seen[route]:
                if normalized == previous:
                    issues.append("Repeated text")
                    break
                if len(terms) >= 10 and len(terms & tokens) / len(terms | tokens) >= .65:
                    issues.append("Similar recent message")
                    break
            seen[route].append((normalized, terms))
            for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
                if not done.search(sentence):
                    continue
                for path in paths.findall(sentence):
                    if path not in versions:
                        issues.append(f"No earlier shared write for {path}")
                    elif versions[path] == 0:
                        issues.append(f"Empty shared file at send time: {path}")
        if issues:
            flags[key] = list(dict.fromkeys(issues))[:5]
    return flags
