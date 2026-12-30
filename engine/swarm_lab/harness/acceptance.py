"""Version-specific peer checks for a study that declares a delivery checklist."""
import re
from urllib.parse import urlsplit

from swarm_lab.harness.failures import ToolPrecondition
from swarm_lab.harness.kit import ToolSpec


def research_receipts(traces, memo):
    """Count exact returned URL matches. This is provenance only, never a fact check."""
    queries = set()
    sources = {}
    for entry in traces:
        p = entry.payload
        if entry.kind not in ("tool_call", "review_import") or p.get("tool") not in {"web_search", "firecrawl_search"} or not p.get("ok"):
            continue
        result = p.get("result") or {}
        if result.get("source") not in {"web", "firecrawl"}:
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
            except ValueError:
                continue
    cited = {url.rstrip(".,;:") for url in re.findall(r'https?://[^\s<>"\]\)]+', memo)}
    match = cited.intersection(sources)
    return {"queries": len(queries), "retrieved_urls": len(sources), "memo_urls": len(cited),
            "matched": len(match), "matched_hosts": sorted({sources[url] for url in match})}



def peer_tool(criteria: dict[str, str]):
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
        if space.seen_version(agent_id, path) != version:
            raise ToolPrecondition("unread_review_version", f"First fs_read shared {path} at version {version}")
        basis = None
        if "decision.md" in criteria and path not in {"plan.md", "decision.md"}:
            basis = space.shared.last_write("decision.md").get("write_id")
            if not basis or space.seen_version(agent_id, "decision.md") != space.shared.version("decision.md"):
                raise ToolPrecondition("unread_dependency", "Read the current shared decision.md before reviewing a dependent file")
        cast = None
        if "cast.px" in criteria and path.startswith("shot-"):
            cast = space.shared.last_write("cast.px").get("write_id")
            if not cast:
                raise ValueError("Wait until cast.px is shared before reviewing a shot")
        return {"cast_write_id": cast, "decision_write_id": basis, "path": path, "version": version, "write_id": identity["write_id"], "sha256": identity["sha256"],
                "author": author, "criterion": criteria[path], "verdict": verdict, "evidence": evidence.strip()}

    return ToolSpec("peer_check", check, "shared", 'After fs_read, review another author. Args: '
                    '{"scope":"shared","path":"...","verdict":"changes" or "approve","evidence":"specific test and result, 24-1600 chars"}.',
                    effect="board")


def evaluate(criteria, space, traces, structure, *, constraints=(), panel_size=0):
    """Recompute from authenticated receipts. Latest vote per reviewer per current file wins."""
    versions = {path: space.shared.last_write(path) for path in criteria}
    positions = {row.get("write_id"): i for i, row in enumerate(space.shared.ledger())}
    basis = versions.get("decision.md", {}).get("write_id")
    cast = versions.get("cast.px", {}).get("write_id")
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
        if path not in {"plan.md", "decision.md"} and basis and row.get("decision_write_id") != basis:
            continue
        if cast and path.startswith("shot-") and row.get("cast_write_id") != cast:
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
        if (basis and path not in {"plan.md", "decision.md"} and state == "needs review"
                and positions.get(versions[path].get("write_id"), -1) < positions.get(basis, -1)):
            state = "recheck against newer decision"
        criterion = criteria[path]
        for item in sizes:
            if item["path"] != path:
                continue
            value = item["observed"] if item["observed"] is not None else "missing"
            criterion += f' {item["unit"]} {value}, required {item["minimum"]}–{item["maximum"]}.'
            if not item["met"] and state != "missing":
                state = "changes"
        checks.append({"write_id": versions[path].get("write_id"), "panel": panel,
                       "author": versions[path].get("agent_id"), "path": path, "criterion": criterion, "state": state,
                       "version": space.shared.version(path), "reviews": list(reviews.values())})
    accepted = bool(structure.get("ok") and revision and len(approved) >= 2
                    and all(c["state"] == "approved" for c in checks))
    research = None
    if "strategy.md" in criteria:
        research = research_receipts(traces, space.shared.artifact(("strategy.md",)) or "")
        accepted = accepted and research["queries"] >= 2 and len(research["matched_hosts"]) >= 2
    return {"accepted": accepted, "output_constraints": sizes, "research": research, "checks": checks, "revised_after_feedback": revision,
            "reviewers": sorted(approved), "structure": structure.get("detail") if not structure.get("ok") else None}


