# Release evidence log

[1 January 2027 · 13 test groups and 30 studies](a6e0194-checklist.md) · [Interactive checklist](a6e0194.html) · [Revision, coordination and social trials](../release-repair.md)

[1 January 2027 · Solo controls, four scheduling policies and 27 study entries](e519c41-checklist.md) · [Live results](../collective-gain.md)

[31 December 2026 · Visibility, scheduling and 25 use cases](07c0f04-checklist.md)

[Four-framework comparison](../frameworks/README.md) · [Explore 56 live swarms](../frameworks/teams.html)

[31 December 2026 · final turns, reciprocal receipts and held-out prediction](da496db.md) · [Interactive checklist](da496db.html) · [Ten live studies](da496db-live.json)

[31 December 2026 · market recovery, custom measurements and three scheduler pairs](2c6bf9f.md) · [Interactive checklist](2c6bf9f.html) · [Prior failed run and visibility experiment](3830b33.html)

[31 December 2026 · 100 fresh Sonnet calls across two execution loops](c156fce.md) · [Agent decisions and delivery](c156fce.html) · [Trial evidence](c156fce-live.json)

[31 December 2026 · primitive checks, Sonnet replays and 23 use cases](dc22e62.md) · [Interactive view](dc22e62.html) · [Reproduce the checklist](../checklist-guide.md)

[31 December 2026 · single-agent execution against LangGraph](970857a.md) · E02, E03, E04

[30 December 2026 · archive repair and private alpha decision](b4ed87b.md) · [Epic tracker](../../release-plan.md) · [Runtime diagrams](../../design/atlas/README.md)

One record covers one candidate and its failures. Append the next record here and update the latest links. Keep earlier reports immutable. The script captures evidence on demand. It never launches a swarm, spends credits or promotes a build.

## Prepare an offline candidate

Run from the repository root in a clean checkout with engine development dependencies installed. The macOS private execution check requires permission to use the system sandbox. Keep that protection enabled. Install into an empty environment outside the checkout. Use a fresh directory for each build.

```sh
set -eu
revision=$(git rev-parse --short HEAD)
out=$(mktemp -d)
export UV_OFFLINE=1
uv build --wheel --out-dir "$out" engine
uv venv "$out/venv" --python 3.13
uv pip install --python "$out/venv/bin/python" "$out"/*.whl
cp examples/verify_install.py examples/programme.py examples/organization.py "$out/"
(
  cd "$out"
  venv/bin/python -I verify_install.py
  venv/bin/python -I programme.py
  venv/bin/python organization.py > installed.json
)
PYTHONPATH=engine engine/.venv/bin/python examples/organization.py > "$out/source.json"
cmp "$out/installed.json" "$out/source.json"
PYTHONPATH=engine engine/.venv/bin/python examples/pattern_matrix.py
```

Use a populated package cache for offline builds. In a separate dashboard checkout with dependencies installed, run `npm run lint` and `npm run build`. Keep the tracked evaluation JSON files present. Save environment details, exits and skipped checks alongside the local build. Do not build into the running development server’s output directory.

## Check the engine

The following reproduces the private operator's test selection. If you lack the archives, omit the four archive variables beginning with SWARM_PLAN, SWARM_MISSING, SWARM_PROJECT and SWARM_CHANGED. Expect more skips. Run the archive script only where the original databases and workspaces exist. It passes extra arguments to pytest after changing into engine.

```sh
(
  cd engine
  export SWARM_LIVE_DEADLINE_PROBE=0
  export SWARM_CHANGED_DB=../.swarm-lab/field-trials/dispatch_search-0/runs.sqlite
  export SWARM_PLAN_IDS="fba935f3d3c14727a000dd886f251515 53316bd35058476f84f2ec645b84c897 f651d747acab4bcc9fee8c988481793a af5acc7f9c9449308a1f1e4f7ba55741"
  export SWARM_MISSING_LEAD_IDS=fba935f3d3c14727a000dd886f251515
  export SWARM_PROJECT_DB=../.swarm-lab/response-trial/runs.sqlite
  .venv/bin/python -m pytest -q --tb=short --junitxml="$out/tests.xml"
)
sh docs/evaluations/releases/archive-checks.sh -rs --junitxml="$out/archive.xml"
```

Preserve failed reports. Run follow-up checks in a new directory. If the local dashboard is running with the same index, use the following command while the indexed campaigns are idle.

```sh
curl -fsS --max-time 20 http://127.0.0.1:4317/engine/campaigns |
  engine/.venv/bin/python docs/evaluations/releases/check_campaigns.py
```

This checks the response against the local archives for the indexed studies with one run per directory. It requires every indexed, traced final file to be visible, compares text bytes, author and write ID, and checks approvals against those versions. If a file exceeds display limits or is intentionally withheld, investigate that difference without exposing it. The command prints counts and keeps file contents out of the report. Verify browser rendering and user comprehension separately.

## Record the result

Keep the checkout unchanged across test, package and recording. The recorder verifies package bytes and reports the current revision. It cannot establish that an arbitrary JUnit file originated from that build. Keep raw test logs private. If using only the public checks, omit both archive options. Review the study names before sharing aggregate data.

```sh
engine/.venv/bin/python engine/scripts/release_snapshot.py \
  --junit "$out/tests.xml" --archive-junit "$out/archive.xml" \
  --wheel "$out"/*.whl --output "docs/evaluations/releases/$revision.json" \
  --archives engine/data/runs.sqlite .swarm-lab/*/runs.sqlite .swarm-lab/*/*/runs.sqlite
```

Use a unique filename per attempt. Existing snapshots are protected against overwrite. A failed suite can be recorded and returns a nonzero status. Do not add the suite counts together. Historical task flags, engine states and independent reviews have different denominators.

### Minimum entry for the next iteration

- Date, revision, affected epics, candidate artifact and intended user outcome
- Failure observed, evidence location, alternative explanations and first broken guarantee
- Changed mechanism, unchanged control, held-out case and budget if a live run is authorized
- Checks passed, failed, skipped or unavailable, including user-visible consequences
- Decision, rollback condition and one test that could change the decision

Keep raw databases, workspaces, prompts, provider receipts and unredacted files outside version control. No release decision follows automatically from a successful command.
