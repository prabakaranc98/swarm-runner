from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from collections.abc import Callable

from swarm_lab.harness.marp import render_deck
from swarm_lab.harness.memory import MEMORY_FILE, read_memory_file, update_memory_file
from swarm_lab.harness.view import render_view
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
    scope = str(args.get("scope") or ("shared" if name == "publish" else "private")).strip().lower()
    if scope not in {"private", "shared"}:
        return {"ok": False, "tool": name, "error": "scope must be private or shared"}
    workspace = space.shared if scope == "shared" else space.agent(agent_id)
    active = kit or default_kit()
    spec = active.get(name)
    if spec is not None and spec.scope not in {"either", scope} and name != "publish":
        return {"ok": False, "tool": name, "error": f"{name} cannot use {scope} scope"}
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
    if live_search:
        hits = _live_search(cleaned)
        if hits:
            source = "web"
    if not hits and search_fn is not None:
        hits = search_fn(cleaned)
        source = "briefing"
    return {"query": cleaned, "source": source, "hits": hits}


def _live_search(query: str) -> list[dict[str, str]]:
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
    text = response.text
    hits: list[dict[str, str]] = []
    # DuckDuckGo HTML uses result__a anchors; keep parsing conservative.
    marker = 'class="result__a"'
    start = 0
    while len(hits) < 4:
        index = text.find(marker, start)
        if index < 0:
            break
        href_at = text.rfind("href=", 0, index)
        title_start = text.find(">", index)
        title_end = text.find("</a>", title_start)
        if href_at < 0 or title_start < 0 or title_end < 0:
            break
        href = text[href_at + 5 : index].strip().strip('"').strip("'")
        title = _strip_tags(text[title_start + 1 : title_end])
        snippet_at = text.find('class="result__snippet"', title_end)
        snippet = ""
        if snippet_at > 0:
            snip_start = text.find(">", snippet_at)
            snip_end = text.find("</", snip_start)
            if snip_start > 0 and snip_end > snip_start:
                snippet = _strip_tags(text[snip_start + 1 : snip_end])
        if title:
            hits.append({"title": title, "snippet": snippet, "url": href[:300]})
        start = title_end + 4
    return hits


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


def _marp(workspace: Workspace, relative: str, agent_id: str, round_index: int) -> dict[str, Any]:
    path = workspace.resolve(relative)
    if not path.is_file():
        raise ToolError(f"{relative} is missing")
    rendered = render_deck(workspace.root, path)
    html_path = workspace.root / "deck.html"
    if html_path.is_file() and agent_id != "bash":
        workspace.write(
            "deck.html",
            html_path.read_text(encoding="utf-8"),
            agent_id=agent_id,
            round_index=round_index,
        )
    return rendered


def _view(workspace: Workspace, relative: str, agent_id: str, round_index: int) -> dict[str, Any]:
    path = workspace.resolve(relative)
    if not path.is_file():
        raise ToolError(f"{relative} is missing")
    rendered = render_view(workspace.root, path)
    html_path = workspace.root / "view.html"
    if html_path.is_file():
        workspace.write(
            "view.html",
            html_path.read_text(encoding="utf-8"),
            agent_id=agent_id,
            round_index=round_index,
        )
    return rendered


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
    note = f"{key}: {value}" if key and value else (value or key)
    updated = update_memory_file(workspace, agent_id, note, round_index=int(args.get("round") or 0))
    return {"key": key or "note", "stored": True, "path": MEMORY_FILE, "wrote": {"path": MEMORY_FILE, "revision": True, "bytes": len(updated)}}


def _memory_read(workspace: Workspace, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
    text = read_memory_file(workspace, agent_id)
    key = str(args.get("key") or "").strip()
    if key:
        match = next((line for line in reversed(text.splitlines()) if key.lower() in line.lower()), None)
        return {"key": key, "value": match, "path": MEMORY_FILE}
    return {"memory": text, "path": MEMORY_FILE}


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
    return {"path": path, "content": kwargs["workspace"].read(path)}


def write_handler(**kwargs: Any) -> dict[str, Any]:
    record = kwargs["workspace"].write(
        str(kwargs["args"].get("path") or ""),
        str(kwargs["args"].get("content") or ""),
        agent_id=kwargs["agent_id"],
        round_index=kwargs["round_index"],
    )
    return {"wrote": record}


def bash_handler(**kwargs: Any) -> dict[str, Any]:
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
    return _python(kwargs["workspace"], kwargs["args"])


def publish_handler(**kwargs: Any) -> dict[str, Any]:
    path = str(kwargs["args"].get("path") or "")
    record = kwargs["space"].publish(kwargs["agent_id"], path, round_index=kwargs["round_index"])
    return {"wrote": record, "scope": "shared"}


def scrubbed_environ() -> dict[str, str]:
    blocked = {"OPENAI_API_KEY", "MISTRAL_API_KEY"}
    return {key: value for key, value in os.environ.items() if key not in blocked}
