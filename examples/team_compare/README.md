# Matched team decisions

[Study, failures and next experiments](../../docs/evaluations/frameworks/README.md) · [Interactive traces](../../docs/evaluations/frameworks/teams.html)

This example compares four execution paths under one team protocol. Everything here is optional. Installing the Swarm Runner engine does not install the other frameworks. This is a research harness for local private use. It uses POSIX file locking.

## Verify without model calls

From the repository root, use a separate Python 3.13 environment. The tested dependency set avoids incompatible CAMEL imports with MCP 2 and an incompatible Anthropic message type. Only the principal libraries are pinned.

```sh
T=examples/team_compare
P=.swarm-lab/framework-env/bin/python
uv venv .swarm-lab/framework-env --python 3.13
uv pip install --python "$P" -e ./engine -r "$T/requirements.txt"
"$P" "$T/run.py"
"$P" -m pytest -q "$T"
```

The default invocation prints the plan size and versions. Tests for the published data run offline. One additional test needs the private campaign archive. It verifies every recorded input, delivery, score and numeric evidence sequence. The raw archive contains private prompts and model outputs. Keep it out of version control.

## Run a fresh paid study

The first two commands below with `--live` together reproduce the main design. The other two are optional diagnostics. These send the task data to Anthropic using the locally configured `ANTHROPIC_API_KEY`. Check the local Sonnet rate card before starting a new campaign. Each new root starts a new spending allowance. The estimated ceiling is $5.75 per campaign, with no cross-directory account limit. The original pilot used a separate $0.24424 before this study. Do not recreate a directory after an interruption.

```sh
umask 077
R=.swarm-lab/my-matched-study
"$P" "$T/run.py" --root "$R" --live --teams 24 --parallel 2
"$P" "$T/run.py" --root "$R" --live --resume --parallel 4
"$P" "$T/extend.py" "$R" --live
"$P" "$T/replay_limit.py" "$R" --live
```

The second block permutes framework order, reverses the pattern order within each task and redraws voting priority. Repeats reuse inputs. The extension requires the completed 48-team plan, preserves its audited scores in `base-verified.json` and shares its exclusive lock, ledger and cap. The final diagnostic only accepts a complete block of truncated lead finals. It reserves the entire replay upfront against the residual estimate, in a single-use subdirectory. It sends the four unchanged prompts directly to Sonnet. No team score is replaced. A new run may have different outcomes and may be ineligible for that diagnostic.

A request is reserved before dispatch. The estimates use a conservative byte allowance and provider-reported tokens. There is no guarantee about the invoice. The main run refuses changes in the code, inputs or recorded versions, duplicate dispatches, unsettled calls and paid stages without a delivery record. An interrupted extension or diagnostic needs manual reconciliation. Never delete a journal to enable a retry.

## Replay and inspect

```sh
"$P" "$T/audit.py" "$R" --export "$R/scores.json"
"$P" "$T/render.py" "$R" "$R/teams.html"
"$P" "$T/replay_limit.py" "$R"
```

Append `--pilot .swarm-lab/framework-trial` to the audit and render commands only when checking the original pilot. The audit requires complete blocks. It replays all board snapshots from accepted messages, validates the recorded provider input digest, rechecks raw decisions, checks per-call token charges and overlapping intervals, and requires the grades to match. A delivery discrepancy stops export for review. The exported timeline holds actor, stage, relative start in seconds, duration and outcome or vote target. No free-form agent text is exported.

## Where to extend

- Add a problem with public rules, five private shards, an objective, baseline, width and canonical answer key in `problems.py`. Keep gold answers outside prompts. Define feasibility separately from optimality.
- Define visibility, wave membership, action schema and admission rules in `protocol.py`. The example intentionally fixes five agents. The engine supports other sizes.
- Add a native invocation and dispatcher in `adapters.py`. Verify the exact outbound message and final decoded content. Isolate package-specific options here.
- Keep provider limits and spend control in `run.py`. The experiment's HTTP journal owns usage. The internal adapter's zero-cost placeholder is unsuitable for billing or provider latency comparisons.
- Preserve a frozen study before changing the implementation. Changing an input or protocol creates a new comparison. Do not resume a different design against a paid archive.
