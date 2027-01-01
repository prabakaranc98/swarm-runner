"""Run a release checklist offline, or explicitly launch one budgeted study."""
import argparse
import asyncio
import math
import os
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
    ids, modules, owners = set(), set(), set()
    for row in data["checks"]:
        if row["id"] in ids or not row["tests"] or not row["check"].strip():
            raise ValueError(f"Invalid or duplicate check {row['id']}")
        ids.add(row["id"])
        if not row.get("owns"):
            raise ValueError(f"Missing owner files for {row['id']}")
        for path in row["owns"]:
            owner = ROOT / "engine/swarm_lab" / path
            if (path in owners or not owner.is_file() or not owner.resolve().is_relative_to(ROOT / "engine/swarm_lab")
                    or Path(path).is_absolute() or ".." in Path(path).parts):
                raise ValueError(f"Missing or duplicate owner file {path}")
            owners.add(path)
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
        if not row.get("gates") or set(row["gates"]) - ids or len(set(row["gates"])) != len(row["gates"]):
            raise ValueError(f"Invalid module gates for {key}")
        for variant, options in row.get("variants", {}).items():
            if not variant or not options or options.keys() - {"incentive", "topology", "seed", "max_tokens"}:
                raise ValueError(f"Invalid study variant for {key}")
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


def example_plans(source=None):
    # Only in-tree factories are trusted. Do not execute paths from the manifest.
    sys.path.insert(0, str(ROOT / "examples"))
    if source in (None, "team_assignment.py"):
        import team_assignment
        yield team_assignment.plan()
    if source in (None, "collective_gain.py"):
        import collective_gain
        for seed in collective_gain.SEEDS:
            study = collective_gain.register(seed)
            for size in (1, *SIZES):
                yield collective_gain.options(seed, study, size, "solo" if size == 1 else "window")
    if source in (None, "selection_study.py"):
        import selection_study
        for key, cfg in selection_study.plan().items():
            if key.endswith(("-solo", "-swarm")):
                yield cfg
    if source in (None, "revision_study.py"):
        import revision_study
        study = revision_study.register()
        for size in SIZES:
            yield revision_study.options(study, size, True)
    if source in (None, "programme_pair.py"):
        import programme_pair
        yield programme_pair.plans()["team"]
    if source in (None, "delegation.py"):
        import delegation
        yield delegation.plan()["library"]
    if source in (None, "response_trial.py"):
        import response_trial
        yield response_trial.options(response_trial.register(), True)
    if source in (None, "scaling.py"):
        import scaling
        for case in scaling.CASES:
            study = scaling.register(case)
            for n in SIZES:
                yield scaling.options(study, case, n, True)


def built_in(key, n, study):
    return dict(experiment=key, provider="anthropic", model=MODEL, purpose="experiment",
                n_agents=n, concurrency=n, seed=71, budget_usd=2.0,
                context_policy=study.get("context_policy", {}),
                **({"max_tokens": study["max_tokens"]} if "max_tokens" in study else {}))


def focused_plan(key, study, size, cap, variant=None):
    candidates = (example_plans(study["source"]) if study.get("source")
                  else (built_in(key, n, study) for n in SIZES))
    sizes = {c["n_agents"]: c for c in candidates if c["experiment"] == key}
    if size not in sizes:
        raise ValueError(f"Supported sizes for {key} are {sorted(sizes)}")
    cfg = sizes[size]
    if variant:
        variants = study.get("variants", {})
        if variant not in variants:
            raise ValueError(f"Choose a variant from {sorted(variants)}")
        cfg = dict(cfg, **variants[variant])
    if cap is not None:
        cfg = dict(cfg, budget_usd=cap)
    plan = preview(**cfg)
    if (plan["config"]["provider"], plan["estimate"]["model"], plan["config"]["n_agents"],
            plan["budget_usd"]) != ("anthropic", MODEL, size, cfg["budget_usd"]):
        raise ValueError("Unexpected provider, model, roster or budget")
    return cfg, plan


