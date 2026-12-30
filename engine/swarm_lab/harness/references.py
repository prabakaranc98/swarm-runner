"""A versioned, offline reference tool that any study can register."""

from dataclasses import asdict, dataclass
from typing import Literal

from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.types import TraceEntry


@dataclass(frozen=True)
class Reference:
    id: str
    title: str
    publisher: str
    published: str
    url: str
    kind: Literal["study", "report", "announcement", "scenario", "guidance"]
    finding: str
    limitation: str


def reference_tool(edition: str, references: tuple[Reference, ...]) -> ToolSpec:
    index = {entry.id: entry for entry in references}
    if len(index) != len(references):
        raise ValueError("Reference IDs must be unique within an edition")

    def read(*, args, **_kwargs):
        key = args.get("id")
        if key is None:
            return {"edition": edition, "entries": {row.id: row.title for row in references}}
        if not isinstance(key, str) or key not in index:
            raise ValueError("Unknown reference ID. Call source_reference without an id to list entries.")
        return {"edition": edition, "reference": asdict(index[key])}

    return ToolSpec(
        "source_reference", read, "private",
        'Read the pinned source pack. Use {} to list IDs or {"id":"…"} for a dated source URL, finding and limitation.',
        effect="local_read", reference_field="reference",
    )


def linked_reference_counts(links: set[str], identity: dict, traces: list[TraceEntry]) -> tuple[int, int]:
    """Return matched URLs and the subset cited by the recorded write or its source draft."""
    if not links or not identity.get("write_id"):
        return 0, 0
    write = next((
        row for row in reversed(traces)
        if row.kind == "file_write" and row.payload.get("scope") == "shared"
        and all(row.payload.get(key) == identity.get(key) for key in ("path", "write_id", "sha256"))
    ), None)
    if write is None:
        return 0, 0

    uses = set(write.payload.get("uses") or ())
    source_id = write.payload.get("source_write_id")
    returned: dict[str, str] = {}
    for row in traces:
        if row.seq >= write.seq:
            break
        data = row.payload
        if (
            row.kind == "file_write" and source_id and data.get("write_id") == source_id
            and data.get("sha256") == identity.get("sha256")
        ):
            uses.update(data.get("uses") or ())
        if row.kind != "tool_call" or data.get("tool") != "source_reference" or data.get("ok") is not True:
            continue
        result = data.get("result") or {}
        reference = result.get("reference") or {}
        read_ref = result.get("read_ref")
        url = reference.get("url")
        if url in links and read_ref and read_ref == data.get("action_id"):
            returned[read_ref] = url
    return len(set(returned.values())), len({url for ref, url in returned.items() if ref in uses})
