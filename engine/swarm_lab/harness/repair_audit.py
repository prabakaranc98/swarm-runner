"""Project recorded assignments and observed tool effects without replaying text."""
from collections import Counter


class RepairAudit:
    def __init__(self):
        self.cycles = {}

    def event(self, kind, actor, data):
        tick = data.get("round")
        if kind == "round_started" and (start := data.get("repair_cycle")):
            files = {t["path"]: dict(path=t["path"], before=t, after=None,
                                     turns={}, writes=[], checks=[], blocked=start["blocked"].get(t["path"]))
                     for t in start["before"]}
            self.cycles[tick] = dict(round=tick, index=start["index"], files=files, status="in progress")
        if not (cycle := self.cycles.get(tick)):
            return
        files = cycle["files"]
        if kind == "agent_turn" and data.get("review_stage") in ("correct", "recheck"):
            for target in data.get("targets", []):
                if item := files.get(target["path"]):
                    item["turns"][actor] = dict(agent=actor, role=data["review_stage"],
                                                 stage=data["stage"], outcome=data.get("outcome"))
        if kind == "round_ended" and (end := data.get("repair_result")):
            cycle["status"] = "finished"
            for target in end["after"]:
                if item := files.get(target["path"]):
                    item["after"] = target
                    item["blocked"] = end["blocked"].get(target["path"], item["blocked"])

    def trace(self, seq, kind, data):
        if not (cycle := self.cycles.get(data.get("round"))):
            return
        actor = data.get("agent_id")
        if kind == "file_write" and data.get("scope") == "shared":
            if item := cycle["files"].get(data.get("path")):
                item["writes"].append(dict(seq=seq, agent=actor, write_id=data.get("write_id")))
        elif kind == "tool_call" and data.get("tool") == "peer_check" and data.get("ok"):
            result = data.get("result")
            if isinstance(result, dict) and (item := cycle["files"].get(result.get("path"))):
                item["checks"].append(dict(seq=seq, agent=actor, write_id=result.get("write_id"),
                                           verdict=result.get("verdict"), version=result.get("version")))

    def report(self, closed):
        counts = Counter()
        cycles = []
        for cycle in self.cycles.values():
            status = cycle["status"]
            if closed and status == "in progress":
                status = "interrupted"
            rows = []
            for item in cycle["files"].values():
                before, after = item["before"], item["after"]
                target = before["state"] != "approved"
                counts["repair_targets"] += target
                counts["blocked_targets"] += bool(item["blocked"])
                if after:
                    counts["resolved_targets"] += target and after["state"] == "approved"
                    counts["approved_regressions"] += not target and after["state"] != "approved"
                for write in item["writes"]:
                    counts["repair_writes"] += 1
                    counts["rechecked_revisions"] += any(
                        write["write_id"] and check["write_id"] == write["write_id"]
                        and check["seq"] > write["seq"] and check["agent"] and write["agent"]
                        and check["agent"] != write["agent"] and check["verdict"] in ("changes", "approve")
                        for check in item["checks"])
                rows.append({**item, "turns": list(item["turns"].values())})
            cycles.append({**cycle, "status": status, "files": rows})
        metrics = {key: counts[key] for key in ("repair_targets", "blocked_targets", "resolved_targets",
                                                 "approved_regressions", "repair_writes", "rechecked_revisions")}
        metrics["repair_cycles"] = len(cycles)
        return cycles, metrics
