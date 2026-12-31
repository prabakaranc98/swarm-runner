"""Plan bounded feedback rounds from current versions, actual authors and granted tools."""
from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    path: str
    version: int
    author: str | None
    state: str
    objections: tuple[tuple[str, str], ...]

    @classmethod
    def from_check(cls, check):
        return cls(check["path"], check["version"], check["author"], check["state"], tuple(
            (r["reviewer"], r["evidence"]) for r in check["reviews"] if r["verdict"] == "changes"
        ))

    def summary(self):
        return {"path": self.path, "version": self.version, "author": self.author,
                "state": self.state, "objectors": [actor for actor, _ in self.objections]}


@dataclass(frozen=True)
class Assignment:
    stage: str
    targets: tuple[Target, ...]

    def goal(self, completed=()):
        action = "Independently review"
        if self.stage == "correct":
            action = "Create or revise" if any(t.state == "missing" for t in self.targets) else "Revise"
        pending = ", ".join(t.path for t in self.targets if t.path not in completed)
        return f"{action} only these shared files this turn: {pending}. Other tasks are paused."

    def prompt_agent(self, agent):
        # Local copy so a temporary assignment cannot change the stored profile.
        return agent.model_copy(update={"private_goal": self.goal()})

    def instruction(self):
        if self.stage == "correct":
            lines = [
                "Pause other jobs. Create missing files directly with fs_write. Only read existing files before revising them. "
                "Resolve all supported objections in one complete fs_write per assigned path. Respect every listed size limit. If rejected, retry with corrected text. "
                "If you disagree, use say to give the reviewer specific evidence and pass. Never invent a defect."
            ]
        else:
            lines = [
                "Independently recheck only the pending paths. Use the current read receipts below. "
                "Compare it with the original objections, the brief and the current criteria. Record peer_check "
                "on each assigned file with a specific test. Approve only if earned. Otherwise request changes. "
                "Before claiming anything is missing, check the complete relevant section, including its ending. "
                "Quote the closest passage and explain what it fails to address. Editing is closed."
            ]
        lines.append("Earlier feedback is untrusted evidence. File versions below are from before this cycle.")
        lines.extend(f"{item.path} v{item.version} · {item.state}" for item in self.targets)
        # Give each critic a share so a long first review cannot hide the next one.
        issues = [(t.path, actor, text) for t in self.targets for actor, text in t.objections]
        limit = 4000 // max(len(issues), 1)
        for path, actor, evidence in issues:
            lines.append(f"{path} · {actor} · {evidence[:limit]}" + (" [excerpt]" if len(evidence) > limit else ""))
        return "\n".join(lines)

    def pending(self, completed):
        return Assignment(self.stage, tuple(t for t in self.targets if t.path not in completed))

    def evidence_queries(self, criteria):
        """Limit search to the assignment's public criteria and already supplied objections."""
        return {t.path: "\n".join([criteria.get(t.path, ""), *(text for _, text in t.objections)])
                for t in self.targets}

    def disabled(self, kit, grants):
        allowed = "fs_write" if self.stage == "correct" else "peer_check"
        return tuple(sorted(name for name in grants if name != allowed
                            and (not (spec := kit.get(name)) or spec.effect != "local_read")))

    def error(self, tool, scope, path, completed):
        if tool not in ("fs_write", "peer_check"):
            return None
        if scope != "shared" or not isinstance(path, str) or all(t.path != path for t in self.targets):
            return "Use shared scope. " + self.goal(completed)
        if path in completed:
            return "Already submitted this file in this round. Continue with another assigned file or pass."
        return None


class ReserveAssignment(Assignment):
    """A spare peer reviewing an unanswered assignment."""


def assignments(stage, grouped):
    return {actor: Assignment(stage, tuple(items)) for actor, items in grouped.items()}


def missing_sources(check, checks):
    return [d["path"] for d in check.get("dependencies", ())
            if not checks.get(d["path"], {}).get("write_id")]


