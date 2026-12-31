"""One bounded, agent-authored plan. File receipts are assigned only by the host."""
from contextlib import closing
import json

from swarm_lab.harness.agent_store import AgentStore
from swarm_lab.harness.failures import ToolPrecondition
from swarm_lab.harness.kit import ToolSpec


def current_write(shared, path):
    try:
        _, identity = shared.read_version(path)
    except (OSError, ValueError):
        return None
    return identity.get("write_id")


def verified_sources(space, agent_id, prior, paths, *, code):
    sources = {}
    reads = space.shared_reads.get(agent_id, {})
    for path in paths:
        write = reads.get(path)
        if not write or prior.get(path) != write or current_write(space.shared, path) != write:
            raise ToolPrecondition(code, f"First fs_read shared {path} and wait for its result")
        sources[path] = write
    return sources


def project_plan(saved, shared, *, current_round=None):
    """Never present an invalidated question or proposed action as current."""
    revision, body = saved["revision"], saved["body"]
    if not revision:
        return None
    sources = body.get("sources", {})
    changed = [path for path, write in sources.items() if current_write(shared, path) != write]
    prior = bool(current_round and current_round > saved["round"] and not sources)
    state = "retired" if not body else "stale" if changed else "unverified" if prior else "current"
    header = f"Private plan revision {revision} ({state}, round {saved['round']})."
    if changed:
        text = (header + " Prior contents withheld. Changed shared sources: " +
                json.dumps(changed, ensure_ascii=False) +
                ". Reopen changed sources with fs_read, then reconsider and update or retire your plan.")
    elif prior and body:
        text = (header + " No source versions were attached. Your earlier objective was "
                + json.dumps(body["objective"], ensure_ascii=False)
                + ". The old next step may already be complete. Use the latest evidence and assignment. "
                "Update the plan if still needed, or retire it.")
    elif body:
        data = {**body, "sources": list(sources)}
        text = header + " Your working notes, subject to the current goal: " + json.dumps(data, ensure_ascii=False)
    else:
        text = header
    return text, dict(revision=revision, state=state, source_round=saved["round"],
                      sources=len(sources), changed=len(changed))


def _parse_body(args):
    if set(args) - {"scope", "revision", "objective", "question", "next", "sources", "retire"}:
        raise ValueError("Use revision, objective, question, next and optional sources, or revision and retire")
    if args.get("retire") is True:
        if set(args) - {"scope", "revision", "retire"}:
            raise ValueError("Retire with only revision and retire=true")
        return {}
    if "retire" in args and args["retire"] is not False:
        raise ValueError("retire must be a boolean")
    body = {}
    for field in ("objective", "question", "next"):
        value = args.get(field)
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 160:
            raise ValueError(f"Supply {field} as 1 to 160 characters of text")
        body[field] = " ".join(value.split())
    return body


def update_plan(*, space, workspace, agent_id, args, round_index, **_):
    if workspace is not space.agent(agent_id):
        raise ValueError("A plan belongs to its own private workspace")
    args = dict(args)
    prior = args.pop("_prior_reads", {})
    expected = args.get("revision", 0)
    body = _parse_body(args)
    with closing(AgentStore(workspace.root / "agent.sqlite")) as store:
        saved = store.plan()
        if type(expected) is not int or expected != saved["revision"]:
            raise ToolPrecondition("plan_conflict", f"Use current plan revision {saved['revision']}")
        old = saved["body"].get("sources", {})
        changed = [path for path, write in old.items() if current_write(space.shared, path) != write]
        if body:
            paths = args.get("sources", list(old))
            if (not isinstance(paths, list) or len(paths) > 4 or
                    any(not isinstance(p, str) or not 1 <= len(p) <= 120 for p in paths)):
                raise ValueError("sources must be a list of up to four short shared file paths")
            if old.keys() - set(paths):
                raise ToolPrecondition("plan_sources", "Keep existing sources or retire this plan before changing focus")
            body["sources"] = verified_sources(space, agent_id, prior, paths, code="plan_unread")
            if saved["body"] == body:
                raise ToolPrecondition("plan_unchanged", "Plan already current. Continue working or pass.")
        elif not saved["body"]:
            raise ToolPrecondition("plan_empty", "No active plan to retire")
        if not store.replace_plan(expected, round_index, body):
            raise ToolPrecondition("plan_conflict", "Plan changed. Check the current revision before updating.")
    return dict(revision=expected + 1, status="current" if body else "retired",
                dependency_writes=body.get("sources", {}), replaced_stale=bool(changed))


PLAN_TOOL = ToolSpec(
    "plan_update", update_plan, "private",
    "Replace your private plan. Use revision, objective, question, next and optional sources (shared paths).",
    effect="private_memory", default_enabled=False, prior_reads=True,
)
