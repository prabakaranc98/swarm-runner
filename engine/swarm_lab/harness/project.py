"""Run-local projections for synchronized work. No extra turns or model calls."""
from collections import OrderedDict, deque
import json

from swarm_lab.harness.evidence import EvidenceSnapshot, trial_rule_for
from swarm_lab.harness.personal_plan import current_write
from swarm_lab.harness.topologies import neighbors_for_agent


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Trials:
    """Repeat counts within a bounded window. The plugin owns equivalence and disclosure."""

    def __init__(self, rule, capacity=1024, *, mode=None):
        self.mode = mode
        self.pending = {}
        self.frozen = None
        self.tick = 0
        self.rule = rule
        self.capacity = capacity
        self.records = OrderedDict()
        self.count = self.repeats = self.cross_agent = self.omitted = self.evictions = 0

    def observe(self, actor, tool, outcome):
        if tool != self.rule.evidence_tool or not outcome.get("ok"):
            return
        result = outcome.get("result")
        if not isinstance(result, dict) or result.get("skipped"):
            return
        try:
            params, metric = self.rule.trial_projection(result)
            key, score = compact(params), compact(metric)
            if (not isinstance(params, dict) or not params or not isinstance(metric, dict) or not metric
                    or len(key) + len(score) > 240):
                raise ValueError("Invalid public trial")
        except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
            self.omitted += 1
            return
        if self.mode:
            # The global duplicate counter is operator-only for delayed views.
            # Keep one independent row per author even for identical parameters.
            self.pending[actor] = {"params": json.loads(key), "metric": json.loads(score)}
        self.count += 1
        previous = self.records.pop(key, None)
        if previous:
            self.repeats += 1
            self.cross_agent += int(previous[0] != actor)
        self.records[key] = (actor, score, previous[2] + 1 if previous else 1)
        if len(self.records) > self.capacity:
            self.records.popitem(last=False)
            self.evictions += 1
        return {"attempt": self.records[key][2], "previous_actor": previous[0] if previous else None}

    def begin_round(self, config, roster, tick):
        if not self.mode:
            return
        if tick != self.tick + 1:
            raise ValueError("Trial snapshots require consecutive round boundaries")
        audience = self.mode
        if audience == "neighbors":
            if config.topology in {"fully_connected", "broadcast_board"}:
                audience = "team"
            else:
                # Use the graph at publication, including for rotating pairs.
                audience = {source: neighbors_for_agent(config, self.tick, source) for source in self.pending}
        self.frozen = EvidenceSnapshot(roster, self.pending, audience=audience)
        self.offsets = {who: index + tick - 1 for index, who in enumerate(roster)}
        self.tick = tick
        self.pending.clear()

    def render(self, actor):
        if not self.mode:
            return self.notice(), ()
        if self.frozen is None:
            return "", ()
        # Apply the audience before fitting. Hidden rows cannot displace visible ones.
        lines = [f"Measurements from round {self.tick - 1}. Latest per visible author."]
        included = []
        for author, data in self.frozen.iter_rows(actor, offset=self.offsets[actor]):
            line = f"{author} {compact(data)}"
            if len("\n".join([*lines, line])) > 620:
                break
            lines.append(line)
            included.append((author, line))
        return ("\n".join(lines) if included else ""), tuple(included)

    def stats(self):
        return dict(measured=self.count, repeated=self.repeats, repeated_after_peer=self.cross_agent,
                    retained=len(self.records), evictions=self.evictions, omitted=self.omitted)

    def notice(self):
        lines = ["Team trials (parameters, last score, count). Replicate deliberately or explore a gap."]
        for key in reversed(self.records):
            who, score, count = self.records[key]
            entry = f"{who} {key} {score} x{count}"
            if len(lines) >= 6 or sum(map(len, lines)) + len(entry) > 620:
                break
            lines.append(entry)
        return "\n".join(lines)


def recent_updates(messages, actor):
    """Bound the scan and preserve sender diversity. Never promote a suggestion into a task."""
    latest, earlier = {}, {}
    for m in reversed(messages[-96:]):
        if actor not in m.recipients or m.sender == actor:
            continue
        if m.sender not in latest:
            latest[m.sender] = m
        else:
            earlier[m.sender] = m
    return tuple((m.id, compact(dict(ref="msg-"+m.id, sender=m.sender, step=m.round, text=m.text)))
                 for m in (*latest.values(), *earlier.values()))[:20]


def match_readers(eligible):
    """Assign at most one path per reader. Reroute existing matches to cover scarce paths."""
    assigned = {}
    for path in eligible:
        queue, parent, visited = deque([path]), {}, {path}
        while queue:
            target = queue.popleft()
            for reader in eligible[target]:
                if reader not in assigned:
                    assigned[reader] = target
                    while target != path:
                        reader, target = parent[target]
                        assigned[reader] = target
                    queue.clear()
                    break
                displaced = assigned[reader]
                if displaced not in visited:
                    visited.add(displaced)
                    parent[displaced] = reader, target
                    queue.append(displaced)
    return assigned


