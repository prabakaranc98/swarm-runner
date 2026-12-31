# Running the swarm checklist

Start with the [ordered manifest](manifest.json). Each group has a stable ID, a guarantee to test and the modules that exercise it. Each study has a family and a separate review criterion. A new engine test module or built-in study must be assigned before recording another result. New SDK studies also need a trusted preview configuration in `example_plans`. The controller never executes code named by the manifest.

## Check one layer

Run from the repository root with the engine development environment installed. The first command prints an offline preview. The second prints the pytest command for one group. The third runs that group.

```sh
engine/.venv/bin/python engine/scripts/check_manifest.py
engine/.venv/bin/python engine/scripts/check_manifest.py --group 05-turn
(cd engine && .venv/bin/python -m pytest -q tests/test_agent_turn.py tests/test_turn_boundaries.py tests/test_observation_recovery.py tests/test_durable_activations.py)
```

Read groups 01–04 first. They cover storage, permissions, provider responses and budget admission. Follow one action through groups 05–06, then a peer update through 07–09. Verify the delivered version and review in 10–11. Repeat from the public SDK and run the domain grader in 12–13. A failed use case should lead back to the earliest broken guarantee. Add the smallest reproducer there. Retain the original failure.

## Record a candidate

Use a clean main checkout. Follow [the engine and archive instructions](releases/README.md#check-the-engine) to create JUnit reports in a fresh `$out`. Only operators with local archives should supply the archive report and database paths. With no archives, use just the engine report and omit `--archives`. The report distinguishes unavailable history from zero observations.

```sh
revision=$(git rev-parse --short HEAD)
engine/.venv/bin/python engine/scripts/check_manifest.py \
  --junit "$out/tests.xml" "$out/archive.xml" \
  --archives engine/data/runs.sqlite .swarm-lab/*/runs.sqlite .swarm-lab/*/*/runs.sqlite \
  --out "docs/evaluations/releases/$revision-checklist.json"
```

This creates a JSON snapshot and companion Markdown table. Add `--prior docs/evaluations/releases/PREVIOUS-checklist.json` with the previous filename to compare groups, budgets, provider compatibility and study totals. Preserve failed snapshots. Choose a new filename for another attempt. Input hashes identify reports, without proving build provenance. The command exits nonzero on failed checks, missing modules in supplied reports or invalid inventory. Skips, blocked previews and historical failures remain visible for an operator decision. A zero exit alone cannot authorize release.

## Evaluate a use case

1. Freeze the task, population, held-out inputs, visible tools, spend cap, model, baseline and review rule before launching. Use real completions for behavioral claims. Start with one seed per condition for diagnosis, then repeat with new seeds before claiming a reliable improvement.
2. Count all starts and separate incomplete, budget-stopped, failed, unscored, completed and accepted outcomes. Inspect the final bytes, write identity and review of that exact version. Retain incomplete submissions when assessing the team.
3. Measure what each actor could see, when it arrived, which version they read and what changed afterward. Compare peak model overlap with the intended concurrency. Acknowledgement and influence require different evidence.
4. For comparable tasks, use solo and equal-budget team controls. Cross 5, 6 and 7 agents with one changed coordination mechanism at a time. For social studies, record distributions and counterfactuals. Consensus or leadership can be an observation even if neither was the goal.
5. Record the first failure, competing explanations, change, replay result, fresh result and next test under [release evidence](releases/README.md). Keep raw transcripts and provider receipts private. Add a new row for a new use case without changing the agent loop.

## Reference comparison

The [LangGraph replay](../../examples/langgraph_replay.py) compares recorded batches and checkpoints. A fresh decision benchmark requires a separate protocol. Give both implementations the same tool schemas, evidence, starting prompt, action allowance, completion budget and stopping rule. Randomize launch order and keep the model fixed. Record attempted and delivered actions, input/output tokens, cost, errors, time and held-out result. Compare the single-agent loop first. Then match the peer visibility and scheduling policies for a team comparison. Keep orchestration choices separate from provider changes.

## Inspect the output files

With the same private database list as the checklist, reconstruct the saved deliverables using the engine's read-only output projection. The HTML view joins study counts to file and review counts. It contains aggregate data only and opens locally without a server. Use a fresh output name each time.

```sh
dir=docs/evaluations/releases
engine/.venv/bin/python "$dir/check_artifacts.py" engine/data/runs.sqlite \
  .swarm-lab/*/runs.sqlite .swarm-lab/*/*/runs.sqlite > "$out/artifacts.json"
python3 "$dir/render_checklist.py" "$dir/$revision-checklist.json" \
  "$out/artifacts.json" "$out/checklist.html"
```

A file is readable if the output projection can verify its ledger identity and content. A run with files may still lack required deliverables. Version acceptance requires a recorded review gate tied to the current writes. The absence of that gate cannot establish rejection. Historical studies can predate the current file and review contracts.

## Repeat the four matched replays

Use the [isolated LangGraph environment](releases/970857a.md) and a Python environment with NumPy for the independent check. The four result rows follow argument order.

```sh
PYTHONPATH=engine .swarm-lab/lg-check/venv/bin/python examples/langgraph_replay.py \
  .swarm-lab/field-trials/dispatch_search-0/runs.sqlite \
  .swarm-lab/field-trials/dispatch_search-1/runs.sqlite \
  .swarm-lab/field-trials/fuel_economy-0/runs.sqlite \
  .swarm-lab/field-trials/fuel_economy-1/runs.sqlite
python3 docs/evaluations/releases/check_field.py
engine/.venv/bin/python docs/evaluations/releases/check_syntax.py
```

The syntax check includes the newsletter trial as a fifth source. The regrader targets these four known complete trials. Failed and missing runs belong in the broader inventory. A comparison on another family needs its own safe tools and scoring rules.

## Attach a separate model comparison

The [paired Sonnet example](../../examples/README.md#compare-individual-decisions-with-langgraph) stores a local journal outside the standard swarm databases. Keep these component observations out of historical task totals. With all three journals available, build a second report with the live decision panel.

```sh
python examples/audit_decisions.py > "$out/live.json"
python3 "$dir/render_checklist.py" "$dir/$revision-checklist.json" \
  "$out/artifacts.json" "$out/with-decisions.html" "$out/live.json"
engine/.venv/bin/python "$dir/check_envelopes.py" engine/data/runs.sqlite \
  .swarm-lab/*/runs.sqlite .swarm-lab/*/*/runs.sqlite
```

Only attach comparison data that belongs to the study under review. The compatibility scan measures how the current parser classifies previously admitted replies. It never dispatches their commands.
