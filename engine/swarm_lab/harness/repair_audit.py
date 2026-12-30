"""Project recorded assignments and observed tool effects without replaying text."""
from collections import Counter


class RepairAudit:
    def __init__(self):
        self.cycles = {}
        self.read_counts = Counter()
        self.last_action = {}
        self.attempts = Counter()

    def event(self, kind, actor, data):
        tick = data.get("round")
        if kind == "round_started" and (start := data.get("repair_cycle")):
            files = {t["path"]: dict(path=t["path"], before=t, after=None,
                                     turns={}, writes=[], checks=[], blocked=start["blocked"].get(t["path"]))
                     for t in start["before"]}
            self.cycles[tick] = dict(round=tick, index=start["index"], files=files, status="in progress",
                                     panel_size=start.get("panel_size", 0), source=start.get("source"))
        if not (cycle := self.cycles.get(tick)):
            return
        files = cycle["files"]
        if kind == "action" and isinstance(data.get("tried"), dict):
            self.last_action[tick, actor] = data["tried"].get("action")
        if kind == "agent_turn" and data.get("review_stage") in ("correct", "recheck", "panel"):
            for target in data.get("targets", []):
                if item := files.get(target["path"]):
                    turn = item["turns"].setdefault(actor, dict(agent=actor, role=data["review_stage"]))
                    turn.update(stage=data["stage"], outcome=data.get("outcome"),
                                reserve=bool(data.get("reserve_review")))
        if kind == "prompt" and "shared_pages" in data:
            for row in data.get("review_progress", ()):
                turn = files.get(row["path"], {}).get("turns", {}).get(actor)
                if turn and turn["role"] == "recheck":
                    turn["progress"] = row["state"]
                    turn["decision_prompts"] = turn.get("decision_prompts", 0) + int(row["state"] == "decide")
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
        if kind == "tool_call":
            if data.get("tool") == "fs_read" and data.get("ok"):
                self.read_counts[data["round"], actor] += 1
            if (data.get("tool") == "fs_write" and data.get("scope") == "shared"
                    and isinstance(args := data.get("args"), dict) and isinstance(args.get("path"), str)):
                self.attempts[data["round"], actor, args["path"]] += 1
        if kind == "file_write" and data.get("scope") == "shared":
            if item := cycle["files"].get(data.get("path")):
                item["writes"].append(dict(seq=seq, agent=actor, write_id=data.get("write_id")))
        elif kind == "tool_call" and data.get("tool") == "peer_check" and data.get("ok"):
            result = data.get("result")
            if isinstance(result, dict) and (item := cycle["files"].get(result.get("path"))):
                if panel := result.get("panel"):
                    item.setdefault("panel_votes", []).append(dict(
                        seq=seq, agent=actor, write_id=result.get("write_id"), version=result.get("version"),
                        verdict=result.get("verdict"), quote_chars=len(panel["quote"]), read_ref=panel["read_ref"],
                        review_seqs=panel["review_seqs"], members=panel["members"]))
                    return
                item["checks"].append(dict(seq=seq, agent=actor, write_id=result.get("write_id"),
                                           verdict=result.get("verdict"), version=result.get("version")))

    def report(self, closed):
        counts = Counter()
        cycles = []
        previous = {}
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
                for turn in item["turns"].values():
                    if turn["role"] == "correct":
                        actor, path, tick = turn["agent"], item["path"], cycle["round"]
                        submitted = any(w["agent"] == actor and w["write_id"] for w in item["writes"])
                        missing = before["state"] == "missing"
                        reassigned = missing and path in previous and previous[path] != actor
                        turn.update(submitted=submitted, turn_reads=self.read_counts[tick,actor],
                                    write_attempts=self.attempts[tick,actor,path],
                                    passed=self.last_action.get((tick,actor)) == "pass")
                        counts["correction_assignments"] += 1
                        counts["correction_submissions"] += submitted
                        counts["unsubmitted_corrections"] += status == "finished" and not submitted
                        if reassigned:
                            turn["previous_writer"] = previous[path]
                            counts["reassigned_drafts"] += 1
                            counts["reassigned_submissions"] += submitted
                        if missing:
                            previous[path] = actor
                    if turn["role"] != "recheck":
                        continue
                    checked = any(c["agent"] == turn["agent"] for c in item["checks"])
                    turn["checked"] = checked
                    counts["assigned_rechecks"] += 1
                    counts["submitted_rechecks"] += checked
                    counts["reserve_rechecks"] += turn.get("reserve", False)
                    counts["reserve_submissions"] += turn.get("reserve", False) and checked
                    counts["ready_without_verdict"] += bool(status == "finished" and not checked
                                                              and turn.get("progress") == "decide")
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
                if any(turn["role"] == "panel" for turn in item["turns"].values()):
                    votes = item.get("panel_votes", [])
                    outcome = (after or {}).get("panel_state")
                    if after and not outcome and votes:
                        # Older events lack panel_state. Never infer a dismissal from turnout alone.
                        roster = {t["agent"] for t in item["turns"].values() if t["role"] == "panel"}
                        if any(v["verdict"] == "changes" for v in votes):
                            outcome = "upheld"
                        elif (after["state"] == "approved" and len(votes) == len(roster) == cycle["panel_size"]
                              and {v["agent"] for v in votes} == roster
                              and all(v["verdict"] == "approve" and set(v["members"]) == roster
                                      and v["version"] == after["version"] for v in votes)):
                            outcome = "dismissed"
                    item["panel_state"] = outcome if after and outcome else "incomplete"
                    counts["panels"] += 1
                    counts["panels_" + item["panel_state"]] += 1
                    counts["panel_votes"] += len(votes)
                rows.append({**item, "turns": list(item["turns"].values())})
            cycles.append({**cycle, "status": status, "files": rows})
        metrics = {key: counts[key] for key in ("repair_targets", "blocked_targets", "resolved_targets",
                                                 "approved_regressions", "repair_writes", "rechecked_revisions",
                                                 "correction_assignments", "correction_submissions", "unsubmitted_corrections",
                                                 "reassigned_drafts", "reassigned_submissions",
                                                 "assigned_rechecks", "submitted_rechecks", "reserve_rechecks",
                                                 "reserve_submissions", "ready_without_verdict",
                                                 "panels", "panels_dismissed", "panels_upheld",
                                                 "panels_incomplete", "panel_votes")}
        metrics["repair_cycles"] = len(cycles)
        return cycles, metrics
