"""Operator replay of recorded evidence. No private parameters, scores or messages leave this module."""
from collections import Counter, defaultdict

from swarm_lab.harness.project import compact


class Exploration:
    def __init__(self, rule, paths):
        self.rule = rule if getattr(rule, "trial_projection", None) else None
        self.paths = set(paths)
        self.rounds = defaultdict(Counter)
        self.agents = defaultdict(Counter)
        self.first = {}
        self.recorded_settings = 0
        self.receipts = False
        self.families = set()
        self.testers = defaultdict(set)
        self.reads = {}
        self.writes = {}
        self.omitted = self.sequence = 0

    def observe(self, kind, event):
        self.sequence += 1
        actor = event.get("agent_id") or event.get("sender")
        if not actor:
            return
        step = event.get("round", 0)

        def add(metric):
            self.rounds[step][metric] += 1
            self.agents[actor][metric] += 1

        if kind == "communication":
            add("sent")
        if kind == "file_write" and event.get("scope") == "shared" and event.get("path") in self.paths:
            add("writes")
            peers = {self.reads[actor, ref] for ref in event.get("uses") or []
                     if isinstance(ref, str) and (actor, ref) in self.reads}
            self.writes[event.get("write_id")] = (self.sequence, sorted(peers))
            if peers:
                add("cited_peer_reads")
        if kind != "tool_call" or not event.get("ok"):
            return
        # Dynamic SDK plugins may not be installed in this reader. Replay only
        # the bounded repeat counter recorded by the host, never load user code.
        if not self.rule and (receipt := event.get("team_trial")):
            self.receipts = True
            add("tests")
            if receipt["attempt"] == 1:
                self.recorded_settings += 1
                add("new")
            else:
                add("repeat")
        result = event.get("result")
        if not isinstance(result, dict) or result.get("skipped"):
            return
        tool = event.get("tool")
        peer = result.get("author")
        if (result.get("scope") == "shared" and result.get("path") in self.paths
                and peer and peer != actor and result.get("write_id")):
            if tool == "fs_read" and result.get("read_ref"):
                self.reads[actor, result["read_ref"]] = peer
                add("peer_reads")
            if tool == "peer_check" and result.get("verdict") in ("changes", "approve"):
                add(result["verdict"])
        if not self.rule or tool != self.rule.evidence_tool:
            return
        try:
            params, score = self.rule.trial_projection(result)
            key = compact(params)
            if not isinstance(params, dict) or not params or not isinstance(score, dict) or not score:
                raise ValueError("Missing parameters or metric")
            compact(score)
            family = compact(self.rule.family(params)) if self.rule.family else None
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
            self.omitted += 1
            return
        add("tests")
        if key not in self.first:
            self.first[key] = (actor, step, self.sequence)
            add("new")
        elif actor in self.testers[key]:
            add("own_repeat")
        else:
            add("peer_repeat")
        self.testers[key].add(actor)
        if family is not None and family not in self.families:
            self.families.add(family)
            add("new_family")

    def report(self, files, observation):
        proposals = []
        rule = self.rule
        selected = rule.selected_actor(observation) if rule and rule.selected_actor else None
        versions = {(item["path"],item["write_id"]) for item in
                    (observation.get("contribution_report") or {}).get("items", ())
                    if item.get("state") == "submitted" and item.get("write_id")}
        distinct = set()
        for file in files:
            actor = file["author"]
            if not rule or not rule.proposal or file["path"] != rule.pattern.format(agent=actor):
                continue
            try:
                params, reason = rule.proposal(rule.parse(file["text"]))
                key = compact(params)
            except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
                continue
            distinct.add(key)
            first, step, index = self.first.get(key, (None, None, None))
            published, _ = self.writes.get(file["write_id"], (None, []))
            if index is None or published is None or index >= published:
                first = step = None
            proposals.append(dict(actor=actor, reason=reason, first=first, step=step,
                                  selected=actor == selected and (file["path"],file["write_id"]) in versions,
                                  testers=len(self.testers.get(key, ()))))
        return dict(rounds=[dict(tick=t, **row) for t, row in sorted(self.rounds.items())],
                    agents=dict(self.agents), settings=len(self.first) + self.recorded_settings,
                    receipts=self.receipts, families=len(self.families),
                    family_label=rule.family_label if rule else None, omitted=self.omitted,
                    distinct_submissions=len(distinct), proposals=proposals,
                    outputs=[dict(path=f["path"], author=f["author"], peers=self.writes.get(f["write_id"], (None, []))[1])
                             for f in files])
