"""Read-only projections of shared submissions. Never use client-supplied file paths."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .workspace import HIDDEN_NAMES, Workspace

MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 512


def _safe_name(name: str) -> bool:
    return (bool(name) and name.isprintable() and not any(c in name for c in "\\:~")
            and all(part and not part.startswith(".") and part.casefold() not in HIDDEN_NAMES
                    for part in name.split("/")))


def declared_outputs(study: str, population: int) -> list[str]:
    """Preview public targets without scanning files or publishing any workspace."""
    from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment
    from swarm_lab.harness.agents import agent_id
    if not is_teamwork_experiment(study):
        return []
    plugin = get_teamwork_plugin(study)
    follow_up = getattr(plugin, "follow_up", None)
    names = dict.fromkeys((*plugin.observation.artifact_names, *getattr(follow_up, "artifact_names", ())))
    if rule := getattr(plugin, "contribution_rule", None):
        names.update(dict.fromkeys(rule.pattern.format(agent=agent_id(i)) for i in range(population)))
    if any(not _safe_name(path) for path in names):
        raise ValueError("Study declared an unsafe output path")
    return list(names)


def _output_gate(saved):
    if saved.get("acceptance") or not saved.get("final_checks"):
        return saved.get("acceptance") or {}
    final = saved["final_checks"]
    checks = []
    for row in final["items"]:
        verdict = row.get("verdict")
        checks.append(dict(path=row["path"], write_id=row.get("write_id"),
                           state="approved" if verdict == "approve" else verdict,
                           reviews=[dict(reviewer=row.get("reviewer"), verdict=verdict,
                                         evidence=row.get("quote"))] if row.get("reviewer") else []))
    return dict(accepted=final["approved"] and final["valid"], checks=checks)


def collect_outputs(root: Path, run_id: str, plugin, saved: dict | None) -> dict:
    """Pin review labels to the recorded write, even if a newer write has identical content."""
    root = root.resolve()
    folder = root / run_id / "shared"
    if (not _safe_name(run_id) or "/" in run_id or folder.resolve() != folder
            or (folder / ".ledger.jsonl").is_symlink()):
        raise ValueError("Invalid shared directory")
    workspace = Workspace(folder, initialize=False)
    ledger = workspace.ledger()
    last = {w["path"]: w for w in ledger}
    versions = Counter(w["path"] for w in ledger)
    gate = _output_gate(saved or {})
    checks = {c["path"]: c for c in gate.get("checks", ())}
    follow_up = getattr(plugin, "follow_up", None)
    names = dict.fromkeys((*plugin.observation.artifact_names, *getattr(follow_up, "artifact_names", ())))
    if matches := getattr(plugin, "is_submission_path", None):
        names.update(dict.fromkeys(p for p in last if matches(p)))
    remaining = MAX_BYTES
    files = []
    omitted = 0
    for name in names:
        if not _safe_name(name):
            continue
        check = checks.get(name, {})
        row = last.get(name)
        if not row and not check and name not in getattr(plugin, "criteria", {}):
            # Unused alternatives such as slides.md and deck.md aren't missing deliverables.
            continue
        if len(files) >= MAX_FILES:
            omitted += 1
            continue
        item = {"path": name, "state": "missing", "criterion": check.get("criterion")}
        files.append(item)
        if not row:
            continue
        item["state"] = "unavailable"
        try:
            path = workspace.resolve(name)
            if path != folder / name or not path.is_file() or path.stat().st_size > remaining:
                continue
            text, identity = workspace.read_version(name)
        except (OSError, ValueError, RuntimeError):
            continue
        if identity["sha256"] != row.get("sha256") or identity.get("write_id") != row.get("write_id"):
            continue
        size = len(text.encode("utf-8"))
        remaining -= size
        same = check.get("write_id") and check["write_id"] == row.get("write_id")
        state = check["state"] if same else "changed" if check.get("write_id") else "saved"
        item.update(text=text, version=versions[name], author=row.get("agent_id"), size=size,
                    state=state, write_id=row.get("write_id"), sha256=identity["sha256"])
        if same:
            item["reviews"] = [{k: v.get(k) for k in ("reviewer", "verdict", "evidence")}
                               for v in check.get("reviews", ())]
    by_path = {f["path"]: f for f in files}
    for name, check in checks.items():
        item = by_path.get(name)
        if not item or not item.get("write_id") or item["write_id"] != check.get("write_id"):
            continue
        for dep in check.get("dependencies", ()):
            source = by_path.get(dep["path"], {})
            recorded = checks.get(dep["path"], {})
            if (not source.get("write_id") or source["write_id"] != recorded.get("write_id")
                    or source["version"] != dep["version"]):
                item["state"] = "recheck dependencies"
                item.pop("reviews", None)
                break
    states = {f["path"]: f["state"] for f in files}
    accepted = bool(gate.get("accepted") and checks and all(states.get(p) == "approved" for p in checks))
    key = sha256(repr([(f["path"], f.get("write_id"), f.get("sha256")) for f in files]).encode()).hexdigest()
    return dict(files=files, accepted=accepted, snapshot=key, omitted=omitted)


def output_zip(files: list[dict]) -> bytes:
    result = BytesIO()
    with ZipFile(result, "w", ZIP_DEFLATED) as archive:
        for item in files:
            if "text" in item and _safe_name(item["path"]):
                archive.writestr(item["path"], item["text"].encode("utf-8"))
    return result.getvalue()
