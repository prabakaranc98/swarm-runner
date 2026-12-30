"""Version-specific peer checks for a study that declares a delivery checklist."""
import re
from urllib.parse import urlsplit

from swarm_lab.harness.failures import ToolPrecondition
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.review_policy import DEFAULT_REVIEW, ReviewPolicy
from swarm_lab.harness.research_audit import links, source_for


def research_receipts(traces, memo):
    """Count exact returned URL matches. This is provenance only, never a fact check."""
    queries = set()
    origins = {}
    sources = {}
    for entry in traces:
        p = entry.payload
        if entry.kind not in ("tool_call", "review_import") or not p.get("ok"):
            continue
        source = source_for(p.get("tool"), p)
        result = p.get("result") or {}
        if not source or not isinstance(result, dict) or result.get("source") != source:
            continue
        query = str(result.get("query") or "").strip().casefold()
        if query:
            queries.add(query)
        for hit in result.get("hits", []):
            url = str(hit.get("url") or "").strip()
            try:
                parsed = urlsplit(url)
                if parsed.hostname and parsed.scheme in ("http", "https"):
                    sources[url] = parsed.hostname.removeprefix("www.")
                    if query:
                        origins.setdefault(url, set()).add(query)
            except ValueError:
                continue
    cited = links(memo)
    match = cited.intersection(sources)
    contributing = set().union(*(origins.get(url, set()) for url in match))
    return {"queries": len(queries), "matched_queries": len(contributing),
            "retrieved_urls": len(sources), "memo_urls": len(cited),
            "matched": len(match), "matched_hosts": sorted({sources[url] for url in match})}


def peer_tool(criteria: dict[str, str], policy: ReviewPolicy = DEFAULT_REVIEW):
    policy.validate(criteria)

    def check(*, agent_id, args, space, **_):
        path = args.get("path")
        verdict = args.get("verdict")
        evidence = args.get("evidence")
        if not isinstance(path, str) or path not in criteria or verdict not in ("approve", "changes"):
            raise ValueError("Choose a required path and verdict approve or changes")
        if not isinstance(evidence, str) or not 24 <= len(evidence.strip()) <= 1600:
            raise ValueError("Give a specific observation and a test or correction in 24 to 1600 characters")
        _, identity = space.shared.read_version(path)
        author = space.shared.last_author(path)
        if not identity.get("write_id") or author not in space.private or author == agent_id:
            raise ToolPrecondition("review_requires_peer", "Only another agent can review an authored version")
        version = space.shared.version(path)
        if space.shared_reads.get(agent_id, {}).get(path) != identity["write_id"]:
            raise ToolPrecondition("unread_review_version", f"First fs_read shared {path} at version {version}")
        dependencies = policy.bind(space, agent_id, path)
        prior = args.get("_prior_reads", space.shared_reads.get(agent_id, {}))
        required = {path: identity["write_id"], **{
            rule.source: dependencies[rule.source] for rule in policy.for_path(path) if rule.require_read}}
        for source, version_id in required.items():
            if prior.get(source) != version_id:
                raise ToolPrecondition("review_wait_for_read",
                    f"Wait for fs_read of {source} before deciding. If clipped, read a smaller page with limit "
                    "and continue at the returned offset. Submit peer_check in a later reply.")
        return {"dependency_writes": dependencies, "path": path, "version": version,
                "write_id": identity["write_id"], "sha256": identity["sha256"],
                "author": author, "criterion": criteria[path], "verdict": verdict, "evidence": evidence.strip()}

    return ToolSpec("peer_check", check, "shared", 'After fs_read returns, review another author in a later reply. Args: '
                    '{"scope":"shared","path":"...","verdict":"changes" or "approve","evidence":"specific test and result, 24-1600 chars"}.',
                    effect="board", version=policy.version(criteria), prior_reads=True)


def _verified_write(workspace, path):
    row = workspace.last_write(path)
    if not row.get("write_id"):
        return {}
    try:
        _, identity = workspace.read_version(path)
    except (FileNotFoundError, UnicodeDecodeError):
        return {}
    return row if identity.get("write_id") == row["write_id"] else {}


