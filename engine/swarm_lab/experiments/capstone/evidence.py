"""Measure the selected deck version against source receipts available when it was written."""
from datetime import date

from swarm_lab.harness.marp import source_links, split_slides
from swarm_lab.experiments.artifact_review import deck_checks

CRITERIA = {path: "Challenge the most important omission and check the dates, claims and forecasts against sources."
            for path in ("slides.md", "deck.md", "presentation.md")}


def coverage(markdown, identity, traces):
    """Search hits can establish retrieval. Only dated source records establish publication quarters."""
    selected = next((t for t in traces if t.kind == "file_write" and t.payload.get("scope") == "shared"
                     and identity.get("write_id") and all(t.payload.get(k) == identity.get(k)
                     for k in ("write_id", "sha256", "path"))), None)
    links = source_links(markdown)
    seen, dated, reviews = set(), {}, {}
    if selected:
        for t in traces:
            p = t.payload
            if t.kind != "tool_call" or not p.get("ok"):
                continue
            r = p.get("result") or {}
            if t.seq > selected.seq:
                if (p.get("tool") == "peer_check" and p.get("agent_id") != selected.payload.get("agent_id")
                        and all(r.get(k) == identity.get(k) for k in ("write_id", "sha256", "path"))):
                    reviews[p["agent_id"]] = r.get("verdict")
                continue
            if p.get("tool") == "source_reference" and r.get("reference"):
                ref = r["reference"]
                seen.add(ref["url"])
                try:
                    pub = date.fromisoformat(ref["published"])
                except (KeyError, TypeError, ValueError):
                    continue
                if pub.year == 2026 and ref["url"] in links:
                    dated[ref["url"]] = pub.month
            elif p.get("tool") in {"web_search", "firecrawl_search"} and r.get("source") in {"web", "firecrawl"}:
                seen.update(h.get("url") for h in r.get("hits", []))
    quarters = sorted({(month-1)//3 + 1 for month in dated.values()})
    missing = sorted(set(range(1, 5)) - set(quarters))
    matched = links & seen
    evidence_slides = sum(bool(source_links(slide) & dated.keys()) for slide in split_slides(markdown))
    dates_ok = not missing and 12 in dated.values() and evidence_slides >= 4
    peers_ok = "approve" in reviews.values() and "changes" not in reviews.values()
    checks = [
        {"label": "Retrieved before this draft", "met": bool(links) and links == matched,
         "detail": f"{len(matched)} of {len(links)} distinct Markdown links match earlier web or pinned receipts. "
                   "URL matches alone cannot verify claims."},
        {"label": "2026 publication coverage", "met": dates_ok,
         "detail": f"Dated pinned sources on {evidence_slides} slides. Missing quarters: {missing or 'none'}. "
                   f"December included: {12 in dated.values()}. Check event dates separately."},
        {"label": "Current peer review", "met": peers_ok,
         "detail": f"{list(reviews.values()).count('approve')} approvals, "
                   f"{list(reviews.values()).count('changes')} unresolved requests. Review the exact current version."},
    ]
    return checks


def evidence_gate(space, plugin, traces):
    row = plugin.canonical_artifact(space)
    text = row.get("text") or ""
    checks = coverage(text, row, traces) + deck_checks(text)
    return [check for check in checks if not check["met"]]


def note_checks(space, ledger, traces):
    """Measure links before exposing public research excerpts in the automatic digest."""
    from hashlib import sha256
    from swarm_lab.harness.marp import markdown_links
    import re

    retrieved, versions = {}, {}
    for row in traces:
        p = row.payload
        if row.kind == "file_write" and p.get("scope") == "shared":
            versions[p.get("write_id")] = row.seq
        if row.kind != "tool_call" or not p.get("ok"):
            continue
        result = p.get("result") or {}
        if p.get("tool") == "source_reference" and result.get("reference"):
            retrieved.setdefault(result["reference"]["url"], row.seq)
        if p.get("tool") in {"web_search", "firecrawl_search"} and result.get("source") in {"web", "firecrawl"}:
            for hit in result.get("hits", []):
                if hit.get("url"):
                    retrieved.setdefault(hit["url"], row.seq)
    seen = set()
    for row in reversed(ledger):
        path = row.get("path", "")
        if path in seen or not path.startswith("notes/") or not path.endswith(".md"):
            continue
        seen.add(path)
        body = space.shared.artifact((path,)) or ""
        links = markdown_links(body) | {m.rstrip(".,;:") for m in re.findall(r'https?://[^\s<>"\]\)]+', body)}
        version = versions.get(row.get("write_id"), -1)
        if sha256(body.encode()).hexdigest() != row.get("sha256"):
            version = -1
        matched = sum(retrieved.get(link, version) < version for link in links)
        yield {"path": path, "author": row.get("agent_id"), "version": space.shared.version(path),
               "matched": matched, "links": len(links)}, body.strip()
        if len(seen) == 10:
            break


def shared_findings(space, ledger, traces):
    """Only include already published notes. Private lookup history stays with the reader."""
    lines = []
    for row, text in note_checks(space, ledger, traces):
        summary = (f"{row['path']} by {row['author']} v{row['version']}. "
                   f"{row['matched']}/{row['links']} links retrieved before write.")
        if row["links"] and row["matched"] == row["links"]:
            lines.append(f"{summary} Verify the claims.\n{text[:540]}")
        else:
            lines.append(summary + " Needs evidence. Ask the author to verify and correct sources before use.")
    return ("Shared research.\n" + "\n".join(lines) + "\n" if lines else "")