class Project:
    def __init__(self, config, plugin, roster):
        self.policy = config.context_policy
        rule = getattr(plugin, "contribution_rule", None)
        self.trials = (Trials(trial_rule_for(plugin), mode=self.policy.trial_snapshot)
                       if self.policy.share_trials or self.policy.trial_snapshot else None)
        self.paths = dict.fromkeys(plugin.observation.artifact_names)
        if rule:
            self.paths.update(dict.fromkeys(rule.pattern.format(agent=who) for who in roster))
        self.assignments = {}
        self.reviewable = 0
        if self.policy.final_check:
            from swarm_lab.harness.final_check import FinalChecks
            self.final = FinalChecks()
        self.seen = {}

    def observed(self, actor, pages):
        if self.policy.project_board or self.policy.peer_critique:
            shown = self.seen.setdefault(actor, {})
            for page in pages:
                if page["path"] in self.paths:
                    shown[page["path"]] = page["write_id"]

    def assign(self, config, shared, speakers, grants):
        tick = config.work_rounds - 1
        readers = [who for who in speakers if "fs_read" in grants[who]]
        dense = config.topology in {"fully_connected", "broadcast_board"}
        outgoing = {} if dense else {r: set(neighbors_for_agent(config, tick, r)) for r in readers}
        drafts, eligible = {}, {}
        for path in self.paths:
            row = shared.last_write(path)
            owner = row.get("agent_id")
            if (owner not in grants or not row.get("write_id") or "fs_write" not in grants[owner]
                    or current_write(shared, path) != row["write_id"]):
                continue
            replies = set() if dense else set(neighbors_for_agent(config, tick + 1, owner))
            drafts[path] = dict(path=path, author=owner, write_id=row["write_id"])
            eligible[path] = [r for r in readers if r != owner and
                              (dense or (owner in outgoing[r] and r in replies))]
        self.reviewable = len(drafts)
        self.assignments = {r: drafts[p] for r, p in match_readers(eligible).items()}

    def stats(self):
        return {**({"trials": self.trials.stats()} if self.trials else {}),
                **({"reviewable": self.reviewable, "assigned": len(self.assignments)}
                   if self.policy.peer_critique else {})}

    def notices(self, space, actor, grants, ledger, final, *, trial_rows=None):
        texts = {}
        opened = self.seen.get(actor, {})
        if (job := self.assignments.get(actor)) and "fs_read" in grants:
            path, author = job["path"], job["author"]
            current = current_write(space.shared, path)
            if current and current == job["write_id"] and not final:
                pending = space.changes and space.changes.requested.get(actor, {}).get(path) == current
                if pending:
                    texts["critique"] = (f"You requested a correction to {compact(path)}. The draft is unchanged. "
                                         "Do other useful work or pass while the author responds.")
                else:
                    source = ("You saw a page of this version. Use that evidence or read missing pages."
                              if opened.get(path) == current else "Use fs_read in shared scope.")
                    texts["critique"] = (
                        f"Independent check of {compact(path)} by {author}. {source} "
                        "Test it against the goal. If a concrete issue warrants revision, say to the author "
                        "with change_path and evidence this round. You may disagree or pass.")
            elif current and current != job["write_id"] and opened.get(path) != current:
                deadline = "Formal requests are closed." if final else "There is still time to alert the author."
                texts["recheck"] = (f"Shared {compact(path)} changed. Reopen with fs_read and test the revision. "
                                    f"Report any unresolved issue. {deadline}")
        if self.policy.project_board and space.work_board is not None and "work_list" in grants:
            texts["tasks"] = space.work_board.summary(space.shared, can_update="work_update" in grants)
        if self.trials and self.trials.rule.evidence_tool in grants:
            notice, rows = self.trials.render(actor)
            if notice:
                texts["trials"] = notice
                if trial_rows is not None:
                    trial_rows.extend(rows)
        if self.policy.project_board and grants.intersection({"fs_read", "fs_list"}):
            latest = {row["path"]: row for row in ledger if row["path"] in self.paths}
            rows = sorted(latest.values(), key=lambda row: -row.get("round", 0))
            lines = [f"Shared targets with writes {len(latest)}/{len(self.paths)}. "
                     f"Open claims {len(space.claims)}. Use prior checks where valid. Avoid polling. "
                     "Act on new evidence or pass when finished."]
            for row in rows[:5]:
                line = f'{compact(row["path"])} by {row["agent_id"]} round {row["round"]}'
                if row.get("write_id") and opened.get(row["path"]) == row["write_id"]:
                    line += " (page already shown)"
                if sum(map(len, lines)) + len(line) <= 460:
                    lines.append(line)
            texts["project"] = "\n".join(lines)
        return texts