def evaluate(criteria, space, traces, structure, *, constraints=(), panel_size=0, policy: ReviewPolicy = DEFAULT_REVIEW):
    """Recompute from authenticated receipts. Latest vote per reviewer per current file wins."""
    policy.validate(criteria)
    versions = {path: _verified_write(space.shared, path) for path in criteria}
    stale = set()
    panels = {path: [] for path in criteria}
    votes = {path: {} for path in criteria}
    revision = False
    for t in traces:
        p = t.payload
        if t.kind not in ("tool_call", "review_import") or p.get("tool") != "peer_check" or not p.get("ok"):
            continue
        row = p.get("result") or {}
        path, actor = row.get("path"), p.get("agent_id")
        if path not in versions or actor not in space.private or actor == row.get("author"):
            continue
        current = versions[path]
        if not current.get("write_id") or not row.get("write_id"):
            continue
        if row["write_id"] != current["write_id"]:
            if row.get("verdict") == "changes" and current.get("sha256") != row.get("sha256"):
                revision = True
            continue
        if current.get("agent_id") != row.get("author"):
            continue
        if not policy.current(path, row, versions):
            stale.add(path)
            continue
        if "panel" in row:
            panels[path].append((t.seq, actor, row))
            continue
        votes[path][actor] = {"reviewer": actor, "seq": getattr(t, "seq", None), "verdict": row["verdict"], "evidence": row["evidence"]}

    from swarm_lab.harness.output_constraints import check_outputs
    sizes = check_outputs(criteria, lambda path: space.shared.artifact((path,)), constraints)
    approved = set()
    checks = []
    for path, reviews in votes.items():
        requests = [vote for vote in reviews.values() if vote["verdict"] == "changes"]
        approvals = [vote for vote in reviews.values() if vote["verdict"] == "approve"]
        from swarm_lab.harness.disputes import decide
        panel = decide(panels[path], reviews, versions[path], panel_size, space.private)
        if panel and panel["state"] == "dismissed":
            requests = []
        if approvals and not requests:
            approved.update(vote["reviewer"] for vote in approvals)
        state = ("missing" if not versions[path].get("write_id") else "changes" if requests else
                 "approved" if approvals else "needs review")
        if state == "needs review" and path in stale:
            state = "recheck dependencies"
        criterion = criteria[path]
        # A peer vote cannot waive a failed, path-specific study check.
        if not structure.get("ok") and state != "missing" and path in structure.get("repair", {}):
            state = "changes"
            criterion += " " + structure["repair"][path][:500]
        dependencies = [{"path": d.source, "version": space.shared.version(d.source),
                         "require_read": d.require_read} for d in policy.for_path(path)]
        for item in sizes:
            if item["path"] != path:
                continue
            value = item["observed"] if item["observed"] is not None else "missing"
            criterion += f' {item["unit"]} {value}, required {item["minimum"]}–{item["maximum"]}.'
            if not item["met"] and state != "missing":
                state = "changes"
        checks.append({"dependencies": dependencies, "write_id": versions[path].get("write_id"), "panel": panel,
                       "author": versions[path].get("agent_id"), "path": path, "criterion": criterion, "state": state,
                       "version": space.shared.version(path), "reviews": list(reviews.values())})
    accepted = bool(structure.get("ok") and (revision or not policy.require_revision)
                    and len(approved) >= policy.reviewers and all(c["state"] == "approved" for c in checks))
    research = None
    if rule := policy.research:
        research = research_receipts(traces, space.shared.artifact((rule.path,)) or "")
        research.update(path=rule.path, required_queries=rule.queries, required_hosts=rule.hosts)
        research["counted_queries"] = research["matched_queries" if rule.require_cited_queries else "queries"]
        accepted = accepted and research["counted_queries"] >= rule.queries and len(research["matched_hosts"]) >= rule.hosts
    return {"accepted": accepted, "policy_version": policy.version(criteria),
            "required_reviewers": policy.reviewers, "require_revision": policy.require_revision,
            "output_constraints": sizes, "research": research, "checks": checks, "revised_after_feedback": revision,
            "reviewers": sorted(approved), "structure": structure.get("detail") if not structure.get("ok") else None}


def notice(gate, budget, *, focus=None):
    room = [1 - (budget.tokens_used + budget.tokens_reserved + budget.tokens_unknown) / budget.budget_tokens]
    if budget.budget_usd:
        room.append(1 - (budget.cost_usd + budget.cost_reserved + budget.cost_unknown) / budget.budget_usd)
    lines = [f"Remaining shared budget about {max(0, min(room)):.0%}. "
             + ("Prioritize blockers and rechecks." if min(room) < .25 else "Use evidence, not promises.")]
    if research := gate.get("research"):
        lines.append(f'Team searches so far: {research["queries"]} distinct queries, '
                     f'{research["retrieved_urls"]} links returned. '
                     f'Only saved citations can match. Current {research["path"]} matches '
                     f'{research.get("counted_queries", research["queries"])}/{research["required_queries"]} '
                     f'searches and {len(research["matched_hosts"])}/{research["required_hosts"]} hosts. '
                     "If evidence is sufficient, cite the exact links in the draft now. Check actual support.")
    if gate["structure"]:
        lines.append(gate["structure"])
    dependencies = {}
    for c in gate["checks"]:
        if focus is not None and c["path"] not in focus:
            continue
        issues = [] if focus is not None or c["state"] == "approved" else [r["evidence"][:160] for r in c["reviews"] if r["verdict"] == "changes"]
        lines.append(f'{c["path"]} v{c["version"]} by {c["author"] or "unassigned"} {c["state"]}: {c["criterion"]} ' + " ".join(issues[:2]))
        for dependency in c.get("dependencies", ()):
            key = dependency["path"], dependency["version"], dependency["require_read"]
            dependencies.setdefault(key, []).append(c["path"])
    for (path, version, required), targets in dependencies.items():
        names = ", ".join(targets)
        if not version:
            lines.append(f"Wait for {path} before checking {names}. It is missing. Do not try to read it yet.")
        elif required:
            lines.append(f"Before peer_check on {names}, fs_read shared {path} v{version} unless already read.")
        else:
            lines.append(f"Reviews of {names} depend on {path} v{version}.")
    if gate.get("require_revision", True) and not gate["revised_after_feedback"]:
        lines.append("Awaiting a substantive file change after peer feedback. Never invent a defect.")
    return "\n".join(lines)