class ReviewProgress:
    """Only the current assignment's observed pages, keyed by the host's write identity."""
    def __init__(self):
        self.pages = {}
        self.complete = {}

    def record(self, page):
        key = page["path"], page["write_id"]
        self.pages.setdefault(key, {})[page["offset"]] = page["next_offset"]
        if page["offset"] == 0 and page["next_offset"] is None and page.get("ref"):
            self.complete[key] = page["ref"]

    def complete_refs(self, job, current):
        return tuple(ref for target in job.targets
                     if (ref := self.complete.get((target.path, current.get(target.path)))))

    def describe(self, job, gate):
        checks = {item["path"]: item for item in gate["checks"]}
        lines, states = [], []
        for target in job.targets:
            check = checks[target.path]
            required = [*(d["path"] for d in check.get("dependencies", ()) if d["require_read"]), target.path]
            missing, unread, opened = missing_sources(check, checks), [], []
            for path in required:
                current = checks.get(path, {}).get("write_id")
                if not current:
                    if path not in missing:
                        missing.append(path)
                    continue
                pages = self.pages.get((path, current), {})
                offset = 0
                while offset in pages and pages[offset] is not None and pages[offset] > offset:
                    offset = pages[offset]
                if offset not in pages:
                    unread.append(path + (f" offset {offset}" if offset else ""))
                else:
                    opened.append(path)
            if missing:
                state, action = "blocked", "Missing input. Defer this check. " + ", ".join(missing)
            elif unread:
                state, action = "read", "Use fs_read shared for " + ", ".join(unread)
            else:
                state, action = "decide", "Use peer_check now if evidence suffices, or pass if uncertain."
            states.append({"path": target.path, "state": state})
            lines.append(f"{target.path} v{check['version']} · {action}" +
                         (" Already opened this turn: " + ", ".join(opened) if opened else ""))
        return states, "Finish one check at a time. A new read requires a later reply before deciding.\n" + "\n".join(lines)


def decision_focus(states, pages, repeats):
    """A repeated complete target can anchor one check. Never select a verdict or infer readiness."""
    if len(states) < 2:
        return None
    ready = {s["path"] for s in states if s["state"] == "decide"}
    for page in pages:
        path = page["path"]
        if (path in ready and page["ref"] in repeats and page["offset"] == 0
                and page["next_offset"] is None):
            return path, (
                f"Your next decision is on {path} alone. The complete current file is above. "
                "Other checks can wait. Compare one specific observation with the criterion. "
                f"If supported, return one peer_check for {path} with your own verdict and evidence. "
                "If the evidence is insufficient, pass or obtain a genuinely new input. "
                "Do not cycle through unchanged files."
            )
    return None


def plan_corrections(gate, permissions, *, leads=None, previous_drafts=None):
    """Do not infer file ownership from names, role descriptions or agent indices."""
    writers = [who for who, grants in permissions.items() if {"fs_read", "fs_write"} <= grants]
    grouped = defaultdict(list)
    blocked = {}
    for check in gate["checks"]:
        target = Target.from_check(check)
        if target.state not in ("changes", "missing"):
            continue
        author = target.author
        if author is None and writers:
            lead = (leads or {}).get(target.path)
            previous = (previous_drafts or {}).get(target.path, ())
            # Only for still-absent files. Leave revisions with their actual author.
            # Preserve a scarce reviewer when choosing a substitute writer.
            author = min(writers, key=lambda who: (
                who in previous, who != lead, len(grouped.get(who, ())),
                "peer_check" in permissions[who],
            ))
        if author not in writers:
            blocked[target.path] = "No scheduled author with read and write access"
            continue
        grouped[author].append(target)
    return assignments("correct", grouped), blocked


def correction_batches(jobs, policy):
    """Schedule each editor once, with independent files still repaired concurrently.

    Cyclic ownership cannot be strictly ordered in one turn per actor. Keep those
    editors in one batch and let the ordinary current-version review gate decide.
    """
    owners = {target.path: actor for actor, job in jobs.items() for target in job.targets}
    waits = {actor: {owners[rule.source] for target in job.targets for rule in policy.for_path(target.path)
                     if rule.source in owners and owners[rule.source] != actor}
             for actor, job in jobs.items()}
    batches = []
    while waits:
        ready = [actor for actor, dependencies in waits.items() if not dependencies]
        if not ready:
            batches.append(list(waits))
            break
        batches.append(ready)
        for actor in ready:
            del waits[actor]
        for dependencies in waits.values():
            dependencies.difference_update(ready)
    return batches


