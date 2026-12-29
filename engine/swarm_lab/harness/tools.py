from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path
from typing import Any

import httpx

from collections.abc import Callable

from swarm_lab.harness.marp import render_deck
from swarm_lab.harness.workspace import SwarmSpace, Workspace

SearchFn = Callable[[str], list[dict[str, str]]]

ALLOWED_BASH = {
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
) -> dict[str, Any]:
    name = (tool or "").strip()
    try:
        if name == "web_search":
            result = _web_search(
                str(args.get("query") or ""),
                live_search=live_search,
                search_fn=search_fn,
            )
        elif name == "fs_list":
            result = {"files": workspace.list_files(str(args.get("path") or "."))}
        elif name == "fs_read":
            path = str(args.get("path") or "")
            result = {"path": path, "content": workspace.read(path)}
        elif name == "fs_write":
            record = workspace.write(
                str(args.get("path") or ""),
                str(args.get("content") or ""),
                agent_id=agent_id,
                round_index=round_index,
            )
            result = {"wrote": record}
        elif name == "bash":
            result = _bash(workspace, str(args.get("command") or ""))
        elif name == "memory_write":
            result = _memory_write(workspace, agent_id, args)
        elif name == "memory_read":
            result = _memory_read(workspace, agent_id, args)
        elif name == "marp_render":
            result = _marp(workspace, str(args.get("path") or "slides.md"), agent_id, round_index)
        elif name == "publish":
            raise ToolError("publish needs the swarm space")
        else:
            raise ToolError(f"unknown tool: {name}")
        return {"ok": True, "tool": name, "result": result}
    except (ToolError, ValueError, FileNotFoundError, OSError) as exc:
        return {"ok": False, "tool": name, "error": str(exc)}


def run_agent_tool(
    space: SwarmSpace,
    *,
    agent_id: str,
    round_index: int,
    tool: str,
    args: dict[str, Any],
    live_search: bool,
    search_fn: SearchFn | None = None,
) -> dict[str, Any]:
    name = (tool or "").strip()
    scope = str(args.get("scope") or "private").strip().lower()
    if scope not in {"private", "shared"}:
        return {"ok": False, "tool": name, "error": "scope must be private or shared"}
    workspace = space.shared if scope == "shared" else space.agent(agent_id)
    if name == "publish":
        try:
            path = str(args.get("path") or "")
            record = space.publish(agent_id, path, round_index=round_index)
            return {"ok": True, "tool": name, "result": {"wrote": record, "scope": "shared"}}
        except (ValueError, FileNotFoundError, OSError) as exc:
            return {"ok": False, "tool": name, "error": str(exc)}
    if name in {"fs_list", "fs_read", "fs_write", "bash", "marp_render"}:
        outcome = run_tool(
            workspace,
            agent_id=agent_id,
            round_index=round_index,
            tool=name,
            args=args,
            live_search=live_search,
            search_fn=search_fn,
        )
        if outcome.get("ok") and isinstance(outcome.get("result"), dict):
            outcome["result"]["scope"] = scope
        return outcome
    return run_tool(
        space.agent(agent_id),
        agent_id=agent_id,
        round_index=round_index,
        tool=name,
        args=args,
        live_search=live_search,
        search_fn=search_fn,
    )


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


def _bash(workspace: Workspace, command: str) -> dict[str, Any]:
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
        if binary not in ALLOWED_BASH:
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


def _memory_write(workspace: Workspace, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
    key = str(args.get("key") or "").strip()
    if not key:
        raise ToolError("key is required")
    data = workspace.memory_load(agent_id)
    data[key] = str(args.get("value") or "")
    workspace.memory_save(agent_id, data)
    return {"key": key, "stored": True}


def _memory_read(workspace: Workspace, agent_id: str, args: dict[str, Any]) -> dict[str, Any]:
    data = workspace.memory_load(agent_id)
    key = str(args.get("key") or "").strip()
    if key:
        return {"key": key, "value": data.get(key)}
    return {"memory": data}


def scrubbed_environ() -> dict[str, str]:
    blocked = {"OPENAI_API_KEY", "MISTRAL_API_KEY"}
    return {key: value for key, value in os.environ.items() if key not in blocked}
