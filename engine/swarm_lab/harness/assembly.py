"""Join agent-authored private text without exposing partial work to peers."""
from swarm_lab.harness.kit import ToolSpec


MAX_BYTES = 256 * 1024


def assemble(*, space, workspace, agent_id, round_index, args, **_):
    if workspace is not space.agent(agent_id):
        raise ValueError("Assembly needs the agent's private workspace")
    if set(args) - {"scope", "path", "parts", "separator"}:
        raise ValueError("Use path, ordered parts and optional separator")
    parts = args.get("parts")
    separator = args.get("separator", "")
    if not isinstance(parts, list) or not 2 <= len(parts) <= 32:
        raise ValueError("Provide 2 to 32 private paths in parts")
    if not isinstance(separator, str) or len(separator) > 80:
        raise ValueError("Use a short text separator")

    def name(path):
        if not isinstance(path, str) or not path.strip() or len(path) > 280:
            raise ValueError("Supply a nonempty private path")
        relative = workspace.resolve(path).relative_to(workspace.root)
        if (not relative.parts or any(p.startswith(".") for p in relative.parts)
                or relative.parts[0].casefold() == "memory" or str(relative) != path):
            raise ValueError("Use ordinary private files outside runtime storage")
        return path

    dest = name(args.get("path"))
    target = workspace.resolve(dest)
    if target.exists():
        if not target.is_file() or workspace.last_author(dest) != agent_id:
            raise ValueError("Choose a fresh destination or one of your own drafts")
        _, identity = workspace.read_version(dest)
        if not identity.get("write_id") or identity.get("handoff_id"):
            raise ValueError("Choose a verified private draft as destination")
    pieces, receipts = [], []
    remaining = MAX_BYTES - (len(parts) - 1) * len(separator.encode())
    for item in parts:
        source = name(item)
        path = workspace.resolve(source)
        if path == target or (target.exists() and path.samefile(target)):
            raise ValueError("Keep the destination separate from every part")
        if not path.is_file() or workspace.last_author(source) != agent_id:
            raise ValueError(f"First write your own private part {source}")
        if path.stat().st_size > remaining:
            raise ValueError(f"Combined text must fit {MAX_BYTES} bytes")
        text, identity = workspace.read_version(source)
        if not identity.get("write_id") or identity.get("handoff_id"):
            raise ValueError(f"Unverified private part {source}")
        remaining -= len(text.encode())
        pieces.append(text)
        receipts.append(dict(path=source, write_id=identity["write_id"]))
    content = separator.join(pieces)
    if remaining < 0 or not content.strip():
        raise ValueError("Combined text must be nonempty and fit the size limit")
    wrote = workspace.write(dest, content, agent_id=agent_id, round_index=round_index)
    return dict(wrote={**wrote, "scope": "private"}, parts=receipts)


ASSEMBLE = ToolSpec(
    "assemble_private", assemble, "private",
    'Join 2–32 of your private files into a separate private draft. Use {"path":"output","parts":["a","b"]}. '
    'Optional separator defaults to empty. Limit 256 KiB. Returns the source versions. Nothing is shared.',
    effect="workspace", default_enabled=False,
)
