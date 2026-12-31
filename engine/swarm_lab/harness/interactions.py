"""Model-facing interaction contracts. Routing and authorization live at execution."""
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Interaction:
    fields: tuple[str, ...]
    required: tuple[str, ...]
    guidance: str
    annotations: tuple[str, ...] = ()


INTERACTIONS = {
    "say": Interaction(("text", "to", "change_path", "decision"), ("text",),
        'Share an update with {"action":"say","text":"..."}. Add "to":"ID" for one peer. '
        'Omitting "to" reaches your neighbors.'),
    "meet": Interaction(("text", "with"), (),
        'Invite a group with {"action":"meet","with":["ID"],"text":"..."}. '
        'Omitting "with" invites all neighbors.'),
    "handoff": Interaction(("text", "to", "path"), ("to",),
        'Offer work with {"action":"handoff","to":"ID","text":"..."}. '
        'Optional "path" copies an existing project file outside memory/ and hidden folders. '
        'Delivery alone does not transfer ownership.'),
    "pass": Interaction((), (), 'End your turn with {"action":"pass"}.', annotations=("note", "reason")),
}
ACTION_KINDS = ("tool", *INTERACTIONS)
ACTION_FIELDS = frozenset({"action", "tool", "args", "uses"}.union(*(s.fields for s in INTERACTIONS.values())))


def interaction_guide(*, isolated: bool) -> str:
    return " ".join(spec.guidance for name, spec in INTERACTIONS.items() if not isolated or name == "pass")


def normalize_interaction(item: dict[str, Any]) -> dict[str, Any]:
    """Both explicit actions and tool calls go through the same audience checks."""
    kind = item.get("tool") if item.get("action") == "tool" else item.get("action")
    if not isinstance(kind, str) or kind not in INTERACTIONS:
        return item
    spec = INTERACTIONS[kind]
    args = item.get("args", {})
    invalid = {"action": "invalid_message", "kind": kind}
    if not isinstance(args, dict) or item.get("tool", kind) != kind:
        return invalid
    fields = {k: v for k, v in item.items() if k not in {"action", "tool", "args"}}
    result: dict[str, Any] = {"action": kind}
    for source in (fields, args):
        for key, value in source.items():
            # Older clients attach private explanations to pass. Never route these.
            if key in spec.annotations and isinstance(value, str):
                continue
            key = {"message": "text", "attendees": "with"}.get(key, key)
            if key != "uses" and key not in spec.fields:
                return invalid
            if key in result and result[key] != value:
                return invalid
            if key == "with":
                if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
                    return invalid
            elif key == "uses":
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    return invalid
            elif not isinstance(value, str) or not value.strip():
                return invalid
            result[key] = value
    if any(k not in result for k in spec.required):
        return invalid
    changes = {"decision", "change_path"}.intersection(result)
    if changes and (len(changes) != 1 or "to" not in result or any(len(result[k]) > 240 for k in changes)):
        return invalid
    if "decision" in result and result["decision"] not in ("accepted", "blocked", "declined"):
        return invalid
    return result
