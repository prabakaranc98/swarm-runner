from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from collections.abc import Callable

from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

from swarm_lab.harness.marp import is_marp_markdown, render_html, split_slides
from swarm_lab.harness.memory import MEMORY_FILE, current_note, note_label, read_memory_file, update_memory_file
from swarm_lab.harness.view import view_page
from swarm_lab.harness.workspace import SwarmSpace, Workspace

SearchFn = Callable[[str], list[dict[str, str]]]

DEFAULT_BASH = {
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "mkdir",
    "cp",
    "mv",
    "pwd",
    "echo",
    "find",
    "marp",
}
BLOCKED_TOKENS = (";", "&&", "||", "`", "$(", ">", "<", "\n", "&")
MAX_OUTPUT = 4000


class ToolError(Exception):
    pass


def run_tool(
    workspace: Workspace,
    *,
    agent_id: str,
    round_index: int,
    tool: str,
    args: dict[str, Any],
    live_search: bool,
    search_fn: SearchFn | None = None,
    kit: Any = None,
    permissions: frozenset[str] | None = None,
) -> dict[str, Any]:
    from swarm_lab.harness.kit import default_kit

    active = kit or default_kit()
    space = _space_for(workspace, agent_id)
    return active.run(
        (tool or "").strip(),
        space=space,
        workspace=workspace,
        agent_id=agent_id,
        round_index=round_index,
        args=args,
        live_search=live_search,
        search_fn=search_fn,
        permissions=permissions,
    )


def resolve_agent_tool_scope(name: str, args: dict[str, Any], *, kit=None) -> tuple[str | None, str | None]:
    """Resolve consistently before locking, executing and recording an action."""
    from swarm_lab.harness.kit import default_kit
    spec = (kit or default_kit()).get(name)
    raw = args.get("scope")
    named = str(raw).strip().lower() if raw is not None else ""
    if spec and spec.requires_scope and not named:
        return None, f"{name} omitted scope; name shared or private"
    scope = named or (spec.scope if spec and spec.scope != "either" else "private")
    if scope not in {"private", "shared"}:
        return None, "scope must be private or shared"
    if spec and spec.scope not in {"either", scope}:
        return None, f"{name} cannot use {scope} scope"
    return scope, None


def run_agent_tool(
    space: SwarmSpace,
    *,
    agent_id: str,
    round_index: int,
    tool: str,
    args: dict[str, Any],
    live_search: bool,
    search_fn: SearchFn | None = None,
    kit: Any = None,
    permissions: frozenset[str] | None = None,
) -> dict[str, Any]:
    from swarm_lab.harness.kit import default_kit

    name = (tool or "").strip()
    active = kit or default_kit()
    scope, scope_error = resolve_agent_tool_scope(name, args, kit=active)
    if scope_error:
        return {"ok": False, "tool": name, "error": scope_error, "error_code": "invalid_scope"}
    workspace = space.shared if scope == "shared" else space.agent(agent_id)
    outcome = active.run(
        name,
        space=space,
        workspace=workspace,
        agent_id=agent_id,
        round_index=round_index,
        args=args,
        live_search=live_search,
        search_fn=search_fn,
        permissions=permissions,
    )
    if outcome.get("ok") and isinstance(outcome.get("result"), dict) and name != "publish":
        outcome["result"]["scope"] = scope
    return outcome


def _space_for(workspace: Workspace, agent_id: str) -> SwarmSpace:
    parent = workspace.root.parent
    if parent.name == "agents":
        return SwarmSpace(parent.parent, [agent_id])
    return SwarmSpace(workspace.root, [agent_id])


def _web_search(
    query: str,
    *,
    live_search: bool,
    search_fn: SearchFn | None,
) -> dict[str, Any]:
    cleaned = query.strip()
    if not cleaned:
        raise ToolError("query is required")
    source = "none"
    hits: list[dict[str, str]] = []
    note = ""
    if live_search:
        hits = [hit for hit in _live_search(cleaned) if _real_url(str(hit.get("url") or ""))]
        if hits:
            source = "web"
    if not hits and search_fn is not None:
        hits = search_fn(cleaned)
        source = "briefing"
        if live_search:
            note = "Web search returned no usable sources. Only the briefing pack was available."
        else:
            note = "Only the briefing pack was available."
    payload = {"query": cleaned, "source": source, "hits": hits}
    if note:
        payload["note"] = note
    if hits:
        payload["share"] = (
            "These hits are private. Share them with fs_write scope shared, "
            "publish, say, meet, or handoff if teammates should see them."
        )
    return payload


