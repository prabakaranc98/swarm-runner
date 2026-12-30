# Can a mixed swarm forecast fuel economy under a changing market?

[Compare four live trials](http://127.0.0.1:4317/evaluations#forecast) · [Run with ten agents](http://127.0.0.1:4317/configure?study=fuel_economy) · [Submitted models, reports and activity](mpg-results.json) · [Cost and communication audit](live-mpg.json)

## Problem and data

The first four trials below predate the [two reviewed runs and independent output evaluation](output-review.md). Their original success flags measured delivery. New runs require beating the held-out baseline as well.

R. Quinlan (1993), [Auto MPG](https://doi.org/10.24432/C5859H), UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Starting with the 398 observations in the UCI file auto-mpg.data, we omitted vehicle names, converted whitespace to CSV, used blank fields for unknown horsepower, added headers and split by model year. No rows were dropped.

| File | Years | Cars | Availability |
|---|---|---:|---|
| [Training](../../engine/swarm_lab/experiments/mpg_train.csv) | 1970–78 | 280 | Each agent can import a private copy |
| [Validation](../../engine/swarm_lab/experiments/mpg_validation.csv) | 1979–80 | 58 | Repeated comparisons permitted |
| [Test](../../engine/swarm_lab/experiments/mpg_test.csv) | 1981–82 | 60 | Host evaluator only during the trial |

Predict miles per gallon and give a 90% prediction interval. Minimize the worse year's mean absolute error plus 0.1 times the average interval score. A car's interval score is the full interval width plus 20 times the distance of its true MPG outside the interval, zero extra inside. Bias means predicted minus observed MPG. Negative values indicate underprediction. Coverage close to 90% on one small sample cannot establish calibration.

The operator specified a model family, tool access, team goals, seed 7, two rounds and ten execution slots. Every trial had four Luna agents, three Flash, two Nano and one Large. The model calls were live. Agents chose hypotheses, features, ridge penalties and interval radii, wrote code or used the fit tool, shared results and drafted the report. The host supplies a standardized ridge regression solver, training-only median imputation and a deterministic ranking. It tests only the lowest validation objective in each run, with ties broken by agent ID. The winning submission is a scoring rule, not evidence of a collective vote. Agents were not given test results from earlier runs.

The reference uses weight and year, ridge 1 and a seven-MPG half-width. It scores 10.40126 on validation. A ten-agent study is a test of the harness and its evidence flow. It cannot establish that ten agents outperform a single analyst without a matched solo comparison.

## Changes between trials

1. [Initial attempt](http://127.0.0.1:4317/runs/ea7c3ca43fb447958d061a3e4af17d83#work). The study listed the tools and goals but omitted the action format. The harness had tied the format to an unrelated peer-review notice. All ten models replied. Thirty-eight of forty replies failed parsing, two passed their turns and there were zero tool calls.
2. [Action format](http://127.0.0.1:4317/runs/9edbb943f0dd49dab3737c08ea521b73#work). The shared harness supplied the JSON envelope and allowed tools. Agents ran 116 fits across 62 distinct configurations and four successful Python checks. Only a003 submitted a valid model. No messages or report. Large batches used up the turn or failed as a whole when one action was malformed. The model still scored well on unseen data.
3. [Short batches and remaining budget](http://127.0.0.1:4317/runs/779b14d40bdb4ce39f9b2bfff8f36053#work). The harness asked for one or two actions at a time, showed remaining tool capacity and accepted structured objects for JSON files. Nine agents submitted. Three ran a total of 15 successful Python checks. Of twelve directed messages, eight matched later prompts and four had no later prompt. The first report reversed the interpretation of bias. The editor replaced that draft but highlighted 9.84192, while a008 led at 9.76932. The old completeness test passed. The numerical audit exposed the gap.
4. [Shared ranking](http://127.0.0.1:4317/runs/e3fb663a48cb45cf9f1621adcef39489#work). The runtime exposed fresh validation measurements from public submissions in each agent's context. It defined the sign of bias and required the editor to record a single current selection. A stale selection fails even if the document is present. This check does not validate every sentence. A reviewer still needs to compare narrative claims to measured scores.

## Outcome on 60 unseen cars

**The team fixed its selection mismatch and missed the numerical target.** The latest model reduced average absolute error by 10.3% from 4.04683 to 3.63193 MPG, but wider intervals cost more. It covered 58 of 60 cars with a half-width of 11 MPG against 51 of 60 for the reference at 7 MPG. Its interval score rose from 19.5848 to 23.7035. The overall score was 6.32514 against 6.12501, 3.3% worse. Lower wins. It still underpredicted by 3.06 MPG on average.

| Trial | Invalid / replies | Distinct fits | Valid submissions | Messages | Held-out score |
|---|---:|---:|---:|---:|---:|
| Initial | 38 / 40 | 0 | 0 | 0 | — |
| Action format | 20 / 92 | 62 | 1 | 0 | 5.66325 |
| Short batches and budget | 17 / 153 | 21 | 9 | 12 | 5.77852 |
| Shared ranking | 31 / 155 | 22 | 7 | 9 | 6.32514 |

The final team made 60 fit calls, 22 distinct configurations, nine successful Python runs, five Python errors and one rejected stale write. Seven agents submitted, four messaged and three successfully ran Python. Six of nine addressed deliveries matched later prompts. Three had no later prompt. No explicit handoffs. The shared validation board may encourage agents to adopt each other's proposals. The shifts in performance across these single trials cannot isolate that effect.

The first report by a005 named a006 despite a better result. The editor read the same version three times and yielded. Agent a003 wrote the second version and correctly identified the tie. The shared file ledger shows a007 submitted the eventual winning configuration before a003, then a001 adopted the same specification and cited the other two. All three scored 9.39059. The ID tie-break chose a001. This is a concrete reason to track who originated a proposal separately from who won.

| Agent | Model | Fits | Successful Python runs | Peer reads | Messages | Shared writes |
|---|---|---:|---:|---:|---:|---:|
| a000 | Luna | 9 | 0 | 1 | 2 | 1 |
| a001 | Large | 1 | 1 | 2 | 2 | 1 |
| a002 | Luna | 6 | 0 | 4 | 3 | 1 |
| a003 | Flash | 4 | 5 | 7 | 2 | 2 |
| a004 | Luna | 11 | 0 | 0 | 0 | 0 |
| a005 | Flash | 5 | 0 | 0 | 0 | 2 |
| a006 | Luna | 7 | 0 | 2 | 0 | 1 |
| a007 | Flash | 1 | 3 | 11 | 0 | 1 |
| a008 | Nano | 7 | 0 | 10 | 0 | 0 |
| a009 | Nano | 9 | 0 | 12 | 0 | 0 |

[Final report and model ranking](http://127.0.0.1:4317/runs/e3fb663a48cb45cf9f1621adcef39489#artifacts) · [Agent-level timeline and messages](http://127.0.0.1:4317/runs/e3fb663a48cb45cf9f1621adcef39489#work)

The four trials used 910,343 tokens and an estimated $0.28464. All ten had client model calls in flight simultaneously in each trial. After trial four the harness began distinguishing a report version already seen by a given agent from one it still needs to read. The messaging example also stopped naming a specific recipient. These refinements have not had another paid trial.

## Verification

The [runner](../../engine/scripts/live_mpg.py) previews the study. Adding `--live` is billable. The [audit](../../engine/scripts/mpg_audit.py) accepts local run IDs and reads the recorded submissions, tool receipts and actual replies. Use `python engine/scripts/verify_mpg.py docs/evaluations/mpg-results.json` with NumPy to independently recompute each submitted validation result and both test models per scored trial. This verifier uses augmented least squares and does not import the runtime solver or execute agent code.

The four runs reuse the same dates. Do not choose a production model by taking the best test result across these iterations. Repeated validation, small cohorts and adaptive harness changes warrant a fresh holdout and repeated trials before claiming generalization.
