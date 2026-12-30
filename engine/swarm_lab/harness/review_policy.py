"""Study-owned rules for reviews of versioned shared files."""
from dataclasses import dataclass

from swarm_lab.harness.failures import ToolPrecondition


def active_criteria(plugin, *, staged, panel=False):
    """Studies may offer an optional review phase alongside an unreviewed baseline."""
    if getattr(plugin, "review_when_staged", False) and not (staged or panel):
        return None
    return getattr(plugin, "criteria", None)


@dataclass(frozen=True)
class Dependency:
    source: str
    targets: tuple[str, ...]
    require_read: bool = True
    legacy_field: str | None = None


@dataclass(frozen=True)
class Research:
    path: str
    queries: int
    hosts: int
    require_cited_queries: bool = False


@dataclass(frozen=True)
class ReviewPolicy:
    dependencies: tuple[Dependency, ...] = ()
    previews: tuple[tuple[str, int], ...] = ()
    research: Research | None = None
    reviewers: int = 2
    require_revision: bool = True
    writer_tools: tuple[str, ...] = ("fs_write",)

    def version(self, criteria):
        return self._fingerprint(criteria, legacy=False)

    def supports_read_audit(self, criteria, recorded_version):
        """The research gate changed, but dependency and version checks on reads did not.

        Offline audit only. Runtime resume and panel replay still require exact policy equality.
        """
        return recorded_version == self.version(criteria) or (
            self.research is not None and recorded_version == self._fingerprint(criteria, legacy=True)
        )

    def _fingerprint(self, criteria, *, legacy):
        from dataclasses import asdict
        from hashlib import sha256
        import json

        # Prevent a checkpoint from silently resuming with different review semantics.
        policy = asdict(self)
        if legacy and self.research:
            policy["research"].pop("require_cited_queries")
        payload = json.dumps([policy, criteria], sort_keys=True)
        prefix = "4-" if self.research and not legacy else "3-"
        return prefix + sha256(payload.encode()).hexdigest()[:16]

    def check_team(self, criteria, permissions, kit):
        """Reject proven impossibilities only. Deliberate observation runs bypass this check."""
        readers = {who for who, tools in permissions.items() if {"peer_check", "fs_read"} <= tools}
        writers = {who for who, tools in permissions.items() if tools.intersection(self.writer_tools)}
        if not writers:
            raise ValueError("No agent can write shared work with the configured tools")
        eligible = {who for who in readers if writers - {who}}
        if len(criteria) == 1:
            capacity = max(len(readers - {author}) for author in writers)
        else:
            capacity = len(eligible)
        if capacity < self.reviewers:
            raise ValueError(f"Need {self.reviewers} distinct peer reviewers with fs_read and peer_check. "
                             f"At most {capacity} can review another author's work.")
        if self.research:
            from swarm_lab.harness.single_use import SingleUse
            searches = [spec for tools in permissions.values() for tool in tools
                        if (spec := kit.get(tool)) and spec.research_source]
            if not searches:
                raise ValueError("The research requirement needs an agent with a search tool")
            if len(searches) < self.research.queries and all(isinstance(s.handler, SingleUse) for s in searches):
                raise ValueError(f"Need {self.research.queries} distinct searches. "
                                 f"The team has only {len(searches)} single-use search grants.")

    def validate(self, criteria):
        if self.reviewers < 1:
            raise ValueError("Peer review requires at least one reviewer")
        if self.research and (self.research.path not in criteria or
                              min(self.research.queries, self.research.hosts) < 1):
            raise ValueError("Research needs a declared file and positive thresholds")
        if any(path not in criteria or limit < 1 for path, limit in self.previews) or sum(
                limit for _, limit in self.previews) > 6400:
            raise ValueError("Preview declared files within 6400 characters")
        pairs = set()
        for rule in self.dependencies:
            if rule.source not in criteria or not rule.targets:
                raise ValueError("Declare a dependency source and targets in the checklist")
            for target in rule.targets:
                pair = (rule.source, target)
                if target == rule.source or target not in criteria or pair in pairs:
                    raise ValueError("Invalid or duplicate review dependency")
                pairs.add(pair)

    def for_path(self, path):
        return tuple(d for d in self.dependencies if path in d.targets)

    def bind(self, space, actor, path):
        # Resolve under the shared tool lock. Ignore any model-supplied version IDs.
        result = {}
        for rule in self.for_path(path):
            source = rule.source
            try:
                _, identity = space.shared.read_version(source)
            except FileNotFoundError:
                identity = {}
            write_id = identity.get("write_id")
            if not write_id:
                raise ToolPrecondition("missing_dependency", f"Wait for shared {source} before reviewing {path}")
            if rule.require_read and space.shared_reads.get(actor, {}).get(source) != write_id:
                raise ToolPrecondition("unread_dependency", f"First fs_read current shared {source} to review {path}")
            result[source] = write_id
        return result

    def current(self, path, row, versions):
        ids = row.get("dependency_writes")
        for rule in self.for_path(path):
            expected = versions[rule.source].get("write_id")
            if ids is None and rule.legacy_field:
                recorded = row.get(rule.legacy_field)
            else:
                recorded = ids.get(rule.source) if isinstance(ids, dict) else None
            if not expected or recorded != expected:
                return False
        return True


DEFAULT_REVIEW = ReviewPolicy()


def policy_for(plugin):
    policy = getattr(plugin, "review_policy", DEFAULT_REVIEW)
    policy.validate(plugin.criteria)
    return policy
