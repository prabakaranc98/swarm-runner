"""Check a dimensioned lunchbox packout from the published design note."""

import re
from itertools import combinations
from typing import Annotated

from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.workspace import Workspace


Millimetres = Annotated[int, Field(strict=True, ge=1, le=1000)]
Offset = Annotated[int, Field(strict=True, ge=0, le=1000)]
Dimensions = tuple[Millimetres, Millimetres, Millimetres]
BayId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,23}$")]


class Bay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: BayId
    origin_mm: tuple[Offset, Offset]
    clear_mm: Dimensions


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Annotated[str, Field(min_length=1, max_length=48)]
    bay: BayId
    size_mm: Dimensions


class Packout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    envelope_mm: Dimensions
    tray_mm: Dimensions
    clearance_mm: Annotated[int, Field(strict=True, ge=0, le=50)]
    bays: Annotated[list[Bay], Field(min_length=1, max_length=8)]
    items: Annotated[list[Item], Field(min_length=1, max_length=8)]


_MARKDOWN = MarkdownIt("commonmark")
_SIZE = r"(\d+(?:\.\d+)?)"
_ENVELOPE = re.compile(
    rf"\b{_SIZE}\s*(mm|cm)?\s*[×x]\s*{_SIZE}\s*(mm|cm)?\s*[×x]\s*{_SIZE}\s*(mm|cm)\b",
    re.I,
)


def declared_envelope_mm(text: str) -> tuple[float, ...]:
    match = _ENVELOPE.search(text)
    if match is None:
        return ()
    width, width_unit, depth, depth_unit, height, height_unit = match.groups()
    return tuple(
        round(float(value) * (10 if (unit or height_unit).lower() == "cm" else 1), 6)
        for value, unit in ((width, width_unit), (depth, depth_unit), (height, height_unit))
    )


def assess_packout(note: str) -> dict:
    blocks = [token for token in _MARKDOWN.parse(note) if token.type == "fence" and token.info.strip() == "packout"]
    if not blocks:
        return {"state": "missing", "issues": ["Add a fenced packout JSON block with usable bay dimensions and a representative meal."]}
    if len(blocks) != 1 or len(blocks[0].content) > 6000:
        return {"state": "invalid", "issues": ["Use one packout block of at most 6,000 characters."]}
    try:
        plan = Packout.model_validate_json(blocks[0].content)
    except ValidationError as exc:
        return {"state": "invalid", "issues": [
            f"{'.'.join(map(str, error['loc'])) or 'packout'}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)[:4]
        ]}
    issues = _layout_issues(plan)
    if issues:
        return {"state": "invalid", "issues": issues[:8]}

    bays = {bay.id: bay for bay in plan.bays}
    results = [_fit(item, bays[item.bay], plan.clearance_mm) for item in plan.items]
    prose_envelope = declared_envelope_mm(note)
    if prose_envelope and prose_envelope != plan.envelope_mm:
        issues.append("The packout envelope differs from the outside dimensions in the design note.")
    return {
        "state": "evaluated",
        "passed": not issues and all(row["fits"] for row in results),
        "issues": issues,
        "source_lines": blocks[0].map,
        "envelope_mm": plan.envelope_mm,
        "tray_mm": plan.tray_mm,
        "clearance_mm": plan.clearance_mm,
        "bays": [bay.model_dump() for bay in plan.bays],
        "items": results,
    }


def layout_issues(envelope: Dimensions, tray: Dimensions, bays: list[Bay]) -> list[str]:
    issues = []
    width, depth, height = tray
    if any(a >= b for a, b in zip(tray, envelope)):
        issues.append("The usable tray must be smaller than the outer envelope on each axis.")
    if len({bay.id for bay in bays}) != len(bays):
        issues.append("Bay IDs must be unique.")
    for bay in bays:
        x, y = bay.origin_mm
        w, d, h = bay.clear_mm
        if x + w > width or y + d > depth or h > height:
            issues.append(f"Bay {bay.id} extends outside the usable tray.")
    for a, b in combinations(bays, 2):
        ax, ay = a.origin_mm
        aw, ad, _ = a.clear_mm
        bx, by = b.origin_mm
        bw, bd, _ = b.clear_mm
        if ax < bx + bw and bx < ax + aw and ay < by + bd and by < ay + ad:
            issues.append(f"Bays {a.id} and {b.id} overlap.")
    return issues


def _layout_issues(plan: Packout) -> list[str]:
    issues = layout_issues(plan.envelope_mm, plan.tray_mm, plan.bays)
    bay_ids = {bay.id for bay in plan.bays}
    occupied = set()
    for item in plan.items:
        if item.bay not in bay_ids:
            issues.append(f"Item {item.name} references unknown bay {item.bay}.")
        elif item.bay in occupied:
            issues.append(f"Assign at most one item or measured bundle to bay {item.bay}.")
        occupied.add(item.bay)
    return issues


def _fit(item: Item, bay: Bay, clearance: int) -> dict:
    width, depth, height = item.size_mm
    candidates = ((width, depth, height), (depth, width, height))
    margins = [tuple(room - size for room, size in zip(bay.clear_mm, shape)) for shape in candidates]
    index = max(range(len(candidates)), key=lambda i: min(margins[i]))
    remaining = margins[index]
    return {
        "name": item.name,
        "bay": item.bay,
        "size_mm": item.size_mm,
        "placed_mm": candidates[index],
        "remaining_mm": remaining,
        "rotated": index == 1,
        "fits": min(remaining) >= clearance,
    }


def _check_packout(*, workspace: Workspace, args: dict, **_kwargs) -> dict:
    path = str(args.get("path") or "design.md")
    note, identity = workspace.read_version(path)
    result = assess_packout(note)
    # Keep tool receipts small and retain every failed item and the modeled margins.
    return {
        "state": result["state"],
        "passed": result.get("passed", False),
        "issues": result["issues"],
        "clearance_mm": result.get("clearance_mm"),
        "source": {"path": path, "sha256": identity["sha256"], "write_id": identity.get("write_id")},
        "items": [
            {key: item[key] for key in ("name", "fits", "remaining_mm", "rotated")}
            for item in result.get("items", [])
        ],
    }


PACKOUT_TOOL = ToolSpec(
    "check_packout", _check_packout, "either",
    "Check a packout block in design.md for tray bounds, bay overlaps, item fit and remaining clearance in millimetres.",
    effect="local_read",
)
