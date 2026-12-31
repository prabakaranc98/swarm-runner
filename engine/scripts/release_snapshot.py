"""Record local release evidence. No agents, network, publishing or release approval."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

from release_evidence import inventory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "examples"))
from organization import matrix as organizations
from pattern_matrix import matrix as patterns


def summarize_tests(path):
    cases = list(ElementTree.parse(path).iter("testcase"))
    if not cases:
        raise ValueError("No test cases in release report")
    counts = Counter(next((tag for tag in ("error", "failure", "skipped") if c.find(tag) is not None),
                          "passed") for c in cases)
    return {tag: counts[tag] for tag in ("passed", "failure", "error", "skipped")}


def inspect_wheel(path):
    with ZipFile(path) as wheel:
        entries = wheel.namelist()
        if wheel.testzip() or len(entries) != len(set(entries)) or any(name.startswith("/") or ".." in Path(name).parts
                or not (name.startswith("swarm_lab/") and name.endswith((".py", ".md", ".css", ".js", ".csv"))
                        or name.split("/")[0].endswith(".dist-info") and "/" in name) for name in entries):
            raise ValueError("Inspect the wheel contents before continuing")
        # Stale build directories can retain deleted modules. Compare the full package.
        package = ROOT / "engine" / "swarm_lab"
        expected = {p.relative_to(package.parent).as_posix(): p for p in package.rglob("*")
                    if p.is_file() and p.suffix in {".py", ".md", ".css", ".js", ".csv"}}
        shipped = {n for n in entries if n.startswith("swarm_lab/")}
        if set(expected) != shipped or any(wheel.read(n) != expected[n].read_bytes() for n in shipped):
            raise ValueError("Wheel differs from package sources. Check build cache and package data.")
    return dict(name=path.name, sha256=sha256(path.read_bytes()).hexdigest(), entries=len(entries))


def snapshot(args):
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--", "engine/swarm_lab",
                                     "engine/pyproject.toml", "examples", "engine/tests", "engine/scripts"],
                                    cwd=ROOT, text=True)
    if dirty:
        raise ValueError("Commit the tested engine, examples and release scripts before recording evidence")
    org = list(organizations())
    grid = patterns()
    history = inventory(args.archives) if args.archives else None
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    return dict(revision=revision, tests=summarize_tests(args.junit), wheel=inspect_wheel(args.wheel),
                archive_tests=summarize_tests(args.archive_junit) if args.archive_junit else None,
                organization_previews=org,
                design_previews=dict(total=len(grid), valid=sum(bool(r["valid"]) for r in grid),
                                     rejected=Counter(r["reason"] for r in grid if not r["valid"])),
                history=None if history is None else {k: history[k] for k in
                    ("runs", "studies", "outcomes", "configured_provider", "review")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", required=True, type=Path)
    parser.add_argument("--archive-junit", type=Path)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--archives", type=Path, nargs="+")
    args = parser.parse_args()
    report = snapshot(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")
    print("Recorded", args.output, report["tests"], "Review gates separately.")
    if any(s and (s["failure"] or s["error"] or not s["passed"])
           for s in (report["tests"], report["archive_tests"])):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