def notice(gate, budget, *, focus=None):
    room = [1 - (budget.tokens_used + budget.tokens_reserved + budget.tokens_unknown) / budget.budget_tokens]
    if budget.budget_usd:
        room.append(1 - (budget.cost_usd + budget.cost_reserved + budget.cost_unknown) / budget.budget_usd)
    lines = [f"Remaining shared budget about {max(0, min(room)):.0%}. "
             + ("Prioritize blockers and rechecks." if min(room) < .25 else "Use evidence, not promises.")]
    if research := gate.get("research"):
        lines.append(f'{research["queries"]} distinct web queries. Strategy cites {len(research["matched_hosts"])} '
                     "retrieved hosts. Need 2 different searches and 2 sources from different hosts. Check actual support.")
    if gate["structure"]:
        lines.append(gate["structure"])
    for c in gate["checks"]:
        if focus is not None and c["path"] not in focus:
            continue
        issues = [] if focus is not None or c["state"] == "approved" else [r["evidence"][:160] for r in c["reviews"] if r["verdict"] == "changes"]
        lines.append(f'{c["path"]} v{c["version"]} by {c["author"] or "unassigned"} {c["state"]}: {c["criterion"]} ' + " ".join(issues[:2]))
    if not gate["revised_after_feedback"]:
        lines.append("Awaiting a substantive file change after peer feedback. Never invent a defect.")
    return "\n".join(lines)


def shared_digest(gate, space, budget):
    """Compact shared data only. Never include another agent's private tool returns."""
    lines = [notice(gate, budget)]
    required = {c["path"] for c in gate["checks"]}
    for path, limit in [("plan.md", 850), ("decision.md", 1100), ("pitch.md", 1200), ("story.md", 1600), ("cast.px", 2400)]:
        if path not in required:
            continue
        text = space.shared.artifact((path,))
        if not text:
            lines.append("Coordinate publication of " + path)
            continue
        lines.append(f"{path} v{space.shared.version(path)} by {space.shared.last_author(path)}\n{text[:limit]}")
        if path == "decision.md":
            lines.append("Use this decision for every output. If your file is missing, write it now.")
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

def review_batches(speakers, gate, permissions):
    """Reorder existing turns only when editors and distinct reviewers are available."""
    authors = {item["author"] for item in gate["checks"] if item["author"]}
    reviewers = [actor for actor in speakers if actor not in authors
                 and {"fs_read", "peer_check"} <= permissions[actor]]
    review_set = set(reviewers)
    editors = [actor for actor in speakers if actor not in review_set]
    if not reviewers or not authors.intersection(editors):
        return [("", speakers)]
    return [("repair", editors), ("review", reviewers)]


def review_restrictions(kit, permissions):
    """Fail closed for unclassified capabilities during final review."""
    return tuple(sorted(name for name in permissions
                        if not (spec := kit.get(name)) or spec.effect not in ("local_read", "board")))


def review_instructions(stage, gate, actor):
    owned = [c for c in gate["checks"] if c["author"] == actor]
    pending = [c["path"] for c in owned if c["state"] == "changes"]
    if stage == "review":
        return ("Independent review. File editing is closed. Read a current peer file that still needs "
                "review. Test it against the brief, record peer_check with concrete evidence, then pass. "
                "Report real defects even if time has run out. Skip duplicate verdicts.")
    if stage == "repair":
        return ("Finish your draft before independent review. Read your current file and any objections. "
                "Address material problems in one revision. Preserve approved work. Pass when finished.")
    if pending:
        return "Review requested on your work. Resolve or explain the objection before new tasks. " + ", ".join(pending)
    return "Leave time for review. Avoid rewriting a peer's work while they are editing it."
