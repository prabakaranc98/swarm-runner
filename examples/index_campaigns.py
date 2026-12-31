"""Index only explicitly selected campaigns and their declared shared outputs."""
import argparse
import json
from pathlib import Path
import tempfile

from swarm_lab.harness.outputs import _safe_name


def component(value):
    if not isinstance(value, str) or not _safe_name(value) or "/" in value:
        raise ValueError("Expected a single visible directory name")
    return value


def campaign(root, directory, *, name=None, show_board=False):
    """Build an allowlist from a launch manifest. Never discover private files."""
    folder = root.resolve() / component(directory)
    plan = folder / "plan.json"
    manifest = folder / "outputs.json"
    if plan.resolve() != plan or manifest.resolve() != manifest:
        raise ValueError("Campaign manifests must be local files")
    configs = json.loads(plan.read_text())
    outputs = json.loads(manifest.read_text())
    if not isinstance(outputs, dict) or outputs.keys() != configs.keys():
        raise ValueError("Output declarations must match the plan")
    for key, paths in outputs.items():
        component(key)
        if not isinstance(paths, list) or any(not isinstance(p, str) or not _safe_name(p) for p in paths):
            raise ValueError("Invalid output declaration")
    return dict(name=name or directory, directory=directory, runs=outputs, show_board=show_board)


def add(root, entry):
    target = root / "campaign-index.json"
    if target.is_symlink():
        raise ValueError("Invalid index")
    groups = json.loads(target.read_text()) if target.exists() else []
    if any(g["directory"] == entry["directory"] for g in groups):
        raise ValueError("Campaign already indexed")
    with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
        json.dump([*groups, entry], out, indent=2)
    Path(out.name).replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="Campaign directory under .swarm-lab")
    parser.add_argument("--name")
    parser.add_argument("--show-board", action="store_true", help="Include eligible broadcast and task text")
    parser.add_argument("--add", action="store_true", help="Append the previewed campaign to the local dashboard")
    args = parser.parse_args()
    root = Path(".swarm-lab")
    entry = campaign(root, args.directory, name=args.name, show_board=args.show_board)
    print(json.dumps(entry, indent=2))
    if args.add:
        add(root, entry)
