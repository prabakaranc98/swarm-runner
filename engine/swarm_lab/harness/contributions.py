"""Study-owned submission formats, runtime-owned identity and completion checks."""
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ContributionRule:
    pattern: str
    evidence_tool: str
    instruction: str
    parse: Callable[[str], Any]
    version: str = "1"
    public_measurement: Callable[[Any], str] | None = None
    # Trusted plugin projection of an individual successful measurement to public parameters and score.
    trial_projection: Callable[[dict], tuple[dict, dict]] | None = None

    # Optional offline comparisons. Families are study-defined equivalence classes.
    family_label: str | None = None
    family: Callable[[dict], Any] | None = None
    proposal: Callable[[Any], tuple[dict, str]] | None = None
    selected_actor: Callable[[dict], str | None] | None = None

    def target(self, actor):
        from swarm_lab.harness.agent_turn import Contribution
        return Contribution(self.pattern.format(agent=actor), self.evidence_tool, self.instruction)

    def inspect(self, shared, actor, write):
        """Verify a named author's bytes. No credit for claims or filenames alone."""
        path = self.pattern.format(agent=actor)
        item = {"actor": actor, "path": path, "state": "missing"}
        if not write:
            return item, None
        if write.get("agent_id") != actor or write.get("path") != path:
            return {**item, "state": "wrong author"}, None
        try:
            content, identity = shared.read_version(path)
            if not identity.get("write_id") or identity["write_id"] != write.get("write_id"):
                return {**item, "state": "unverified"}, None
            parsed = self.parse(content)
        except (ValueError, RecursionError, OSError):
            return {**item, "state": "invalid"}, None
        return {**item, "state": "submitted", "write_id": identity["write_id"]}, parsed

    def submissions(self, space):
        latest = {r["path"]: r for r in space.shared.ledger()}
        for actor in space.private:
            path = self.pattern.format(agent=actor)
            if path in latest:
                item, data = self.inspect(space.shared, actor, latest[path])
                if item["state"] == "submitted":
                    yield item, data

    def evidence_board(self, space, actor):
        """Only authenticated shared submissions. Projectors receive no private tool results."""
        if not self.public_measurement:
            raise ValueError("This study has no public measurement")
        groups = {}
        own = False
        for item, data in self.submissions(space):
            if item["actor"] == actor:
                own = True
            value = self.public_measurement(data)
            groups.setdefault(value, []).append(item["path"])
        if not own:
            return "Publish your own measured candidate to compare with peers."
        lines = ["Shared evidence from current submissions. Compare a peer's measurement to your own.",
                 "Read the source with fs_read and cite its read_ref in uses if it informs your revision.",
                 "Challenge duplicate work with a different test. Share the result and what changed."]
        for value, paths in list(groups.items())[:8]:
            other = next((p for p in paths if p != self.pattern.format(agent=actor)), paths[0])
            lines.append(f"{value[:96]} · {len(paths)} submitted · {other}")
        return "\n".join(lines)[:1400]


def writers(config, agents, permissions):
    """Only ordinary work slots guarantee permission to submit. Later roles may be read-only."""
    from swarm_lab.harness.team_speakers import main_participation
    last = config.rounds - (config.repair_rounds + 1 if config.staged_review else 0)
    planned = main_participation(config, agents)
    return sorted(who for who, turns in planned.items()
                  if turns and turns[0] <= last and "fs_write" in permissions[who])


class ContributionBoard:
    """Refresh prompts on ledger changes and always recheck the bytes for a decision."""
    def __init__(self, shared, rule, actors, minimum):
        self.shared = shared
        self.rule = rule
        self.actors = tuple(actors)
        if not 1 <= minimum <= len(self.actors):
            raise ValueError("Minimum contributors exceeds the number of writers")
        self.minimum = minimum
        self._revision = self._report = None

    def report(self, *, refresh=True):
        revision = self.shared.ledger_revision()
        if not refresh and self._report is not None and revision == self._revision:
            return self._report
        latest = {r["path"]: r for r in self.shared.ledger()}
        items = []
        for actor in self.actors:
            path = self.rule.pattern.format(agent=actor)
            item, _ = self.rule.inspect(self.shared, actor, latest.get(path))
            items.append(item)
        count = sum(row["state"] == "submitted" for row in items)
        self._revision = revision
        self._report = dict(minimum=self.minimum, submitted=count, eligible=len(items),
                            met=count >= self.minimum, items=items)
        return self._report

    def context(self, actor, *, writable):
        report = self.report(refresh=False)
        outstanding = [row for row in report["items"] if row["state"] != "submitted"]
        own = next((row for row in outstanding if row["actor"] == actor), None)
        notice = (f"Verified public submissions: {report['submitted']}/{report['eligible']} writers. "
                  f"Required minimum: {self.minimum}. Only current valid submissions by their authors count.")
        if outstanding:
            notice += " Outstanding: " + ", ".join(
                row["actor"] + " " + row["state"] for row in outstanding[:8])
            if len(outstanding) > 8:
                notice += f" and {len(outstanding) - 8} more"
            notice += ". Flag gaps or offer evidence. Do not submit as someone else."
        if writable and own:
            notice += f" Yours: {own['path']} ({own['state']})."
        return notice, self.rule.target(actor) if writable and own else None
