# Running the swarm checklist

[Master checklist](../master-checklist.md) · [Machine-readable manifest](manifest.json) · [Revision and decision evidence](release-repair.md)

## Operating agreement

1. Keep execution, policy and evaluation separable. The runtime owns elapsed time, isolation, admission and persistence. The harness offers tools, context and routes. A study owns its problem, information distribution and scoring. Keep expected answers in a grader or an explicitly configured read-only review.
2. Start from the deliverable or observable scientific question. Identify the smallest software checks that could explain a failure. Preserve the failing trace, add an unrelated regression case, then repeat with live models.
3. Measure useful contributions through evidence available to a recipient and changes to a version. Count scheduling overlap, messages, citations, task completion, review and outcome separately. A message board carries speech. A work board records claims and completion. A private handoff can use neither.
4. Keep the denominator. A stopped run, invalid decision, failed review or missing usage stays in the record. Charge uncertain calls conservatively and never silently rerun them. Treat a social result as an observation even if a task flag is false.
5. Use a new study to extend the system. No topic names, target answers, voting strategies or handoff phrases belong in the scheduler. Use a separate adapter for each external framework.

## Run an independent check

Run these from the repository root with the engine development environment installed. The first commands list the inventory, inspect a module and run only that module's tests. They make no paid calls.

```sh
engine/.venv/bin/python engine/scripts/check_manifest.py --list
engine/.venv/bin/python engine/scripts/check_manifest.py --module 05-turn
engine/.venv/bin/python engine/scripts/check_manifest.py --module 04-budget --test
```

For a study, use the preview to inspect the resolved model, enabled policy, output paths, planning estimate and cap. Use `--test` to run the linked software checks. A study can still have failing model trials after all its software checks pass. The reporting command without arguments previews all default configurations.

```sh
engine/.venv/bin/python engine/scripts/check_manifest.py --study notice_revision --size 6
engine/.venv/bin/python engine/scripts/check_manifest.py --study notice_revision --test
engine/.venv/bin/python engine/scripts/check_manifest.py --study public_goods --variant individual --size 5
```

Only `--live` launches a paid Sonnet 5.6 study. Supply an explicit positive spending cap and an unused directory. Estimates use local rates. Provider billing may differ. The command saves the configuration, database, workspaces and a terminal receipt. Keep the directory private. A nonzero exit can indicate a failed task even when execution finished. Inspect the receipt and database before taking further action.

```sh
engine/.venv/bin/python engine/scripts/check_manifest.py --study notice_revision --size 5 \
  --live --budget-usd 0.60 --directory .swarm-lab/my-first-notice
```

## Extend one module

Each `checks` row owns primary source paths under `engine/swarm_lab`, a guarantee and unique test modules under `engine/tests`. This is a map of key entry points. Shared imports may cross boundaries. Each `studies` row names the review criterion and `gates` used for focused testing. Put study-specific controls in the example or experiment. Register new SDK preview factories in `example_plans` in [the checklist runner](../../engine/scripts/check_manifest.py). Manifest paths never execute as code. The release command checks the entire test and study inventory, missing sources and unknown gates. Registered variants can vary incentive, topology, seed or reply allowance. They cannot change provider or spend cap. The aggregate checklist previews the default arm.

| Start here | Primary question | Failure evidence |
|---|---|---|
| 01 files, 02 tools | Who could read, execute or write? | Scope, grants, version and action receipt |
| 03 provider, 04 budget | Did a call complete and settle once? | Raw finish reason, usage, unknown hold |
| 05 turn, 06 context | Could the actor see the result and decide again? | Fitted prompt, private notes, read IDs |
| 07 communication, 08 work | Did another actor see the update and own the work? | Recipient prompt, task revision and linked output |
| 09 runtime | Were eligible actors running concurrently? | Peak calls, waits, stale leases and overlap by agent |
| 10 review, 11 traces | Which bytes were accepted and why? | Digest, write ID, independent verdict and supporting quote |
| 12 SDK, 13 domains | Can another user reproduce and judge it? | Clean launch, preserved configuration, external grader and review |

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
2. Count all starts and separate incomplete, budget-stopped, failed, unscored, completed and accepted outcomes. Inspect the final bytes, write identity and review of that exact version. Retain incomplete submissions when assessing the swarm.
3. Measure what each actor could see, when it arrived, which version they read and what changed afterward. Compare peak model overlap with the intended concurrency. Acknowledgement and influence require different evidence.
4. For comparable tasks, use solo and equal-budget swarm controls. Cross 5, 6 and 7 agents with one changed coordination mechanism at a time. For social studies, record distributions and counterfactuals. Consensus or leadership can be an observation even if neither was the goal.
5. Record the first failure, competing explanations, change, replay result, fresh result and next test under [release evidence](releases/README.md). Keep raw transcripts and provider receipts private. Add a new row for a new use case without changing the agent loop.

## Reference comparison

The [LangGraph replay](../../examples/langgraph_replay.py) compares recorded batches and checkpoints. A fresh decision benchmark requires a separate protocol. Give both implementations the same tool schemas, evidence, starting prompt, action allowance, completion budget and stopping rule. Randomize launch order and keep the model fixed. Record attempted and delivered actions, input/output tokens, cost, errors, time and held-out result. Compare the single-agent loop first. Then match the peer visibility and scheduling policies for a swarm comparison. Keep orchestration choices separate from provider changes.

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