async def launch_one(cfg, directory):
    from swarm_lab.sdk import run
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    (directory / "plan.json").write_text(json.dumps(cfg, indent=2))
    result = await run(directory=directory, **cfg)
    r = result.record
    receipt = dict(run_id=r.id, status=r.status, stop=r.stop_reason, files=sorted(result.files),
                   task_success=r.metrics.task_success if r.metrics else None,
                   cost=r.budget.cost_usd, unknown=r.budget.unknown_attempts,
                   reserve=r.budget.cost_unknown, final_checks=result.observation.get("final_checks"))
    (directory / "receipt.json").write_text(json.dumps(receipt, indent=2))
    print(json.dumps(receipt, indent=2))
    return int(r.status != "completed" or receipt["task_success"] is False
               or bool(r.budget.unknown_attempts) or r.budget.bound_violated)


def focus(data, args, parser):
    checks = {row["id"]: row for row in data["checks"]}
    study = data["studies"].get(args.study)
    if args.list:
        for key, row in checks.items():
            print(key, row["check"])
        for key, row in data["studies"].items():
            print(key, row["family"], *row["gates"])
        return 0
    if args.live and (not study or args.directory is None or args.budget_usd is None):
        parser.error("Live execution requires --study, --budget-usd and a fresh --directory")
    if args.directory and not args.live:
        parser.error("--directory requires --live")
    if args.budget_usd is not None and (not study or not math.isfinite(args.budget_usd) or args.budget_usd <= 0):
        parser.error("Specify a finite positive study budget")
    if args.variant and (not study or args.test or args.variant not in study.get("variants", {})):
        parser.error("Choose a registered --variant for a study preview or live run")
    if not study and args.group not in checks:
        parser.error("Unknown study or group")
    groups = study["gates"] if study else [args.group]
    if study:
        print(args.study, study["review"])
    files = []
    for key in groups:
        row = checks[key]
        print(key, row["check"], "\n  ", *row["owns"])
        files.extend(f"tests/test_{name}.py" for name in row["tests"])
    print("cd engine && .venv/bin/python -m pytest -q", *files, flush=True)
    if args.test:
        env = dict(os.environ, SWARM_LIVE_DEADLINE_PROBE="0")
        return subprocess.run([sys.executable, "-m", "pytest", "-q", *files], cwd=ROOT / "engine", env=env).returncode
    if study:
        try:
            cfg, plan = focused_plan(args.study, study, args.size, args.budget_usd, args.variant)
            config = plan["config"]
            print(json.dumps(dict(provider=config["provider"], model=config["model"], size=args.size,
                                  scheduling=config["scheduling"], topology=config["topology"],
                                  policy=cfg.get("context_policy"), variants=study.get("variants", {}),
                                  incentive=config["incentive"], max_tokens=config["max_tokens"], grants=config.get("tool_permissions"), outputs=plan["outputs"],
                                  cap=plan["budget_usd"], estimate=plan["estimate"], notice=plan["notice"]), indent=2),
                  flush=True)
            if args.live:
                return asyncio.run(launch_one(cfg, args.directory))
        except (ValueError, FileExistsError) as exc:
            parser.error(str(exc))
    return 0


def plans(studies):
    configs = [built_in(key, n, studies[key]) for key in sorted(catalog_ids()) for n in SIZES]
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
              "| Study | Checks | Preview sizes | Runs | Scored | Hits | Sonnet | Review still needed |",
              "|---|---|---|---:|---:|---:|---:|---|"]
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
        lines.append(f"| {key} | {', '.join(row['gates'])} | {sizes} | {cells} | {sonnet} | {row['review']} |")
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
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--group", "--module", help="Show a module and its standalone test command")
    target.add_argument("--study", help="Preview one registered study")
    target.add_argument("--list", action="store_true", help="List all modules and study gates")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--test", action="store_true", help="Run only the selected offline test modules")
    action.add_argument("--live", action="store_true", help="Launch one real Sonnet study")
    parser.add_argument("--size", type=int, default=5)
    parser.add_argument("--budget-usd", type=float)
    parser.add_argument("--variant", help="Registered study variant")
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    data = json.loads(MANIFEST.read_text(), object_pairs_hook=unique)
    validate(data)
    if args.group or args.study or args.variant or args.list or args.live or args.test or args.directory or args.budget_usd is not None:
        if args.junit or args.archives or args.prior or args.out:
            parser.error("Run reporting separately from a focused check")
        if args.list and (args.test or args.live or args.directory or args.variant or args.budget_usd is not None):
            parser.error("Choose --study or --group")
        return focus(data, args, parser)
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
