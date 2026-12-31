"""Versioned peer requests. Only the runtime supplies sender, recipient and write identity."""
from __future__ import annotations

import json


class ChangeRequests:
    """Single event-loop state. Keep only actionable requests in the prompt and checkpoint."""

    def __init__(self, checkpoint=None):
        prior = checkpoint or {}
        self.pending = prior.get("pending", {})
        self.reads = prior.get("reads", {})
        self.direct = prior.get("direct", {})
        self.requested = prior.get("requested", {})

    def checkpoint(self):
        return {"pending": self.pending, "reads": self.reads, "direct": self.direct, "requested": self.requested}

    def remember(self, key, actor, target, text):
        # Ordinary direct messages only. Keep the newest per sender, never a broadcast.
        latest = self.direct.setdefault(target, {})
        latest.pop(actor, None)
        latest[actor] = {"ref": "msg-" + key, "from": actor, "text": text}
        if len(latest) > 8:
            del latest[next(iter(latest))]

    def context(self, actor):
        latest = self.direct.get(actor, {})
        return tuple((row["ref"][4:], json.dumps(row, ensure_ascii=False))
                     for row in reversed(list(latest.values())))

    def observed(self, actor, pages):
        # These receipts come from fitted fs_read results followed by a model response.
        for page in pages:
            reads = self.reads.setdefault(actor, {})
            reads[page["path"]] = page["write_id"]
            if len(reads) > 64:
                del reads[next(iter(reads))]

    def _current(self, actor, shared):
        items = self.pending.get(actor, {})
        for key, item in list(items.items()):
            if shared.last_write(item["path"]).get("write_id") != item["base"]:
                del items[key]
        return items

    def prepare(self, shared, actor, target, action, uses):
        path = action.get("change_path")
        if path is not None:
            base = self.reads.get(actor, {}).get(path)
            if not base:
                raise ValueError("Read a page of the shared path and wait for the result before requesting a change.")
            _, version = shared.read_version(path)
            if version.get("write_id") != base:
                raise ValueError("The draft changed. Read it again before sending a new request.")
            if shared.last_author(path) != target:
                raise ValueError("Address a change to the current shared file author.")
            items = self._current(target, shared)
            if self.requested.get(actor, {}).get(path) == base:
                raise ValueError("You already requested a change on this version. Wait for a revision.")
            if len(items) >= 24:
                raise ValueError("Too many outstanding requests for this author. Send an ordinary message.")
            return {"kind": "request", "path": path, "base": base, "version": shared.version(path)}
        refs = [ref[4:] for ref in uses if ref.startswith("msg-")]
        items = self._current(actor, shared)
        item = items.get(refs[0]) if len(refs) == 1 else None
        if not item or item["sender"] != target:
            raise ValueError("Reply to the requester with exactly one displayed open msg- reference in uses.")
        _, version = shared.read_version(item["path"])
        if version.get("write_id") != item["base"]:
            raise ValueError("The shared file changed. Inspect it before responding.")
        if item["status"] == action["decision"]:
            raise ValueError("Decision already sent. Take the next action or pass.")
        return {"kind": "decision", "request": refs[0], "decision": action["decision"]}

    def delivered(self, key, actor, target, text, change):
        if change["kind"] == "request":
            self.direct.get(target, {}).pop(actor, None)
            self.requested.setdefault(actor, {})[change["path"]] = change["base"]
            self.pending.setdefault(target, {})[key] = {
                **change, "sender": actor, "text": text, "status": "open",
            }
        else:
            items = self.pending[actor]
            if change["decision"] == "accepted":
                items[change["request"]]["status"] = "accepted"
            else:
                items.pop(change["request"], None)

    def response_batches(self, speakers, shared):
        """Use the existing last turn once per actor. No new authority or fan-out."""
        owners, others = [], []
        for actor in speakers:
            current = self._current(actor, shared)
            # Check once at the barrier for deletion or edits outside the ledger.
            for key, item in list(current.items()):
                try:
                    _, version = shared.read_version(item["path"])
                except (ValueError, OSError):
                    version = {}
                if version.get("write_id") != item["base"]:
                    del current[key]
            (owners if current else others).append(actor)
        return owners, others

    def has_pending(self, shared):
        return any(self._current(actor, shared) for actor in self.pending)

    def reminders(self, actor, shared):
        items = self._current(actor, shared)
        # Rotate after exposure so a busy writer can see all outstanding requests.
        return tuple((key, json.dumps({"ref": f"msg-{key}", "from": item["sender"],
                      "path": item["path"], "version": item["version"], "state": item["status"],
                      "text": item["text"]}, ensure_ascii=False))
                     for key, item in items.items())

    def rotate(self, actor, keys):
        items = self.pending.get(actor, {})
        for key in keys:
            if key in items:
                items[key] = items.pop(key)