def _live_search(query: str) -> list[dict[str, str]]:
    hits = _duckduckgo_hits(query)
    if hits:
        return hits
    return _wikipedia_hits(query)


def _duckduckgo_hits(query: str) -> list[dict[str, str]]:
    try:
        response = httpx.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            timeout=6.0,
            headers={"User-Agent": "swarm-lab-capstone/0.1"},
            follow_redirects=True,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        return []
    text = response.text or ""
    if response.status_code != 200 or "anomaly" in text.lower() or 'class="result__a"' not in text:
        return []
    return [hit for hit in _parse_live_hits(text) if _real_url(str(hit.get("url") or ""))]


def _wikipedia_hits(query: str) -> list[dict[str, str]]:
    try:
        response = httpx.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": 4,
                "format": "json",
            },
            timeout=6.0,
            headers={"User-Agent": "swarm-lab-capstone/0.1"},
        )
        response.raise_for_status()
        rows = ((response.json() or {}).get("query") or {}).get("search") or []
    except (httpx.HTTPError, ValueError, TypeError):
        return []
    hits: list[dict[str, str]] = []
    for row in rows:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        url = "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")
        snippet = _strip_tags(unescape(str(row.get("snippet") or "")))
        hits.append({"title": title, "snippet": snippet, "url": url[:300]})
        if len(hits) >= 4:
            break
    return hits


def _parse_live_hits(text: str) -> list[dict[str, str]]:
    """Read DuckDuckGo result anchors. The href sits on the same tag as the title."""
    hits: list[dict[str, str]] = []
    marker = 'class="result__a"'
    start = 0
    while len(hits) < 4:
        index = text.find(marker, start)
        if index < 0:
            break
        tag_start = text.rfind("<a", 0, index)
        tag_end = text.find("</a>", index)
        if tag_start < 0 or tag_end < 0:
            break
        tag = text[tag_start:tag_end]
        href_at = tag.find("href=")
        title_start = tag.find(">")
        if href_at < 0 or title_start < 0:
            start = index + len(marker)
            continue
        raw_href = tag[href_at + 5 :].lstrip()
        quote = raw_href[:1]
        if quote in {'"', "'"}:
            end_quote = raw_href.find(quote, 1)
            href_text = raw_href[1:end_quote] if end_quote > 0 else ""
        else:
            href_text = raw_href.split()[0] if raw_href else ""
        href = _clean_search_url(href_text)
        title = _strip_tags(tag[title_start + 1 :])
        snippet_at = text.find('class="result__snippet"', tag_end)
        snippet = ""
        next_result = text.find(marker, tag_end)
        if snippet_at > 0 and (next_result < 0 or snippet_at < next_result):
            snip_start = text.find(">", snippet_at)
            snip_end = text.find("</", snip_start)
            if snip_start > 0 and snip_end > snip_start:
                snippet = _strip_tags(text[snip_start + 1 : snip_end])
        if title and href:
            hits.append({"title": title, "snippet": snippet, "url": href[:300]})
        start = tag_end + 4
    return hits


def _real_url(value: str) -> bool:
    return value.startswith("http://") or value.startswith("https://")


