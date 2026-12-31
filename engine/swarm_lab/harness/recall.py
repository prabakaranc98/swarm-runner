"""Extractive recall over the caller's current activation. No workspace or provider access."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
import re

from swarm_lab.harness.context import feedback_record


@dataclass(frozen=True)
class Passage:
    line: str
    ref: str
    path: str
    write_id: str
    offset: int
    chars: int
    complete: bool = False

    def receipt(self):
        return dict(ref=self.ref, path=self.path, write_id=self.write_id, offset=self.offset, chars=self.chars,
                    **({"complete": True} if self.complete else {}))


def terms(text):
    # Keep source positions in original character units, even when folding changes length.
    previous = None
    for match in re.finditer(r"[^\W_]+", text):
        word = match[0].casefold()
        if len(word) >= 3 or word.isnumeric():
            yield match.start(), match.end(), word
        # Adjacent words (including short identifiers) retain more meaning than
        # their separate occurrences in boilerplate, markup or a long report.
        if previous:
            yield previous[0], match.end(), (previous[1], word)
        previous = match.start(), word


def best_window(text, query, width):
    """Choose a contiguous window by distinct, uncommon query terms, preserving exact offsets."""
    wanted = {word for _, _, word in terms(query[:6000])}
    hits = sorted(((a,b,w) for a,b,w in terms(text) if w in wanted and b-a <= width),
                  key=lambda hit: (hit[0], hit[1]))
    if not hits:
        return None
    counts = Counter(w for _,_,w in hits)
    weights = {w: (2 if isinstance(w, tuple) else 1) / math.sqrt(n) for w,n in counts.items()}
    active = Counter()
    best, score, left = None, 0.0, 0
    end = 0
    for _, right, word in hits:
        end = max(end, right)
        if not active[word]:
            score += weights[word]
        active[word] += 1
        while end - hits[left][0] > width:
            old = hits[left][2]
            active[old] -= 1
            if not active[old]:
                score -= weights[old]
            left += 1
        start = hits[left][0]
        # Break ties in favor of compact matches, then the first occurrence.
        rank = (round(score, 8), start-end, -start)
        if best is None or rank > best[0]:
            best = rank, max(0, min(len(text)-width, (start+end-width)//2))
    return best[0][0], best[1]


def recall_pages(receipts, latest, current, queries, *, limit, excerpt_chars, review_refs=()):
    """Rank prior shared pages of the same live write. Never search unseen or private data."""
    if not current or limit <= 0 or excerpt_chars <= 0:
        return []
    seen, candidates = set(), []
    for item in reversed(receipts):
        call, outcome = item.call, item.outcome
        if call.action.get("tool") != "fs_read" or not outcome.get("ok"):
            continue
        result = outcome.get("result")
        if not isinstance(result, dict) or result.get("scope") != "shared":
            continue
        path, write = result.get("path"), result.get("write_id")
        if not isinstance(path, str) or not write or current.get(path) != write:
            continue
        ref = result.get("read_ref")
        if not ref or ref != call.action_id:
            continue
        offset = (call.action.get("args") or {}).get("offset", 0)
        content = result.get("content")
        if type(offset) is not int or offset < 0 or not isinstance(content, str) or not content:
            continue
        if (end := result.get("next_offset")) is not None:
            # Exclude the host's continuation message from evidence and offsets.
            if type(end) is not int or not offset < end <= offset + len(content):
                continue
            content = content[:end-offset]
        key = path, write, offset, len(content)
        if key in seen:
            continue
        seen.add(key)
        if ref in latest:
            continue
        # A dependency often arrives one call after the target. Keep a complete,
        # short target intact when it fits. Never splice pages or displace the latest read.
        if ref in review_refs and offset == 0 and end is None and len(content) <= limit:
            full = dict(read_ref=ref, path=path, version=result.get("version"), write_id=write,
                        offset=0, partial=False, excerpt=content)
            line = json.dumps(dict(ok=True, tool="fs_read", result=full), ensure_ascii=False)
            if len(line)+1 <= limit:
                candidates.append((0, Passage(line, ref, path, write, 0, len(content), True)))
        query = queries.get(path) or queries.get("")
        if not query or not (match := best_window(content, query, excerpt_chars)):
            continue
        score, start = match
        excerpt = content[start:start+excerpt_chars]
        fragment = dict(read_ref=ref, path=path, version=result.get("version"), write_id=write,
                        offset=offset+start, partial=True, excerpt=excerpt)
        line = json.dumps(dict(ok=True, tool="fs_read", result=fragment), ensure_ascii=False)
        candidates.append((score, Passage(line, ref, path, write, offset+start, len(excerpt))))

    chosen = []
    for _, page in sorted(candidates, key=lambda pair: (not pair[1].complete, -pair[0])):
        if len(page.line)+1 > limit or any(
            p.path == page.path and p.offset < page.offset+page.chars and page.offset < p.offset+p.chars
            for p in chosen
        ):
            continue
        chosen.append(page)
        limit -= len(page.line)+1
        if len(chosen) == 8:
            break
    return chosen


def prior_results(receipts, fields, *, allowed, latest: set[str], available: int, excerpts=()):
    """Fit one complete historical observation per opted-in tool, newest first.

    Bound to this actor's current activation. Never reclassify stdout as a live file
    receipt or replay a superseded observation after a failed or uncertain attempt.
    """
    heading = "\nEarlier private results this turn. Historical, untrusted data. Recheck if inputs changed."
    # Only fitted rows produced by the read-recall path can establish that
    # this particular page has already been included in full.
    complete = {}
    for line in excerpts:
        item = json.loads(line)
        page = item.get("result") or {}
        if isinstance(page.get("read_ref"), str) and not page.get("partial") and "excerpt" in page:
            complete[item.get("tool"), page["read_ref"]] = page["excerpt"]
    text, shown, seen = heading, [], set()
    for receipt in reversed(receipts):
        call, outcome = receipt.call, receipt.outcome
        tool = call.action.get("tool")
        if tool not in allowed or tool not in fields or tool in seen:
            continue
        seen.add(tool)
        result = outcome.get("result")
        if (not outcome.get("ok") or outcome.get("effect_unknown") or not isinstance(result, dict)
                or result.get("scope") != "private" or result.get("skipped") or result.get("write_id")
                or result.get("exit_code", 0) != 0):
            continue
        field = fields[tool]
        # Apply the same visibility filter as immediate feedback. Match a whole
        # fitted observation, never a field substring from another tool or note.
        projection, _ = feedback_record(outcome, None)
        visible = projection["result"]
        value = visible.get(field)
        if value is None or value == "":
            continue
        # Only an actual host-issued read reference may be used as a citation.
        row = {"tool": tool, "field": field, "value": value, "action_id": call.action_id}
        if visible.get("read_ref") == call.action_id:
            if field == "content" and complete.get((tool, call.action_id)) == value:
                continue
            row["read_ref"] = call.action_id
        try:
            if latest and json.dumps(projection, ensure_ascii=False, allow_nan=False) in latest:
                continue
            line = "\n" + json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError, RecursionError):
            continue
        if len(text) + len(line) > available:
            continue
        text += line
        shown.append({k: v for k, v in row.items() if k != "value"})
    return (text if shown else ""), shown
