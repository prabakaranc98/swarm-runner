"""Public evidence for a message, the specific shared write and any review of those bytes."""
from collections import Counter, defaultdict


class ChangeAudit:
    def __init__(self):
        self.latest = {}
        self.versions = Counter()
        self.writes = defaultdict(list)
        self.changes = {}
        self.votes = defaultdict(dict)

    def message(self, key, data):
        change = data.get("change")
        if not change or len(data["recipients"]) != 1:
            return
        peer = data["recipients"][0]
        if change["kind"] == "request":
            self.changes[key] = dict(path=change["path"], base=change["base"], version=change["version"],
                                     owner=peer, sender=data["sender"], decision=None)
        elif change["kind"] == "decision":
            original = self.changes.get(change["request"])
            if original and original["sender"] == peer and original["owner"] == data["sender"]:
                original.update(decision=change["decision"], response=key)

    def review(self, data):
        result = data.get("result") or {}
        if (data.get("ok") and data.get("tool") == "peer_check" and result.get("write_id")
                and result.get("verdict") in ("approve", "changes")
                and data.get("agent_id") != result.get("author")):
            self.votes[result["write_id"]][data["agent_id"]] = result["verdict"]

    def write(self, seq, data, cited_keys):
        path, identity = data.get("path"), data.get("write_id")
        if not path:
            return
        previous = self.latest.get(path, {})
        self.versions[path] += 1
        self.latest[path] = {"write_id": identity, "sha256": data.get("sha256")}
        if not identity:
            # Older renders can break a chain without identifying the new bytes.
            return
        for key in set(cited_keys):
            changed = None
            if previous.get("sha256") and data.get("sha256"):
                changed = previous["sha256"] != data["sha256"]
            self.writes[key].append(dict(path=path, write_id=identity, version=self.versions[path],
                                         previous=previous.get("write_id"), changed=changed, trace=seq,
                                         author=data["agent_id"], turn=data["turn_id"]))

    def attach(self, key, route):
        links = self.writes.get(key, [])
        change = self.changes.get(key)
        if change:
            state = change["decision"] or "open"
            if self.latest.get(change["path"], {}).get("write_id") != change["base"]:
                state = "superseded"
            for item in links:
                if (item["path"] == change["path"] and item["previous"] == change["base"]
                        and item["author"] == change["owner"]):
                    state = {True: "revised", False: "unchanged", None: "unverified"}[item["changed"]]
                    break
            route["change"] = {**change, "state": state}
        if links:
            route["write_count"] = len(links)
            route["writes"] = []
            for item in links[-6:]:
                votes = Counter(self.votes[item["write_id"]].values())
                route["writes"].append({**item, "latest": self.latest[item["path"]].get("write_id") == item["write_id"],
                                        "approvals": votes["approve"], "objections": votes["changes"]})
