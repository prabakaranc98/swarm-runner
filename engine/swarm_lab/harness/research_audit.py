"""Trace exact URL overlap and explicit credit across versioned private transfers.

Keep URLs and file contents out of reports. A match does not establish that the
recipient trusted a source, understood a passage or verified a claim.
"""
from collections import defaultdict
from hashlib import sha256
import json
import re


def source_for(tool, receipt):
    """Current sessions journal the host declaration. Older traces predate this field."""
    if "research_source" in receipt:
        return receipt["research_source"]
    return {"web_search": "web", "firecrawl_search": "firecrawl"}.get(tool)


def links(body):
    """Extract literal HTTP links, handling balanced Markdown emphasis and URL parentheses."""
    found = set()
    for match in re.finditer(r"""https?://[^\s<>"'\[\]\\`]+""", body):
        token = match[0].rstrip(".,;:")
        for wrapper in ("**", "__", "*", "_"):
            if token.endswith(wrapper) and body[max(0, match.start()-len(wrapper)):match.start()] == wrapper:
                token = token[:-len(wrapper)]
                break
        while token.endswith(")") and token.count(")") > token.count("("):
            token = token[:-1]
        found.add(token)
    return found


class ResearchAudit:
    def __init__(self):
        self.bodies = {}
        self.results = defaultdict(set)
        self.snapshots = {}
        self.sources = {}
        self.visible = {}
        self.prompts = {}
        self.drafts = {}
        self.transfers = {}
        self.current = {}
        self.failed = self.lookups = self.with_hits = 0
        self.seen = False

    def prompt(self, actor, payload, seq):
        self.prompts[actor, payload.get("turn_id")] = seq
        # Capture just the URL set from the fitted copy. A truncated trace excerpt
        # or a matching URL elsewhere in the prompt is insufficient.
        for msg in payload.get("messages", ()):
            if msg.get("role") != "user" or '"handoff_id"' not in msg.get("content", ""):
                continue
            for line in msg["content"].split("\n"):
                if '"handoff_id"' not in line or not line.startswith("{"):
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                result = data.get("result")
                if data.get("tool") != "fs_read" or not data.get("ok") or not isinstance(result, dict):
                    continue
                ref = result.get("read_ref")
                if (ref and ref in payload.get("input_refs", ()) and result.get("scope") == "private"
                        and isinstance(result.get("content"), str)):
                    key = actor, result.get("write_id"), result.get("sha256"), result.get("handoff_id"), ref
                    self.visible.setdefault(key, (seq, links(result["content"])))

    def reply(self, actor, payload):
        # The trace truncates args.content. Only use a complete, matching normalized action.
        if not actor or not payload.get("turn_id") or payload.get("parse") != "actions":
            return
        try:
            value = json.loads(payload["text"])
        except (ValueError, TypeError, KeyError):
            return
        if not isinstance(value, dict) or not isinstance(value.get("actions"), list):
            return
        for i, action in enumerate(value["actions"], 1):
            if not isinstance(action, dict) or action.get("tool") != "fs_write":
                continue
            args = action.get("args")
            body = args.get("content") if isinstance(args, dict) else None
            if isinstance(body, str):
                key = actor, f"{payload['turn_id']}.{i}"
                self.bodies[key] = sha256(body.encode()).hexdigest(), links(body)

    def trace(self, kind, p):
        actor, tool = p.get("agent_id"), p.get("tool")
        if kind == "tool_call":
            self.seen = True
            result = p.get("result") or {}
            if not isinstance(result, dict) or not actor:
                return
            if source := source_for(tool, p):
                self.lookups += 1
                if not p.get("ok"):
                    self.failed += 1
                    return
                urls = {hit["url"] for hit in result.get("hits") or [] if isinstance(hit, dict)
                        and result.get("source") == source
                        and isinstance(hit.get("url"), str) and hit["url"].startswith(("https://", "http://"))}
                self.with_hits += bool(urls)
                self.results[actor].update(urls)
                saved = result.get("snapshot") or {}
                if urls and saved.get("write_id") and saved.get("sha256"):
                    key = actor, saved["write_id"], saved["sha256"]
                    self.snapshots[key] = False
                    self.sources[key] = urls
            elif tool == "fs_read" and p.get("ok") and result.get("scope") == "private":
                key = actor, result.get("write_id"), result.get("sha256")
                if key in self.snapshots:
                    self.snapshots[key] = True
                transfer_id = result.get("handoff_id")
                t = self.transfers.get(transfer_id)
                if t and t["copy"] == key and result.get("read_ref") == p.get("action_id") and p.get("action_id"):
                    ref = p["action_id"]
                    seen = self.visible.get((*key, transfer_id, ref))
                    t["reads"][ref] = (seen[0], seen[1] & t["urls"]) if seen else (None, set())
            return
        if kind == "handoff":
            sender, recipient = p.get("from_agent"), p.get("to_agent")
            source = sender, p.get("source_write_id"), p.get("sha256")
            copy = recipient, p.get("recipient_write_id"), p.get("sha256")
            if (sender != recipient and all(copy) and p.get("handoff_id") and self.sources.get(source)):
                self.transfers[p["handoff_id"]] = dict(
                    copy=copy, reads={}, urls=self.sources[source], sender=sender)
            return
        if kind != "file_write" or not actor:
            return
        digest, write = p.get("sha256"), p.get("write_id")
        if p.get("scope") == "shared":
            self.current.pop(p.get("path"), None)
        if not digest or not write:
            return
        if tool == "fs_write":
            recorded, urls = self.bodies.get((actor, p.get("action_id")), (None, set()))
            if digest != recorded:
                return
            self.sources[actor, write, digest] = urls & self.results.get(actor, set())
            refs = {ref for ref in p.get("uses") or [] if isinstance(ref, str)}
            evidence = {}
            prompt_seq = self.prompts.get((actor, p.get("turn_id")))
            for key, transfer in self.transfers.items():
                if actor != transfer["copy"][0]:
                    continue
                for ref, (shown_seq, shown) in transfer["reads"].items():
                    if not prompt_seq or not shown_seq or shown_seq > prompt_seq:
                        continue
                    if overlap := urls & shown:
                        previous, credit = evidence.get(key, (set(), False))
                        evidence[key] = (previous | overlap, credit or ref in refs or key in refs)
            self.drafts[actor, write, digest] = evidence
        elif tool == "publish":
            source = actor, p.get("source_write_id"), digest
            if source in self.sources:
                self.sources[actor, write, digest] = self.sources[source]
            refs = {ref for ref in p.get("uses") or [] if isinstance(ref, str)}
            evidence = {key: (overlap, credit or key in refs or bool(refs.intersection(self.transfers[key]["reads"])))
                        for key, (overlap, credit) in self.drafts.get(source, {}).items()}
            self.drafts[actor, write, digest] = evidence
        else:
            return
        if p.get("scope") == "shared" and p.get("path") and evidence:
            self.current[p["path"]] = evidence

    def report(self):
        matches = defaultdict(set)
        cited = set()
        for transfers in self.current.values():
            for key, (urls, credited) in transfers.items():
                matches[key].update(urls)
                if credited:
                    cited.add(key)
        metrics = dict(search_calls=self.lookups, search_errors=self.failed, searches_with_hits=self.with_hits,
                       search_snapshots=len(self.snapshots), search_snapshots_read=sum(self.snapshots.values()),
                       research_transfers=len(self.transfers),
                       research_transfers_read=sum(bool(t["reads"]) for t in self.transfers.values()),
                       research_transfers_shown=sum(any(urls for _, urls in t["reads"].values())
                                                    for t in self.transfers.values()),
                       research_senders_shown=len({t["sender"] for t in self.transfers.values()
                                                   if any(urls for _, urls in t["reads"].values())}),
                       research_transfers_overlap=len(matches), research_transfers_credited=len(cited),
                       research_urls_overlap=len(set().union(*matches.values())))
        return metrics if self.seen else dict.fromkeys(metrics)