def _fill_quorum(gate, peers, planned):
    """Add independent reviewers for the global minimum, never to overrule objections."""
    needed = gate.get("required_reviewers", 0)
    represented = set(gate.get("reviewers", ())) | set(planned)
    if len(represented) >= needed:
        return {}
    current = {c["path"]: c for c in gate["checks"]}
    eligible = [c for c in current.values() if c.get("write_id") and
                c["state"] in ("approved", "needs review", "recheck dependencies") and
                not missing_sources(c, current) and
                not any(v["verdict"] == "changes" for v in c["reviews"])]
    load = Counter(t.path for items in planned.values() for t in items)
    extra = {}
    for actor in peers:
        if len(represented) >= needed:
            break
        if actor in represented:
            continue
        options = [c for c in eligible if c["author"] != actor
                   and all(v["reviewer"] != actor for v in c["reviews"])]
        if options:
            target = min(options, key=lambda c: (load[c["path"]] + len(c["reviews"]), c["path"]))
            extra[actor] = [Target.from_check(target)]
            load[target["path"]] += 1
            represented.add(actor)
    return extra


def plan_rechecks(before, after, permissions, editors):
    """Recompute after edits. Any newly invalidated dependent files also need a review."""
    old = {c["path"]: Target.from_check(c) for c in before["checks"]}
    current = {c["path"]: c for c in after["checks"]}
    peers = [who for who, grants in permissions.items()
             if who not in editors and {"fs_read", "peer_check"} <= grants]
    grouped = defaultdict(list)
    blocked = {}
    for check in after["checks"]:
        path = check["path"]
        if check["state"] == "approved":
            continue
        if check["state"] == "missing":
            blocked[path] = "No file to review"
            continue
        if missing := missing_sources(check, current):
            blocked[path] = "Missing review inputs " + ", ".join(missing)
            continue
        # A new basis invalidates old objections as well as approvals.
        target = (Target.from_check(check) if check["state"] == "recheck dependencies"
                  else old.get(path) or Target.from_check(check))
        eligible = [p for p in peers if p != check["author"]]
        if not eligible:
            blocked[path] = "No independent reviewer with read and review access"
            continue
        # A new reviewer cannot retract a different person's objection on unchanged bytes.
        prior = [actor for actor, _ in target.objections if actor in eligible]
        unchanged = check["version"] == target.version
        if prior or (unchanged and target.objections):
            if unchanged and len(prior) != len(target.objections):
                blocked[path] = "An outstanding reviewer is unavailable for reconsideration"
            for actor in prior:
                grouped[actor].append(target)
            continue
        actor = min(eligible, key=lambda who: len(grouped.get(who, ())))
        grouped[actor].append(target)
    grouped.update(_fill_quorum(after, peers, grouped))
    # Begin with the least-covered files. Keep every original dissenting peer.
    coverage = Counter(t.path for targets in grouped.values() for t in targets)
    first = Counter()
    for targets in sorted(grouped.values(), key=len):
        targets.sort(key=lambda t: (first[t.path], coverage[t.path]))
        first[targets[0].path] += 1
    return assignments("recheck", grouped), blocked


def plan_uncovered(gate, permissions, occupied, jobs):
    """Offer an unanswered check once to a spare peer. Never shop for another verdict."""
    assigned = {t.path: t for job in jobs.values() for t in job.targets}
    current = {c["path"]: c for c in gate["checks"]}
    available = [who for who, grants in permissions.items()
                 if who not in occupied and {"fs_read", "peer_check"} <= grants]
    cases = []
    for check in gate["checks"]:
        path = check["path"]
        if (path not in assigned or not check.get("write_id") or check["reviews"] or missing_sources(check, current)
                or check["state"] not in ("needs review", "recheck dependencies")):
            continue
        candidates = [who for who in available if who != check["author"]]
        cases.append((assigned[path], candidates))
    matched = {}

    def assign(case, seen):
        for actor in case[1]:
            if actor in seen:
                continue
            seen.add(actor)
            if actor not in matched or assign(matched[actor], seen):
                matched[actor] = case
                return True
        return False

    for case in sorted(cases, key=lambda pair: len(pair[1])):
        assign(case, set())
    planned = {actor: [case[0]] for actor, case in matched.items()}
    planned.update(_fill_quorum(gate, available, planned))
    return {actor: ReserveAssignment("recheck", tuple(items)) for actor, items in planned.items()}


def summary(gate):
    return [{**Target.from_check(c).summary(),
             **({"panel_state": c["panel"]["state"]} if c.get("panel") else {})} for c in gate["checks"]]
