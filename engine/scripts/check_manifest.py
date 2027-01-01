"""Offline checklist. Validate the inventory, summarize JUnit, preview SDK plans and count archived outcomes."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
# Support invocation as a script from an uninstalled checkout.
sys.path.insert(0, str(ROOT / "engine"))
from scripts.release_evidence import inventory  # noqa: E402
from swarm_lab.experiments.catalog import experiment_catalog  # noqa: E402
from swarm_lab.sdk import preview  # noqa: E402

MANIFEST = ROOT / "docs/evaluations/manifest.json"
MODEL = "claude-sonnet-5-6"
SIZES = (5, 6, 7)


def catalog_ids():
    return {item["id"] for item in experiment_catalog()["experiments"]}


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key {key}")
        result[key] = value
    return result


def validate(data):
    if data["schema"] != 1:
        raise ValueError("Unsupported checklist schema")
    ids, modules = set(), set()
    for row in data["checks"]:
        if row["id"] in ids or not row["tests"] or not row["check"].strip():
            raise ValueError(f"Invalid or duplicate check {row['id']}")
        ids.add(row["id"])
        for name in row["tests"]:
            if name in modules:
                raise ValueError(f"Duplicate test module {name}")
            modules.add(name)
    actual = {p.stem[5:] for p in (ROOT / "engine/tests").rglob("test_*.py")}
    if actual != modules:
        raise ValueError(f"Test inventory differs {sorted(actual ^ modules)}")
    builtins = {key for key, row in data["studies"].items() if not row.get("source")}
    if builtins != catalog_ids():
        raise ValueError(f"Catalog differs {sorted(builtins ^ catalog_ids())}")
    for key, row in data["studies"].items():
        if not row["family"].strip() or not row["review"].strip():
            raise ValueError(f"Missing review for {key}")
        if row.get("source") and not (ROOT / "examples" / row["source"]).is_file():
            raise ValueError(f"Missing SDK example for {key}")
    return modules


def summarize(checks, paths):
    # The archive suite reruns some of the engine tests. Never erase a failure
    # with a subsequent pass. A real execution supersedes an unavailable skip.
    states = defaultdict(dict)
    rank = {"skipped": 1, "passed": 2, "failed": 3}
    known = {name for row in checks for name in row["tests"]}
    for path in paths:
        cases = list(ElementTree.parse(path).iter("testcase"))
        if not cases:
            raise ValueError("Empty test report")
        for case in cases:
            cls = case.attrib.get("classname", "")
            module = next((p[5:] for p in cls.split(".") if p.startswith("test_")), None)
            if module not in known:
                raise ValueError(f"Unmapped test class {cls}")
            key = (cls, case.attrib["name"])
            status = ("failed" if any(case.find(tag) is not None for tag in ("failure", "error"))
                      else "skipped" if case.find("skipped") is not None else "passed")
            if rank[status] > rank.get(states[module].get(key), 0):
                states[module][key] = status
    result = {}
    for row in checks:
        counts = Counter(s for name in row["tests"] for s in states[name].values())
        absent = [name for name in row["tests"] if not states[name]]
        result[row["id"]] = dict(passed=counts["passed"], skipped=counts["skipped"],
                                 failed=counts["failed"], absent=absent)
    return result


def example_plans():
    # Only load these trusted in-tree examples. Manifest contents are never executed.
    sys.path.insert(0, str(ROOT / "examples"))
    import collective_gain
    import team_assignment
    import programme_pair
    import delegation
    import response_trial
    import scaling
    yield team_assignment.plan()
    for seed in collective_gain.SEEDS:
        study = collective_gain.register(seed)
        for size in (1, *SIZES):
            yield collective_gain.options(seed, study, size, "solo" if size == 1 else "window")
    yield programme_pair.plans()["team"]
    yield delegation.plan()["library"]
    yield response_trial.options(response_trial.register(), True)
    for case in scaling.CASES:
        study = scaling.register(case)
        for n in SIZES:
            yield scaling.options(study, case, n, True)


def plans(studies):
    configs = [dict(experiment=key, provider="anthropic", model=MODEL, purpose="experiment",
                    n_agents=n, concurrency=n, seed=71, budget_usd=2.0)
               for key in sorted(catalog_ids()) for n in SIZES]
    configs.extend(example_plans())
    result = defaultdict(dict)
    for cfg in configs:
        key, size = cfg["experiment"], str(cfg["n_agents"])
        if cfg["model"] != MODEL or cfg["provider"] != "anthropic" or size in result[key]:
            raise ValueError(f"Unexpected preview {key} {size}")
        try:
            plan = preview(**cfg)
        except ValueError as exc:
            result[key][size] = {"blocked": str(exc).splitlines()[0][:180]}
            continue
        estimate = plan["estimate"]
        if plan["config"]["n_agents"] != int(size) or estimate["model"] != MODEL:
            raise ValueError(f"Preview changed model or roster for {key}")
        result[key][size] = dict(usd=estimate["estimated_usd"], cap=plan["budget_usd"])
    if set(result) != set(studies):
        raise ValueError(f"Missing or unexpected preview {sorted(set(result) ^ set(studies))}")
    return dict(result)


def compare(current, prior):
    if prior["schema"] != current["schema"]:
        raise ValueError("Incompatible evidence schema")
    changes = {}
    for kind in ("checks", "studies"):
        before, after = prior[kind], current[kind]
        changes[kind] = {key: {"before": before.get(key), "after": after.get(key)}
                         for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)}
    return dict(previous_revision=prior["revision"], manifest_changed=prior["manifest"] != current["manifest"],
                **changes)


def render(data, record):
    lines = ["# Swarm evaluation checklist", "",
             f"Recorded {record['time']} · revision `{record['revision']}` · [manifest](../manifest.json)", "",
             "## Software checks", "",
             "Each test counts once across the supplied reports. Failures take precedence over passes and passes over skips. "
             "Missing counts whole modules without results. Partial reports can omit individual cases.", "",
             "| Group | Guarantee | Pass | Fail | Skip | Missing |", "|---|---|---:|---:|---:|---:|"]
    for row in data["checks"]:
        c = record["checks"][row["id"]]
        lines.append(f"| {row['id']} | {row['check']} | {c['passed']} | {c['failed']} | {c['skipped']} | {len(c['absent'])} |")
    lines += ["", "## Use cases", "",
              f"Offline SDK previews for `{MODEL}`. Sizes are agent counts. An asterisk means the local planning estimate exceeds "
              "the proposed cap. SDK examples retain their own supported sizes and budgets. Built-ins use a $2 planning cap. "
              "A preview checks configuration only.", "",
              "History counts finished non-mock runs across versions and providers. A hit requires both completed status and "
              "a true task flag in the same run. Sonnet shows hits/runs where every recorded reply used this model and at least one reply exists. "
              "Unscored cases may need scientific analysis. Each review below remains an independent task.", "",
              "| Study | Preview sizes | Runs | Scored | Hits | Sonnet | Review still needed |", "|---|---|---:|---:|---:|---:|---|"]
    for key, row in data["studies"].items():
        item = record["studies"][key]
        previews = item["preview"]
        sizes = ", ".join(n + ("*" if p["usd"] > p["cap"] else "") for n, p in previews.items() if "usd" in p)
        blocks = sorted({p["blocked"] for p in previews.values() if "blocked" in p})
        if blocks:
            sizes += " Blocked " + " / ".join(blocks).replace("|", "/")
        h = item["history"]
        cells = " | ".join(str(h.get(k, 0)) if h is not None else "—" for k in ("runs","scored","completed_passes"))
        sonnet = f"{h.get('model_hits', 0)}/{h['model_runs']}" if h and h.get("model_runs") else "—"
        lines.append(f"| {key} | {sizes} | {cells} | {sonnet} | {row['review']} |")
    if "changes" in record:
        changes = record["changes"]
        lines += ["", f"## Changes since {changes['previous_revision']}", ""]
        for kind in ("checks", "studies"):
            lines.append(f"- Changed {kind} include " + (", ".join(changes[kind]) or "no entries"))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", nargs="+", type=Path, default=[])
    parser.add_argument("--archives", nargs="+", type=Path)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--out", type=Path, help="New JSON file. Also writes an adjacent Markdown report.")
    parser.add_argument("--group", help="Print a focused pytest command for this group and exit")
    args = parser.parse_args()
    data = json.loads(MANIFEST.read_text(), object_pairs_hook=unique)
    validate(data)
    if args.group:
        row = next((r for r in data["checks"] if r["id"] == args.group), None)
        if not row:
            parser.error("Unknown group")
        print("cd engine && .venv/bin/python -m pytest -q", *(f"tests/test_{name}.py" for name in row["tests"]))
        return 0
    checks = summarize(data["checks"], args.junit)
    history = inventory(args.archives, reply_model=("anthropic", MODEL))["studies"] if args.archives else {}
    if history.keys() - data["studies"].keys():
        parser.error("Archive has unregistered studies. Add reviews to the manifest before recording.")
    previews = plans(data["studies"])
    studies = {key: dict(preview=previews[key], history=history.get(key, {}) if args.archives else None)
               for key in data["studies"]}
    revision = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    record = dict(schema=1, revision=revision, time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  manifest=sha256(MANIFEST.read_bytes()).hexdigest(), model=MODEL, checks=checks, studies=studies,
                  junit_sha256=[sha256(path.read_bytes()).hexdigest() for path in args.junit])
    if args.prior:
        record["changes"] = compare(record, json.loads(args.prior.read_text()))
    report = render(data, record)
    if args.out:
        md = args.out.with_suffix(".md")
        if args.out.suffix != ".json" or md.exists() or args.out.exists():
            parser.error("Choose a new .json path with an unused .md counterpart")
        with args.out.open("x") as stream:
            json.dump(record, stream, indent=2)
            stream.write("\n")
        with md.open("x") as stream:
            stream.write(report)
    print(report, end="")
    return int(any(c["failed"] or (args.junit and c["absent"]) for c in checks.values()))


if __name__ == "__main__":
    sys.exit(main())