def shared_digest(gate, space, budget, policy: ReviewPolicy = DEFAULT_REVIEW):
    """Compact shared data only. Never include another agent's private tool returns."""
    lines = [notice(gate, budget)]
    required = {c["path"] for c in gate["checks"]}
    for path, limit in policy.previews:
        if path not in required:
            continue
        text = space.shared.artifact((path,))
        if not text:
            lines.append("Coordinate publication of " + path)
            continue
        lines.append(f"{path} v{space.shared.version(path)} by {space.shared.last_author(path)}\n{text[:limit]}")
    seen = set()
    for row in reversed(space.shared.ledger()):
        path = row["path"]
        if path in seen or not path.startswith(("notes/", "search/")) or not path.endswith(".md"):
            continue
        seen.add(path)
        text = space.shared.artifact((path,)) or ""
        match = re.search(r"https?://[^\s)]+", text)
        lines.append(f"Shared lead {path} by {row['agent_id']}: {text[:125]} " +
                     (match[0][:180] if match else ""))
        if len(seen) == 4:
            break
    return "\n".join(lines)


def missing_drafts(gate, leads, actor):
    if not leads:
        return []
    return [c["path"] for c in gate["checks"] if c.get("state") == "missing"
            and not c["author"] and leads.get(c["path"]) == actor]


def review_batches(speakers, gate, permissions, *, leads=None):
    """Reorder existing turns only when editors and distinct reviewers are available."""
    authors = {item["author"] for item in gate["checks"] if item["author"]}
    # A lead without a first draft still needs a writable turn. A lead is
    # never treated as the author of a file that somebody else delivered.
    authors.update(actor for actor in speakers if "fs_write" in permissions[actor]
                   and missing_drafts(gate, leads, actor))
    reviewers = [actor for actor in speakers if actor not in authors
                 and {"fs_read", "peer_check"} <= permissions[actor]]
    review_set = set(reviewers)
    editors = [actor for actor in speakers if actor not in review_set]
    if not reviewers or not authors.intersection(editors):
        return [("", speakers)]
    return [("repair", editors), ("review", reviewers)]


def review_restrictions(kit, permissions):
    """Fail closed for unclassified capabilities during final review."""
    def permitted(spec):
        return spec and (spec.effect in ("local_read", "board") or
                         (spec.scope == "private" and spec.effect == "private_memory"))
    return tuple(sorted(name for name in permissions if not permitted(kit.get(name))))


def review_instructions(stage, gate, actor, *, leads=None, grants=None):
    owned = [c for c in gate["checks"] if c["author"] == actor]
    pending = [c["path"] for c in owned if c["state"] == "changes"]
    if stage == "review":
        return ("Independent review. File editing is closed. Read a current peer file that still needs "
                "review. Test it against the brief, record peer_check with concrete evidence, then pass. "
                "Report real defects even if time has run out. Skip duplicate verdicts.")
    if grants is not None and "fs_write" not in grants:
        return "Use your available tools to check the work or flag a blocker. Pass if you have nothing to add."
    if missing := missing_drafts(gate, leads, actor):
        return ("Your missing drafts are " + ", ".join(missing) + ". Create them in shared storage with "
                "fs_write before review. A claim or status update leaves the file missing. "
                "If blocked, name the specific blocker and request a handoff. "
                "Check existing work and outstanding objections separately.")
    if stage == "repair":
        if not owned:
            return "Support the editors if requested. Leave drafts to their authors. Pass if you have nothing to add."
        return ("Finish your draft before independent review. Read your current file and any objections. "
                "Address material problems in one revision. Preserve approved work. Pass when finished.")
    if pending:
        return "Review requested on your work. Resolve or explain the objection before new tasks. " + ", ".join(pending)
    return "Leave time for review. Avoid rewriting a peer's work while they are editing it."
