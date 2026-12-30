"""Plan bounded feedback rounds from current versions, actual authors and granted tools."""
from collections import defaultdict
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
                "Independently recheck only the assigned paths. Read each current shared file with fs_read. "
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


def assignments(stage, grouped):
    return {actor: Assignment(stage, tuple(items)) for actor, items in grouped.items()}


def plan_corrections(gate, permissions, *, leads=None):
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
            author = lead if lead in writers else min(writers, key=lambda who: len(grouped.get(who, ())))
        if author not in writers:
            blocked[target.path] = "No scheduled author with read and write access"
            continue
        grouped[author].append(target)
    return assignments("correct", grouped), blocked


def plan_rechecks(before, after, permissions, editors):
    """Recompute after edits. Any newly invalidated dependent files also need a review."""
    old = {c["path"]: Target.from_check(c) for c in before["checks"]}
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
    return assignments("recheck", grouped), blocked


def summary(gate):
    return [{**Target.from_check(c).summary(),
             **({"panel_state": c["panel"]["state"]} if c.get("panel") else {})} for c in gate["checks"]]
