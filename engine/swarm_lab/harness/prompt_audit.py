"""Measure fitted prompt costs and conflicts without exporting prompt or file contents."""
from collections import Counter, defaultdict


class PromptAudit:
    def __init__(self):
        self.prompts = {}
        self.models = defaultdict(Counter)
        self.latest = {}
        self.dispatch = {}
        self.totals = Counter()
        self.examples = []
        self.replies = {}
        self.memory = defaultdict(Counter)
        self.plans = defaultdict(Counter)
        self.recalled = defaultdict(set)
        self.stale = defaultdict(set)
        self.notes = defaultdict(set)
        self.written = defaultdict(set)
        self.inputs = {}
        self.transfers = {}
        self.opens = {}
        self.nested = {}
        self.recovered = []
        self.passages = {}
        self.assignments = None
        self.review_shown = set()
        self.review_pages = defaultdict(set)
        self.latest_review_versions = {}
        self.trial_exposures = set()

    def event(self, actor, kind, data):
        if kind == "round_started" and "critique_assignments" in data:
            self.assignments = data["critique_assignments"]
            self.latest_review_versions = {job["path"]: job["write_id"] for job in self.assignments.values()}
        if actor and kind == "memory_summary":
            self.memory[actor]["summaries"] += 1
        turn = data.get("turn_id")
        if not actor or not turn:
            return
        if kind == "prompt":
            if "trial_inputs" in data:
                self.totals["trial_prompts"] += 1
                for source in set(data["trial_inputs"]):
                    self.totals["trial_rows_shown"] += 1
                    if source != actor:
                        self.totals["peer_trial_rows_shown"] += 1
                        self.trial_exposures.add((data.get("round"), source, actor))
            for name, shown in data.get("project_inputs", {}).items():
                self.totals["project_sections"] += 1
                self.totals["project_sections_shown"] += int(shown)
            if self.assignments and (job := self.assignments.get(actor)):
                if data.get("project_inputs", {}).get("critique"):
                    self.review_shown.add(actor)
                for page in data.get("shared_pages", ()):
                    if page.get("path") == job["path"] and page.get("write_id"):
                        self.review_pages[actor].add(page["write_id"])
            if "recalled_pages" in data:
                marks = data["recalled_pages"]
                self.totals["recall_prompts"] += 1
                self.totals["recall_selected"] += data.get("recall_candidates", 0)
                self.totals["recall_shown"] += len(marks)
                self.totals["recall_chars"] += sum(mark["chars"] for mark in marks)
                if marks:
                    self.passages[actor, turn] = {mark["ref"] for mark in marks}
            if plan := data.get("plan_input"):
                if not plan["shown"]:
                    self.plans[actor]["omitted"] += 1
                elif plan["state"] == "stale":
                    self.stale[actor].add(plan["revision"])
                elif plan["state"] == "unverified":
                    self.plans[actor]["unverified_prompts"] += 1
                elif plan["state"] == "current" and plan["source_round"] < data["round"]:
                    self.recalled[actor].add(plan["revision"])
            if "memory_inputs" in data:
                self.memory[actor]["instrumented_prompts"] += 1
                for key in data["memory_inputs"]:
                    self.notes[actor].add(key)
            if data.get("input_refs"):
                self.inputs[actor, turn] = set(data["input_refs"])
            messages = data.get("messages") or []
            sizes = Counter()
            for message in messages:
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    sizes[message.get("role")] += len(message["content"])
            if sizes:
                self.prompts[actor, turn] = (sizes["system"], sum(sizes.values()))
        elif kind == "reply" and (size := self.prompts.pop((actor, turn), None)):
            model = data.get("model") or "unreported"
            row = self.models[model]
            row["replies"] += 1
            row["system_chars"] += size[0]
            row["all_chars"] += size[1]
            row["invalid"] += data.get("parse") == "invalid"
            row["truncated"] += data.get("reason") == "truncated"
            row["empty_truncated"] += data.get("reason") == "truncated" and bool(data.get("provider_text_empty"))
            if data.get("attempt_id"):
                self.replies[actor, turn, data["attempt_id"]] = model

    def trace(self, seq, kind, data):
        actor, turn = data.get("agent_id"), data.get("turn_id")
        if kind == "file_write" and data.get("scope") == "shared" and data.get("path") in self.latest_review_versions:
            self.latest_review_versions[data["path"]] = data.get("write_id")
        if kind == "tool_call" and (trial := data.get("team_trial")):
            self.totals["shared_trials"] += 1
            self.totals["shared_repeats"] += int(trial["attempt"] > 1)
            self.totals["shared_peer_repeats"] += int(trial["previous_actor"] not in (None, actor))
        if kind == "tool_call" and actor and data.get("tool") == "plan_update":
            counters = self.plans[actor]
            result = data.get("result") or {}
            if not data.get("ok"):
                counters["rejected"] += 1
            elif result.get("status") == "retired":
                counters["retired"] += 1
            elif result.get("status") == "current":
                counters["saved"] += 1
                counters["linked"] += bool(result.get("dependency_writes"))
                counters["refreshed"] += bool(result.get("replaced_stale"))
        if kind == "handoff" and data.get("handoff_id") and data.get("recipient_write_id") and data.get("sha256"):
            self.transfers[data.get("to_agent"),data["handoff_id"]] = (seq,data["recipient_write_id"],data["sha256"])
        if kind == "tool_call" and actor and data.get("ok"):
            tool = data.get("tool")
            if shown := self.passages.get((actor, turn)):
                self.totals["checks_with_recall"] += tool == "peer_check"
                refs = data.get("uses") or []
                self.totals["tools_citing_recall"] += any(isinstance(ref, str) and ref in shown for ref in refs)
            result = data.get("result") if isinstance(data.get("result"),dict) else {}
            if tool == "fs_read" and result.get("read_ref"):
                transfer = self.transfers.get((actor,result.get("handoff_id")))
                if transfer and transfer[1:] == (result.get("write_id"),result.get("sha256")):
                    self.opens[actor,result["read_ref"]] = (transfer[0],seq)
            if tool in ("fs_write","publish") and isinstance(data.get("args"),dict):
                refs = data["args"].get("uses")
                version = (result.get("wrote") or {}).get("write_id")
                if isinstance(refs,list) and version and data.get("action_id") and not data.get("uses"):
                    visible = self.inputs.get((actor,turn),set())
                    linked = {ref for ref in refs if isinstance(ref,str) and ref in visible}
                    self.nested[actor,turn,data["action_id"],version] = linked
            if tool in ("memory_read", "memory_write", "inbox_read"):
                self.memory[actor][tool] += 1
                if tool == "memory_write":
                    result = data.get("result") or {}
                    self.memory[actor]["replacements"] += bool(result.get("replaces"))
                    if result.get("memory_ref") and result["memory_ref"] == data.get("action_id"):
                        self.written[actor].add(result["memory_ref"])
        if kind == "file_write" and data.get("scope") == "shared" and data.get("path"):
            self.latest[data["path"]] = (seq, actor)
            # Recover historical evidence separately. Never change recorded trace credit.
            key = (actor,turn,data.get("action_id"),data.get("write_id"))
            if refs := self.nested.pop(key,None):
                self.totals["writes_with_nested_refs"] += 1
                for ref in sorted(refs):
                    if pair := self.opens.get((actor,ref)):
                        self.recovered.append(dict(agent=actor,handoff=pair[0],opened=pair[1],write=seq))
        if kind == "model_attempt" and actor and turn and data.get("attempt_id"):
            key = (actor, turn, data["attempt_id"])
            if data.get("state") == "dispatch" and key in self.replies:
                self.dispatch[actor, turn] = (seq, self.replies[key])
        if kind != "tool_call" or data.get("error_code") not in ("unread_write_version", "unread_review_version"):
            return
        self.totals["version_conflicts"] += 1
        args = data.get("args")
        write = self.latest.get(args.get("path")) if isinstance(args, dict) and isinstance(args.get("path"), str) else None
        call = self.dispatch.get((actor, turn))
        if not call or not write or not write[1]:
            return
        self.totals["linked_conflicts"] += 1
        if write[0] <= call[0] or write[1] == actor:
            return
        self.totals["concurrent_conflicts"] += 1
        self.models[call[1]]["concurrent_conflicts"] += 1
        if len(self.examples) < 12:
            self.examples.append(dict(agent=actor, turn=turn, dispatch=call[0], peer=write[1],
                                      write=write[0], rejected=seq, tool=data.get("tool")))

    def report(self):
        metrics = {k: self.totals[k] for k in ("version_conflicts", "linked_conflicts", "concurrent_conflicts")}
        metrics["writes_with_nested_refs"] = self.totals["writes_with_nested_refs"]
        metrics["nested_handoff_links"] = len(self.recovered)
        if self.totals["project_sections"]:
            for field in ("project_sections", "project_sections_shown"):
                metrics[field] = self.totals[field]
        if self.totals["trial_prompts"]:
            for field in ("trial_prompts", "trial_rows_shown", "peer_trial_rows_shown"):
                metrics[field] = self.totals[field]
            metrics["distinct_peer_trials_shown"] = len(self.trial_exposures)
        if self.totals["shared_trials"]:
            for field in ("shared_trials", "shared_repeats", "shared_peer_repeats"):
                metrics[field] = self.totals[field]
        if self.assignments is not None:
            changed = {actor: self.latest_review_versions[job["path"]] for actor, job in self.assignments.items()
                       if self.latest_review_versions[job["path"]] != job["write_id"]}
            metrics.update(critique_assigned=len(self.assignments), critique_shown=len(self.review_shown),
                           critique_opened=sum(job["write_id"] in self.review_pages[actor]
                                               for actor, job in self.assignments.items()),
                           critique_changed=len(changed),
                           critique_reopened=sum(version in self.review_pages[actor] for actor, version in changed.items()))
        for field in ("recall_prompts", "recall_selected", "recall_shown", "recall_chars",
                      "checks_with_recall", "tools_citing_recall"):
            metrics[field] = self.totals[field] if self.totals["recall_prompts"] else None
        fields = ("replies", "system_chars", "all_chars", "invalid", "truncated", "empty_truncated", "concurrent_conflicts")
        rows = [dict(model=model, **{k: row[k] for k in fields}) for model, row in sorted(self.models.items())]
        fields = ("summaries", "memory_read", "memory_write", "replacements", "inbox_read", "instrumented_prompts")
        memory = [dict(agent=actor, **{k: counts[k] for k in fields},
                       notes_shown=len(self.notes[actor] & self.written[actor]) if counts["instrumented_prompts"] else None)
                  for actor, counts in sorted(self.memory.items())]
        for field in fields:
            metrics[field] = sum(row[field] for row in memory)
        metrics["notes_shown"] = (sum(row["notes_shown"] or 0 for row in memory)
                                  if metrics["instrumented_prompts"] else None)
        fields = ("saved", "linked", "refreshed", "retired", "rejected", "omitted", "unverified_prompts")
        plans = [dict(agent=actor, recalled=len(self.recalled[actor]), stale=len(self.stale[actor]),
                      **{key: counts[key] for key in fields}) for actor, counts in sorted(self.plans.items())]
        for key in (*fields, "recalled", "stale"):
            metrics[f"plans_{key}"] = sum(item[key] for item in plans)
        return metrics, dict(by_model=rows, conflicts=self.examples, memory=memory,
                             plans=plans, recovered=self.recovered[:12])
