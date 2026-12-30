# Did the agents receive the goal and deliver the work?

December 30, 2026 · Local, private live trials

The initial audit covered 94 finished live runs across different versions and studies. Of 64 recorded unmet goals, 29 had a deliverable, 23 had a missing deliverable, five had an invalid one and seven had no recorded delivery state. Nineteen stopped at the review limit. This mixes studies and panel replays, so it cannot estimate production reliability.

## What the team saw

In each of the five runs below, all ten agents received the exact common goal, shared brief and their own assignment in the first recorded system prompt linked to a reply. Prompt visibility does not establish understanding. A saved plan means an explicit plan tool succeeded. Private reasoning is unobserved.

| Open the team’s outputs | Messages | Agents saving plans | Shared writers | Full message deliveries / addressed pairs | Outcome |
|---|---:|---:|---:|---:|---|
| [Calendar](http://127.0.0.1:4317/runs/8e072b129135448bb29682a3d0a0d7ab#artifacts) | 24 | 3 | 4 | 93 / 104 | Missing strategy.md, calendar changes requested |
| [Newsletter A](http://127.0.0.1:4317/runs/42e32e39b9a541d8b847b400f072810e#artifacts) | 16 | 2 | 4 | 24 / 24 | Four files approved, evaluator judged ready |
| [Newsletter B](http://127.0.0.1:4317/runs/f1b9be181237453e9ebbecd4f96dcc4f#artifacts) | 25 | 3 | 4 | 63 / 63 | Owner edition disputed at review limit |
| [Forecast A](http://127.0.0.1:4317/runs/6e69750229a7497aaae402891f0c2dda#artifacts) | 12 | 5 | 1 | 91 / 92 | Peer accepted, numerical target missed |
| [Forecast B](http://127.0.0.1:4317/runs/0b143dd8fb8b4feebbc72b0520352b29#artifacts) | 12 | 2 | 9 | 52 / 52 | Peer accepted, numerical target met, one contribution missing |

Delivery counts match message IDs to recipient prompts, excluding excerpt-only matches. Broadcasts count once per recipient. Explicit citations in shared writes rose from zero to three between the forecasting runs. An uncited message may still have been used. The failed newsletter sent seven messages before its first shared write. The accepted one sent one. These observations do not identify an optimal amount of discussion.

## Test the handoff from exploration to publication

Both [forecasting](forecast.md) runs used seed 7, four Luna agents, one Mistral Large, three Flash and two Nano. Each peaked at ten concurrent model calls. The team could explore for two rounds, review in the third and repair in the fourth. Two distinct current reviewers were required. The first team stopped after review. The second entered repair and corrected a stale runner-up ranking after a later submission. One critic also objected to a width claim that already specified half-width, illustrating why objections need verification.

| Measure | Forecast A | Forecast B |
|---|---:|---:|
| Distinct fitted configurations | 20 | 16 |
| Published valid models | 1 | 9 |
| Turns ending at the step limit | 14 | 9 |
| Objective on the 60 test cars, lower wins | 6.27422 | 5.65467 |
| Reference on the same cars | 6.12501 | 6.12501 |
| Tokens | 656,960 | 726,347 |
| Estimated team cost | $0.18883 | $0.20491 |

The focused run added study-declared reminders after a successful fit without a valid submission. Eight agents saw a reminder. Focus also changes prompt selection and draft guidance, so this comparison cannot isolate the reminder. The host never chose the model features or authored report content. A separate NumPy implementation verified all ten submitted models, both selections and both reference scores.

The second team beat the reference by 7.7% but its interval covered 58 of 60 cars against a nominal 90% target. Agent a006 loaded data, passed twice and joined review without fitting a model. The evaluator raised this as a collaboration concern. Publishing every agent’s work is a study expectation, separate from the scored file and prediction checks. Additional guidance now covers the period before the first fit. This last change has only been replayed offline. The next test should isolate the cue with repeated seeds, new held-out data, and matched solo and team budgets. Never select a new model by optimizing against these reused test years.

## Independent evaluator

Use the [CLI](../../engine/scripts/evaluate_outputs.py) on a completed live teamwork run. The default preview reports coverage and a local reservation. Add `--live` for one paid Mistral request. This is opt-in for each run. The dashboard displays the latest validated result for the matching file snapshot. Refresh the page after a new review. A browser read never starts a paid review.

```sh
engine/.venv/bin/python engine/scripts/evaluate_outputs.py 0b143dd8fb8b4feebbc72b0520352b29
engine/.venv/bin/python engine/scripts/trace_evaluation.py 6e69750229a7497aaae402891f0c2dda 0b143dd8fb8b4feebbc72b0520352b29
```

The evaluator receives public study instructions, ledger-verified shared files, aggregate activity and study measurements. It cannot call tools or change the run. It checks delivery, correctness, usefulness and collaboration. Quotes must occur in supplied evidence. The model does not execute code, render a page or establish factual correctness by quoting a file. Inspect the evidence and the recommended test before acting. The run’s actual success flag is independent of the evaluator.

Ten evaluator attempts across five teams cost an estimated $0.10504 including rejected responses. Two incomplete reviews, an unverifiable quote and a missing product citation were rejected. One early review rated collaboration positively despite a single submission. The updated evaluator received per-tool participation and submission counts and flagged that gap. The five visible reviews span different rubric versions and models. Avoid comparing their verdicts as calibrated scores.

The read-only code reviewer identified false readiness on failed or missing work, excerpt separators counted as evidence, and 345 replies in two legacy runs without turn IDs. Replay tests now reject those readiness and citation cases and report missing linkage as unscored. Unknown provider usage retains its reservation. Inspect the separate `output_reviews` table alongside run budgets for total spend.

## Local regression checks

The following tests use existing private run IDs without making provider requests. They cover quote integrity, contradictory readiness claims, contribution prompts, ledger changes, repair assignment and historical prompt linkage.

```sh
cd engine
SWARM_UNLINKED_IDS="8e774fca1d0b49af83f09b6489ab6bb6 c9583a8b033e428e95ebff2d742256f1" \
SWARM_UNSTARTED_ID=0b143dd8fb8b4feebbc72b0520352b29 \
SWARM_EVALUATOR_IDS="0b143dd8fb8b4feebbc72b0520352b29 6e69750229a7497aaae402891f0c2dda 8e072b129135448bb29682a3d0a0d7ab 42e32e39b9a541d8b847b400f072810e f1b9be181237453e9ebbecd4f96dcc4f" \
.venv/bin/python -m pytest -q tests/test_output_evaluator.py
```
