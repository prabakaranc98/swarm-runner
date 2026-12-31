"""Host-owned, immutable observations. Send only the reader's detached view to a model."""
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
import json
from types import MappingProxyType
from typing import Literal


@dataclass(frozen=True, slots=True, init=False)
class EvidenceSnapshot:
    """One public projection per producer, frozen before any consumer runs.

    The audience mapping is directed, from producer to readers. Unspecified
    producers keep their rows private. A producer always sees its own row.
    This is a projection for trusted hosts, not an access boundary for Python.
    """
    _rows: Mapping[str, str] = field(repr=False)
    _readers: Mapping[str, tuple[str, ...]]
    _everyone: tuple[str, ...]

    def __init__(self, roster: Collection[str], rows: Mapping[str, dict], *,
                 audience: Literal["self", "team"] | Mapping[str, Collection[str]] = "self"):
        if isinstance(roster, str) or not roster or any(not isinstance(a, str) or not a for a in roster):
            raise ValueError("Supply a nonempty collection of actor IDs")
        members = frozenset(roster)
        if len(members) != len(roster) or not rows.keys() <= members:
            raise ValueError("Duplicate actor or unregistered producer")
        if any(not isinstance(row, dict) for row in rows.values()):
            raise ValueError("Observations must be JSON objects")
        encoded = {who: json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))
                   for who, row in sorted(rows.items())}
        # Broadcast views share one index, even for a large roster.
        everyone = tuple(encoded) if audience == "team" else ()
        routes = {}
        if isinstance(audience, Mapping):
            for sender, readers in audience.items():
                if sender not in members or isinstance(readers, str) or not isinstance(readers, Collection):
                    raise ValueError("Invalid sender or audience")
                for actor in readers:
                    if actor not in members:
                        raise ValueError("Unregistered reader")
                    if actor != sender and sender in encoded:
                        routes.setdefault(actor, set()).add(sender)
        elif audience not in ("self", "team"):
            raise ValueError("Choose self, team, or a mapping of producers to readers")
        object.__setattr__(self, "_rows", MappingProxyType(encoded))
        object.__setattr__(self, "_everyone", everyone)
        object.__setattr__(self, "_readers", MappingProxyType({
            who: tuple(sorted(routes.get(who, ()))) for who in members
        }))

    def iter_rows(self, actor: str, *, offset: int = 0):
        """Yield detached rows lazily. Rotate peers without displacing the caller's own evidence."""
        if actor not in self._readers:
            raise ValueError("Unregistered reader")
        if actor in self._rows:
            yield actor, json.loads(self._rows[actor])
        peers = self._everyone or self._readers[actor]
        for i in range(len(peers)):
            source = peers[(offset + i) % len(peers)]
            if source != actor:
                yield source, json.loads(self._rows[source])

    def view(self, actor: str) -> dict[str, dict]:
        return dict(self.iter_rows(actor))

TrialProjection = Callable[[dict], tuple[dict, dict]]


@dataclass(frozen=True, slots=True)
class TrialRule:
    """A public view of measurements, independent of how a study accepts outputs."""
    evidence_tool: str
    trial_projection: TrialProjection


def trial_rule_for(plugin) -> TrialRule | None:
    """Legacy per-author contributions and shared documents use the same disclosure contract."""
    rule = getattr(plugin, "trial_rule", None) or getattr(plugin, "contribution_rule", None)
    if callable(getattr(rule, "trial_projection", None)):
        return TrialRule(rule.evidence_tool, rule.trial_projection)
    return None
