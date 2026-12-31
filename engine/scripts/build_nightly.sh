#!/bin/sh
# Run from the repository root. Build only committed engine sources, never the operator workspace.
set -eu
revision=$(git rev-parse --verify HEAD)
short=$(git rev-parse --short HEAD)
day=$(git show -s --format=%cs HEAD | tr -d -)
out="$PWD/.swarm-lab/nightly-$short"
mkdir -p .swarm-lab
mkdir "$out"
tmp=$(mktemp -d)
git archive "$revision" engine/swarm_lab engine/pyproject.toml examples/verify_install.py examples/organization.py examples/programme.py | tar -xf - -C "$tmp"
export UV_OFFLINE=1
cd "$tmp"
python3 - "$day" "$short" <<'PY'
from pathlib import Path
import sys, tomllib
project = Path("engine/pyproject.toml")
base = tomllib.loads(project.read_text())["project"]["version"]
for path, field in [(project, "version"), (Path("engine/swarm_lab/__init__.py"), "__version__")]:
    before = f'{field} = "{base}"'
    after = f'{field} = "{base}+nightly.{sys.argv[1]}.g{sys.argv[2]}"'
    if path.read_text().count(before) != 1:
        raise SystemExit(f"Version mismatch in {path}")
    path.write_text(path.read_text().replace(before, after))
PY
uv build --wheel --out-dir "$out" engine
uv venv venv --python 3.13
uv pip install --python venv/bin/python "$out"/*.whl
venv/bin/python -I examples/verify_install.py
venv/bin/python -I examples/programme.py
venv/bin/python examples/organization.py > installed.json
PYTHONPATH=engine venv/bin/python examples/organization.py > source.json
cmp installed.json source.json
venv/bin/python -I - <<'PY'
from importlib.metadata import version
import swarm_lab
from swarm_lab.sdk import EvidenceSnapshot
assert swarm_lab.__version__ == version("swarm-lab-engine")
assert EvidenceSnapshot(["a", "b"], {"a": {"x": 1}}, audience={"a": ["b"]}).view("b") == {"a": {"x": 1}}
PY
cd "$out"
printf '%s\n' "$revision" > REVISION
shasum -a 256 ./*.whl > SHA256SUMS
cat SHA256SUMS
