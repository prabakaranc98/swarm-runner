"""Prompt visibility and handoff evidence. No claims about comprehension or intent."""
from collections import defaultdict
import json


def communication_audit(db, run_id):
    by_agent = defaultdict(lambda: {"addressed": 0, "prompt_matches": 0, "no_later_prompt": 0,
                                    "handoffs_in": 0, "acknowledged": 0, "handoffs_read": 0, "handoffs_cited": 0})
    # A prefix match is only a proxy for historical runs. Consume at most one copy per occurrence.
    pending = defaultdict(lambda: defaultdict(list))
    last_prompt = {}
    messages = single = 0
    for seq, actor, kind, payload in db.execute(
        "SELECT seq,agent_id,kind,payload_json FROM events WHERE run_id=? AND kind IN ('message','prompt') ORDER BY seq",
        (run_id,),
    ):
        if kind == "prompt":
            last_prompt[actor] = seq
            if not pending.get(actor):
                continue
        data = json.loads(payload)
        if kind == "message":
            recipients = data.get("recipients", [])
            messages += 1
            single += len(recipients) == 1
            prefix = f"{data.get('sender',actor)}: " + str(data.get("text", ""))[:72]
            for person in recipients:
                by_agent[person]["addressed"] += 1
                pending[person][prefix].append(seq)
        elif actor:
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
    transfers = {}
    reads = {}
    for kind, payload in db.execute(
        """SELECT kind,payload_json FROM traces WHERE run_id=? AND
        (kind IN ('handoff','file_write') OR (kind='tool_call' AND json_extract(payload_json,'$.tool') IN ('fs_read','handoff_ack')))
        ORDER BY seq""", (run_id,),
    ):
        p = json.loads(payload)
        who = p.get("agent_id")
        if kind == "handoff" and p.get("to_agent"):
            who = p["to_agent"]
            by_agent[who]["handoffs_in"] += 1
            key = p.get("handoff_id")
            if key:
                transfers[who, key] = {"read": False, "cited": False, "acknowledged": False}
        if kind == "tool_call" and p.get("ok"):
            result = p.get("result") or {}
            key = result.get("handoff_id")
            if (who, key) in transfers:
                if p.get("tool") == "handoff_ack":
                    transfers[who, key]["acknowledged"] = True
                    continue
                transfers[who, key]["read"] = True
                if result.get("read_ref"):
                    reads[who, result["read_ref"]] = key
        if kind == "file_write" and p.get("scope") == "shared":
            for ref in p.get("uses") or []:
                if not isinstance(ref, str):
                    continue
                key = reads.get((who, ref), ref)
                if (who, key) in transfers:
                    transfers[who, key]["cited"] = True
    for (actor, _), facts in transfers.items():
        by_agent[actor]["acknowledged"] += int(facts["acknowledged"])
        by_agent[actor]["handoffs_read"] += int(facts["read"])
        by_agent[actor]["handoffs_cited"] += int(facts["cited"])
    totals = {key: sum(row[key] for row in by_agent.values()) for key in
              ("addressed", "prompt_matches", "no_later_prompt", "handoffs_in", "acknowledged", "handoffs_read", "handoffs_cited")}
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
    return {"messages": [{"id": m.id, "from": m.sender, "step": m.round, "text": m.text}
                         for m in records[:3] if agent_id in m.recipients],
            "older_offset": offset + 3 if len(records) > 3 else None}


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
    return {"handoff_id": key, "to_agent": item["from_agent"], "path": item["path"],
            "status": status, "note": note.strip()}


def handoff_notices(db, run_id, agent):
    rows = db.execute("""
      SELECT json_extract(h.payload_json,'$.handoff_id') id,
       json_extract(h.payload_json,'$.from_agent') sender,
       json_extract(h.payload_json,'$.to_agent') recipient,
       json_extract(h.payload_json,'$.path') path,
       (SELECT json_extract(a.payload_json,'$.result.status') || ' ' || json_extract(a.payload_json,'$.result.note')
        FROM traces a WHERE a.run_id=h.run_id AND a.kind='tool_call'
         AND json_extract(a.payload_json,'$.tool')='handoff_ack' AND json_extract(a.payload_json,'$.ok')=1
         AND json_extract(a.payload_json,'$.agent_id')=json_extract(h.payload_json,'$.to_agent')
         AND json_extract(a.payload_json,'$.result.handoff_id')=json_extract(h.payload_json,'$.handoff_id')
        ORDER BY a.seq DESC LIMIT 1) answer
      FROM traces h WHERE h.run_id=? AND h.kind='handoff' AND json_extract(h.payload_json,'$.path') IS NOT NULL
       AND ? IN (json_extract(h.payload_json,'$.from_agent'),json_extract(h.payload_json,'$.to_agent'))
      ORDER BY h.seq DESC LIMIT 4""", (run_id, agent))
    return [f"{sender} → {recipient} {path} ({key}): {answer or 'awaiting handoff_ack'}"
            for key, sender, recipient, path, answer in rows if key]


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