def _clean_search_url(value: str) -> str:
    href = unescape(value or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    query = parse_qs(parsed.query)
    if "uddg" in query and query["uddg"]:
        href = unquote(query["uddg"][0])
    return href if _real_url(href) else ""


def _strip_tags(value: str) -> str:
    out = []
    skip = False
    for char in value:
        if char == "<":
            skip = True
            continue
        if char == ">":
            skip = False
            continue
        if not skip:
            out.append(char)
    return " ".join("".join(out).split())


def _bash(workspace: Workspace, command: str, allowed: set[str] | None = None) -> dict[str, Any]:
    cleaned = command.strip()
    if not cleaned:
        raise ToolError("command is required")
    for token in BLOCKED_TOKENS:
        if token in cleaned:
            raise ToolError("bash is limited to simple workspace commands")
    stages = [part.strip() for part in cleaned.split("|")]
    if len(stages) > 3:
        raise ToolError("too many pipes")
    parsed: list[list[str]] = []
    for stage in stages:
        try:
            argv = shlex.split(stage)
        except ValueError as exc:
            raise ToolError(f"could not parse command: {exc}") from exc
        if not argv:
            raise ToolError("empty command")
        binary = Path(argv[0]).name
        allowed_commands = allowed if allowed is not None else set(DEFAULT_BASH)
        if binary not in allowed_commands:
            raise ToolError(f"command not allowed: {binary}")
        if binary == "marp":
            return _marp_from_bash(workspace, argv)
        _check_args(workspace, argv[1:])
        parsed.append([binary, *argv[1:]])

    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(workspace.root),
        "LANG": "C.UTF-8",
    }
    try:
        if len(parsed) == 1:
            completed = subprocess.run(
                parsed[0],
                cwd=workspace.root,
                env=env,
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            stdout, stderr, code = completed.stdout, completed.stderr, completed.returncode
        else:
            stdout, stderr, code = _pipeline(parsed, workspace.root, env)
    except subprocess.TimeoutExpired as exc:
        raise ToolError("command timed out") from exc
    return {
        "command": cleaned,
        "exit_code": code,
        "stdout": (stdout or "")[:MAX_OUTPUT],
        "stderr": (stderr or "")[:800],
    }


def _pipeline(stages: list[list[str]], cwd: Path, env: dict[str, str]) -> tuple[str, str, int]:
    previous: subprocess.Popen[str] | None = None
    procs: list[subprocess.Popen[str]] = []
    try:
        for index, argv in enumerate(stages):
            proc = subprocess.Popen(
                argv,
                cwd=cwd,
                env=env,
                stdin=previous.stdout if previous else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if previous and previous.stdout:
                previous.stdout.close()
            procs.append(proc)
            previous = proc
        assert previous is not None
        stdout, stderr = previous.communicate(timeout=4)
        code = previous.returncode or 0
        for proc in procs[:-1]:
            proc.wait(timeout=1)
        return stdout or "", stderr or "", code
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()


def _check_args(workspace: Workspace, args: list[str]) -> None:
    for arg in args:
        if arg.startswith("-"):
            continue
        if arg.startswith("/") or arg.startswith("~") or ".." in Path(arg).parts:
            raise ToolError("bash paths must stay inside the run workspace")
        if "/" in arg or arg.endswith((".md", ".html", ".txt", ".json")):
            workspace.resolve(arg)


def _marp_from_bash(workspace: Workspace, argv: list[str]) -> dict[str, Any]:
    path = "slides.md"
    for arg in argv[1:]:
        if not arg.startswith("-"):
            path = arg
            break
    return _marp(workspace, path, agent_id="bash", round_index=0)


def render_matches_source(workspace: Workspace, tool: str, source: str, rendered: str) -> bool:
    """True when the derived file is exactly the render of the current source."""
    source_path = workspace.root / source
    rendered_path = workspace.root / rendered
    if not source_path.is_file() or not rendered_path.is_file():
        return False
    source_text = source_path.read_text(encoding="utf-8")
    current = rendered_path.read_text(encoding="utf-8")
    if tool == "marp_render":
        expected = render_html(source_text)
    else:
        expected = view_page(source_path.name, source_text)
    return current == expected


def _stable_render(
    workspace: Workspace,
    relative: str,
    rendered_name: str,
    agent_id: str,
    round_index: int,
    render_from_text,
) -> dict[str, Any]:
    path = workspace.resolve(relative)
    if not path.is_file():
        raise ToolError(f"{relative} is missing")
    rendered: dict[str, Any] | None = None
    html = ""
    for _attempt in range(2):
        before = path.read_text(encoding="utf-8")
        html, rendered = render_from_text(before)
        after = path.read_text(encoding="utf-8")
        if after == before:
            break
    else:
        raise ToolError(f"{relative} changed during render")
    if agent_id == "bash":
        (workspace.root / rendered_name).write_text(html, encoding="utf-8")
    else:
        receipt = workspace.write(
            rendered_name,
            html,
            agent_id=agent_id,
            round_index=round_index,
        )
        return {**(rendered or {}), "wrote": receipt}
    return rendered or {}


def _marp(workspace: Workspace, relative: str, agent_id: str, round_index: int) -> dict[str, Any]:
    def render_from_text(markdown: str) -> tuple[str, dict[str, Any]]:
        return render_html(markdown), {
            "markdown_path": Path(relative).name,
            "html_path": "deck.html",
            "slide_count": str(len(split_slides(markdown))),
            "marp": "yes" if is_marp_markdown(markdown) else "partial",
        }

    return _stable_render(workspace, relative, "deck.html", agent_id, round_index, render_from_text)


def _view(workspace: Workspace, relative: str, agent_id: str, round_index: int) -> dict[str, Any]:
    def render_from_text(text: str) -> tuple[str, dict[str, Any]]:
        return view_page(Path(relative).name, text), {
            "source_path": Path(relative).name,
            "html_path": "view.html",
            "view": "yes",
        }

    return _stable_render(workspace, relative, "view.html", agent_id, round_index, render_from_text)


def _python(workspace: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    script = str(args.get("path") or args.get("script") or "").strip()
    if not script:
        raise ToolError("path is required")
    path = workspace.resolve(script)
    if path.suffix != ".py" or not path.is_file():
        raise ToolError("python runs a .py file inside the workspace")
    extra = args.get("args") or []
    if isinstance(extra, str):
        extra = [extra]
    if not isinstance(extra, list) or any(not isinstance(item, str) for item in extra):
        raise ToolError("args must be a list of strings")
    if any(".." in item or item.startswith("/") for item in extra):
        raise ToolError("python args must stay inside the workspace")
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(workspace.root),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        completed = subprocess.run(
            [sys.executable, str(path), *extra],
            cwd=workspace.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolError("python timed out") from exc
    return {
        "path": script,
        "exit_code": completed.returncode,
        "stdout": (completed.stdout or "")[:MAX_OUTPUT],
        "stderr": (completed.stderr or "")[:800],
    }


def _memory_write(workspace: Workspace, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
    key = str(args.get("key") or "").strip()
    value = str(args.get("value") or args.get("note") or "").strip()
    if not key and not value:
        raise ToolError("key or value is required")
    note = f"{note_label(key)}: {value}" if key and value else (value or key)
    # Standalone tool invocations have no swarm action ID. They still need a
    # durable note identity for keyed replacement and stale summary detection.
    from uuid import uuid4
    memory_ref = args.get("_action_ref") or f"local.{uuid4().hex}"
    note += f" [memory:{memory_ref}]"
    from swarm_lab.harness.memory import JOURNAL_LIMIT
    if len(note) > JOURNAL_LIMIT - 512:
        raise ToolError("Journal entry too long. Save full content in a private file and record a short note.")
    prior = current_note(read_memory_file(workspace, agent_id), key) if key and value else None
    updated = update_memory_file(workspace, agent_id, note, round_index=int(args.get("round") or 0))
    return {
        "key": key or "note",
        "stored": True,
        "path": MEMORY_FILE,
        "memory_ref": memory_ref,
        **({"replaces": _memory_refs(prior)[0]} if prior else {}),
        "wrote": {"path": MEMORY_FILE, "revision": True, "bytes": len(updated.encode("utf-8"))},
    }


def _memory_read(workspace: Workspace, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
    text = read_memory_file(workspace, agent_id)
    key = str(args.get("key") or "").strip()
    if key:
        match = current_note(text, key) or next((
            line for line in reversed(text.splitlines()) if key.lower() in line.lower()), None)
        return {"key": key, "value": match, "path": MEMORY_FILE, "memory_refs": _memory_refs(match or "")}
    return {"memory": text, "path": MEMORY_FILE, "memory_refs": _memory_refs(text)}


def _memory_refs(text: str) -> list[str]:
    return re.findall(r" \[memory:([a-z0-9.]+)\]$", text, flags=re.MULTILINE)


def search_handler(**kwargs: Any) -> dict[str, Any]:
    return _web_search(
        str(kwargs["args"].get("query") or ""),
        live_search=bool(kwargs["live_search"]),
        search_fn=kwargs.get("search_fn"),
    )


def list_handler(**kwargs: Any) -> dict[str, Any]:
    workspace: Workspace = kwargs["workspace"]
    return {"files": workspace.list_files(str(kwargs["args"].get("path") or "."))}


def read_handler(**kwargs: Any) -> dict[str, Any]:
    path = str(kwargs["args"].get("path") or "")
    workspace: Workspace = kwargs["workspace"]
    space: SwarmSpace = kwargs["space"]
    try:
        content, provenance = workspace.read_version(path)
    except FileNotFoundError as exc:
        where = "shared context" if workspace is space.shared else "this workspace"
        from swarm_lab.harness.failures import ToolPrecondition
        other_scope = "private" if workspace is space.shared else "shared"
        other = space.agent(kwargs["agent_id"]) if workspace is space.shared else space.shared
        if path in other.list_files():
            raise ToolPrecondition("wrong_workspace", f"{path} is in {other_scope}. "
                                   f"Request it with scope {other_scope}.") from exc
        raise ToolPrecondition("file_missing", f"{path} is not in {where}. "
                               "Do not read it again until someone writes it.") from exc
    offset = kwargs["args"].get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= len(content):
        raise ToolError("offset must be a character position within the file")
    limit = kwargs["args"].get("limit", 12_000)
    if type(limit) is not int or not 1 <= limit <= 12_000:
        raise ToolError("limit must be between 1 and 12000 characters")
    content = content[offset:]
    next_offset = offset + limit if len(content) > limit else None
    if next_offset is not None:
        content = content[:limit] + f"\n…[truncated] Continue fs_read with offset {next_offset}"
    if workspace is space.shared:
        space.mark_seen(kwargs["agent_id"], path)
        if content and (write_id := provenance.get("write_id")):
            space.shared_reads.setdefault(kwargs["agent_id"], {})[path] = write_id
        return {
            "path": path,
            "content": content,
            "author": workspace.last_author(path),
            "version": workspace.version(path),
            **({"next_offset": next_offset} if next_offset is not None else {}),
            **provenance,
        }
    return {"path": path, "content": content, **provenance}


def write_handler(**kwargs: Any) -> dict[str, Any]:
    path = str(kwargs["args"].get("path") or "")
    content = kwargs["args"].get("content")
    if not isinstance(content, str) or not content.strip():
        raise ToolError("fs_write requires nonempty text in args.content alongside path and scope. No file changed.")
    workspace: Workspace = kwargs["workspace"]
    space: SwarmSpace = kwargs["space"]
    holder = space.foreign_claim(kwargs["agent_id"], path)
    if holder:
        raise ToolError(f"{path} is claimed by {holder}")
    if workspace is space.shared:
        record = space.write_shared(
            kwargs["agent_id"],
            path,
            content,
            round_index=kwargs["round_index"],
        )
        return {"wrote": record}
    record = workspace.write(
        path,
        content,
        agent_id=kwargs["agent_id"],
        round_index=kwargs["round_index"],
    )
    return {"wrote": record}


def _private_check(kwargs: dict[str, Any], *, python: bool) -> dict:
    from swarm_lab.harness.local_code import checked_command

    workspace = kwargs["workspace"]
    if workspace is not kwargs["space"].agent(kwargs["agent_id"]):
        raise ToolError("Live code checks require private scope. Read shared data and copy it into your workspace first.")
    args = kwargs["args"]
    if python:
        path = workspace.resolve(str(args.get("path") or ""))
        if path.suffix != ".py" or not path.is_file():
            raise ToolError("Write a private .py script first")
        extra = args.get("args", [])
        if not isinstance(extra, list) or any(not isinstance(value, str) for value in extra):
            raise ToolError("Expected a list of string arguments")
        return {"path": str(path.relative_to(workspace.root)),
                **checked_command(workspace.root, [str(path), *extra], python=True)}
    command = str(args.get("command") or "")
    if any(token in command for token in (*BLOCKED_TOKENS, "|")):
        raise ToolError("Use one read-only command without shell operators")
    argv = shlex.split(command)
    _check_args(workspace, argv[1:])
    return {"command": command, **checked_command(workspace.root, argv)}


def bash_handler(**kwargs: Any) -> dict[str, Any]:
    if kwargs["live_search"]:
        return _private_check(kwargs, python=False)
    scripts = kwargs.get("scripts")
    allowed = set(scripts.commands) if scripts is not None else set(DEFAULT_BASH)
    return _bash(kwargs["workspace"], str(kwargs["args"].get("command") or ""), allowed)


def memory_read_handler(**kwargs: Any) -> dict[str, Any]:
    return _memory_read(kwargs["workspace"], kwargs["agent_id"], kwargs["args"])


def memory_write_handler(**kwargs: Any) -> dict[str, Any]:
    return _memory_write(kwargs["workspace"], kwargs["agent_id"], kwargs["args"])


def marp_handler(**kwargs: Any) -> dict[str, Any]:
    return _marp(
        kwargs["workspace"],
        str(kwargs["args"].get("path") or "slides.md"),
        kwargs["agent_id"],
        kwargs["round_index"],
    )


def view_handler(**kwargs: Any) -> dict[str, Any]:
    return _view(
        kwargs["workspace"],
        str(kwargs["args"].get("path") or "lunchbox.html"),
        kwargs["agent_id"],
        kwargs["round_index"],
    )


def python_handler(**kwargs: Any) -> dict[str, Any]:
    if kwargs["live_search"]:
        return _private_check(kwargs, python=True)
    return _python(kwargs["workspace"], kwargs["args"])


def publish_handler(**kwargs: Any) -> dict[str, Any]:
    path = str(kwargs["args"].get("path") or "")
    holder = kwargs["space"].foreign_claim(kwargs["agent_id"], path)
    if holder:
        raise ToolError(f"{path} is claimed by {holder}")
    record = kwargs["space"].publish(kwargs["agent_id"], path, round_index=kwargs["round_index"])
    return {"wrote": record, "scope": "shared"}


def claim_handler(**kwargs: Any) -> dict[str, Any]:
    key = str(kwargs["args"].get("key") or kwargs["args"].get("path") or "").strip()
    record = kwargs["space"].claim(
        kwargs["agent_id"], key, round_index=kwargs["round_index"], claim_ref=kwargs["args"].get("_action_ref")
    )
    return {"claim": record, "key": record["key"], "holder": record["agent_id"]}


def inspect_handler(**kwargs: Any) -> dict[str, Any]:
    """Open the rendered shared artifact so an agent can compare it with the goal."""
    from swarm_lab.harness.coordination import ARTIFACT_HINTS, shared_text
    from swarm_lab.harness.marp import is_marp_markdown, render_deck

    space: SwarmSpace = kwargs["space"]
    workspace = space.shared
    requested = str(kwargs["args"].get("path") or "").strip()
    source_path = requested
    if not source_path:
        for name in ARTIFACT_HINTS:
            if shared_text(space, name) is not None:
                source_path = name
                break
    if not source_path:
        files = workspace.list_files(".")
        source_path = next((name for name in files if name.endswith((".md", ".html"))), "")
    if not source_path:
        raise ToolError("no shared artifact to inspect")
    source = workspace.resolve(source_path)
    if not source.is_file():
        raise ToolError(f"{source_path} is missing")
    text = source.read_text(encoding="utf-8")
    rendered_path = source_path
    rendered = text
    slide_info = {}
    if is_marp_markdown(text) or source_path in {"slides.md", "deck.md", "presentation.md"}:
        from swarm_lab.harness.presentation import present_deck, visible_text

        slides = present_deck(text)["slides"]
        selected = kwargs["args"].get("slide")
        if selected is not None and (type(selected) is not int or not 1 <= selected <= len(slides)):
            raise ToolError(f"Choose a slide number from 1 through {len(slides)}")
        rendered_path = "deck.html"
        if not render_matches_source(workspace, "marp_render", source_path, rendered_path):
            render_deck(workspace.root, source)
        slide_info = {"slide_count": len(slides), "slide": selected}
        shown = slides[selected - 1:selected] if selected is not None else slides
        rendered = "\n".join(visible_text(slide["html"]) for slide in shown)
    elif source_path.endswith(".html") or source_path == "design.md":
        html_source = source if source_path.endswith(".html") else workspace.resolve("lunchbox.html")
        if html_source.is_file():
            rendered_path = "view.html"
            html_name = source_path if source_path.endswith(".html") else "lunchbox.html"
            if not _render_is_current(workspace, html_name, rendered_path):
                render_view(workspace.root, html_source)
            rendered = (workspace.root / "view.html").read_text(encoding="utf-8")
    plain = rendered if slide_info else _plain_render(rendered)
    space.mark_seen(kwargs["agent_id"], source_path)
    return {
        "path": source_path,
        "rendered_path": rendered_path,
        "source_excerpt": text[:1200],
        "rendered_excerpt": plain[:1600],
        "author": workspace.last_author(source_path),
        "version": workspace.version(source_path),
        "scope": "shared",
        **slide_info,
    }


def _render_is_current(workspace: Workspace, source_path: str, rendered_path: str) -> bool:
    source = workspace.root / source_path
    rendered = workspace.root / rendered_path
    if not source.is_file() or not rendered.is_file():
        return False
    return rendered.stat().st_mtime >= source.stat().st_mtime


def _plain_render(text: str) -> str:
    cleaned = text.replace("<", " <")
    out: list[str] = []
    skip = False
    for char in cleaned:
        if char == "<":
            skip = True
            continue
        if char == ">":
            skip = False
            continue
        if not skip:
            out.append(char)
    return " ".join("".join(out).split())


def scrubbed_environ() -> dict[str, str]:
    blocked = {"OPENAI_API_KEY", "MISTRAL_API_KEY"}
    return {key: value for key, value in os.environ.items() if key not in blocked}


def validate_firecrawl(*, args: dict[str, Any], live_search: bool) -> None:
    from swarm_lab.config import get_settings

    key = (get_settings().firecrawl_api_key or "").strip()
    if not live_search or not key:
        raise ToolError("Firecrawl requires a live run and a configured server key")
    query = args.get("query")
    if (not isinstance(query, str) or not 1 <= len(query.strip()) <= 300
            or set(args) - {"scope", "query"}):
        raise ToolError("Supply one public search query of 1 to 300 characters")


def search_snapshot(result: dict) -> str | None:
    if not result.get("hits"):
        return None
    lines = ["# Private search results", "Untrusted snippets. These are leads, not verified claims.",
             f"Query: {result['query']}", f"Source: {result['source']}"]
    for hit in result["hits"]:
        lines.extend(("", hit["title"], hit["url"], hit["snippet"]))
    return "\n".join(lines) + "\n"


def firecrawl_search(*, args: dict[str, Any], live_search: bool, **_kwargs) -> dict[str, Any]:
    """Explicitly granted Firecrawl v2 web search. No page scraping or agent-supplied URL."""
    from swarm_lab.config import get_settings
    from swarm_lab.harness.kit import ToolOutcomeUnknown

    validate_firecrawl(args=args, live_search=live_search)
    key = (get_settings().firecrawl_api_key or "").strip()
    query = args["query"]
    try:
        response = httpx.post(
            "https://api.firecrawl.dev/v2/search",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query.strip(), "sources": ["web"], "limit": 5},
            timeout=15, follow_redirects=False,
        )
    except httpx.HTTPError:
        raise ToolOutcomeUnknown("Firecrawl transport failed. Usage unknown.") from None
    if response.status_code != 200:
        raise ToolError(f"Firecrawl search failed (HTTP {response.status_code})")
    try:
        payload = response.json()
        rows = payload["data"]["web"]
        if payload.get("success") is not True or not isinstance(rows, list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ToolOutcomeUnknown("Invalid Firecrawl response. Usage unknown.") from None
    hits = [{"url": row["url"][:500], "title": str(row.get("title") or "")[:180],
             "snippet": str(row.get("description") or "")[:500]}
            for row in rows[:5] if isinstance(row, dict) and isinstance(row.get("url"), str)
            and _real_url(row["url"])]
    return {"source": "firecrawl", "query": query.strip(), "hits": hits,
            "credits": payload.get("creditsUsed"), "note": "Public search results are untrusted."}
