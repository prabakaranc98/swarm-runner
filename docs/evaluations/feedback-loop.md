# How to improve a swarm from a failed turn

December 30, 2026 · Private mixed-provider trials · Local research preview

**A team can produce an accepted result while a reviewer silently fails.** The [four approved newsletter files](http://127.0.0.1:4317/runs/42e32e39b9a541d8b847b400f072810e#artifacts) demonstrate both. All three editors revised their assigned editions. A single reviewer reached the step limit without two requested decisions. Peers covered both files. Read the [process checks](writer-gates.json) alongside the work.

## Operator procedure

1. **Encounter a failure.** Start at the artifact. Write down what a reader should be able to do, which condition failed and which file version they saw. Open **Who did what**, then the messages, tool receipts and prompt that preceded the decision. A job assignment, a valid action, a successful write, and a peer approval are separate events.
2. **Turn it into a test.** Preserve the original run ID, agent, activation, attempt, version and event or trace sequence. Keep prompts and outputs private. Use an unrelated task to test the mechanism. For example, moving a data source to a new version must invalidate the report review even when its bytes are unchanged.
3. **Change one behavior.** Use the smallest applicable layer. Fix stale references in the harness, missing permissions in the study, and idle loops in scheduling. An agent can propose a change. Apply changes to a separate trial with the same inputs and budget. Never let the subject change its score, tools, budget or prior votes.
4. **Test consequences.** Replay the failing input without executing model actions. Then run the real team. Compare the intended metric, output quality, review completion, cost, unknown calls and coordination. Include failures and incomplete work. Missing evidence is unscored. Repeat across seeds, roles and a different task before changing a default.
5. **Keep or roll back.** Require agreed pass conditions and independent user evaluation. Preserve a failing release check even when the product happens to ship. Do not retry paid work automatically. Each new study consumes the remaining campaign allowance.

The CLI takes arbitrary study IDs and JSON rules. The [example rules](review-gates.json) are for a checklist study with peer review. Replace them with the applicable conditions for discovery or social research. A peer vote is inappropriate as a universal proxy for success.

```sh
# From the repository root. Read-only. Expected exit 1 for this pair.
engine/.venv/bin/python engine/scripts/trace_evaluation.py \
  491d831f7f884c23841eee3ac29a5acb 42e32e39b9a541d8b847b400f072810e \
  --compare --rules docs/evaluations/review-gates.json --enforce --summary
```

The first ID is the baseline. The second is the candidate. Only candidate checks govern the exit code under `--compare`. The report lists configuration keys that changed. Equal configurations do not establish causal attribution. Omit `--summary` for per-agent examples and repair paths. Omit `--enforce` to explore results. Without `--compare`, enforcement covers every selected run. The CLI never calls providers.

## What the agents did

The [audit of 92 historical live trials](replay-findings.json) found 22 stops for missing deliverables, four for invalid deliverables and 19 at the review limit. Within a single round, agents reopened a page in 69 trials. At least one turn reached the step limit in 62 trials and invalid JSON occurred in 68. These counts overlap. The trials span different versions, objectives and panel replays, so pooling them into a single success rate would be misleading.

All teams below used GPT-6 Luna, Mistral Flash, Nano and Large, with ten agents, seed 7 and ten concurrent slots. The agents chose their actions. All completed trials peaked at ten simultaneous provider calls with zero same-agent overlap. [Usage and timing](live-recall.json) count settled attempts separately from prompt events. [Review history](recall-reviews.json) records assignment outcomes.

| Run | What reached the user | What failed |
| --- | --- | --- |
| [Calendar](http://127.0.0.1:4317/runs/f69c9373d14f4731a71415fa91bb60d3#artifacts) | A landing page and interactive calendar, plus an approved plan and decision | Both pages needed changes. The strategy was missing. The team exchanged 23 messages but made no file handoff. A substitute read six files or pages, then passed without a write. Two of six assigned corrections landed. |
| [Newsletter baseline](http://127.0.0.1:4317/runs/491d831f7f884c23841eee3ac29a5acb#artifacts) | Four saved files, two approved. A verified private handoff was cited in shared work. | One of three assigned corrections landed. A student edition had three rejected revisions of 202, 201 and 200 words against a 90–180 word range. |
| [Interrupted attempt](http://127.0.0.1:4317/runs/22e246beede84c2f8896476e68bf112b#artifacts) | Shared work is preserved. | The process exited in round three. The [usage reconciliation](interrupted-round.json) recovered 162 settlements and retained two unknown reservations. Its elapsed time includes time until reconciliation. Exclude this run from quality comparisons. |
| [Newsletter rerun](http://127.0.0.1:4317/runs/42e32e39b9a541d8b847b400f072810e#artifacts) | A shared pitch and editions for students, owners and teachers. Four files approved. All three corrections submitted. | Four of six rechecks recorded. Agent a008 repeatedly opened the same three files after all prerequisites were present. Neither the absence of a verdict nor an explicit pass is an approval. |
| [Newsletter repeat](http://127.0.0.1:4317/runs/f1b9be181237453e9ebbecd4f96dcc4f#artifacts) | Both corrections and all five rechecks submitted. Three files approved. | The owner edition hit the review limit. The [process comparison](focus-gates.json) failed. Neither the cue for repeated recheck reads nor the writer retry was triggered. |

The accepted newsletter includes a five-question quiz, a product-fit reply and an offline fraction exercise. The student exercise asks the reader to answer aloud even though the free chat may only accept text. Usability still needs a reader test. No newsletter was sent. There was **no size rejection** in the approved rerun, so it did not exercise the revised retry prompt.

## Matched model inputs

In the repeat, a004 saw the entire second version of the owner edition at event 958. After a required pitch read, only 350 characters starting at offset 573 remained at event 980. A worked example used May dates. The omitted template already used `[day/date]` and `[time]`. The reviewer mistakenly described the template as hardcoded. Another reviewer, a006, also questioned whether the task fit the time available. That concern needs a timed reader test.

These small comparisons alternate order within four pairs, using one original input each. No workspace action or vote is executed. The observations concern action proposals only. A valid verdict can still be wrong.

| Intervention | Original input | Changed input |
| --- | --- | --- |
| [Flash, calendar](paired-review.json) · add the exact 350-character section of the version already opened | Two incorrect objections about disabled controls and two rereads | Three approvals and one reread. The actual January and December boundary controls were checked in a browser. |
| [Large, newsletter](paired-writer.json) · return the complete rejected draft and tell the writer how much to remove | Zero in-range revisions. Three overlong and one without a parsed action. | Two in-range proposals at 180 and 176 words. Two attempts without an in-range write. |
| [Nano, newsletter](paired-focus.json) · focus a cycling reviewer on the repeated complete target | No proposed verdict on the target | Three proposed verdicts, two approvals and one change request. One reply produced no parsed action. |
| [Luna, owner edition](paired-target.json) · restore the entire 1,025-character target after reading the pitch | Three reads and one other response, no approvals | Four proposed approvals. Test on flawed drafts as well as corrected drafts before drawing a conclusion about accuracy. |

Reconstruct locally with no spend using the following commands. The optional `--live` flag resends private input to its original provider and incurs charges. Keep a separate campaign ledger for direct probes.

```sh
engine/.venv/bin/python engine/scripts/review_probe.py aeb719221b424669b2a8cb9c7b3f61c2 --objection 1700 --read 2057 --decision 2095
engine/.venv/bin/python engine/scripts/writer_probe.py 491d831f7f884c23841eee3ac29a5acb --rejection 863 --retry 870
engine/.venv/bin/python engine/scripts/review_probe.py 42e32e39b9a541d8b847b400f072810e --focus-prompt 979
engine/.venv/bin/python engine/scripts/review_probe.py f1b9be181237453e9ebbecd4f96dcc4f --focus-prompt 980 --restore-target
```

## Boundaries for reusable studies

The [passage audit](recall-coverage.json) verified 507 recalled passages across four runs with no recorded mismatches. The latest change restores a whole short recheck target when work focus and passage recall are enabled, the current version was already shown in full and it fits the existing evidence allowance. Otherwise the bounded excerpt remains available. This change has been checked on the captured input and in local tests. Its effect on a complete live run remains unmeasured.

- **Individual harness.** Passage recall ranks earlier reads from the same activation against current criteria and objections. It shares the existing evidence allowance with recent reads and one complete unsaved retry draft. The [passage audit](recall-coverage.json) checks fitted references and source text. It cannot prove a model understood a passage. A rejected draft supplies no valid read reference. The draft drops out on a newer write, a turn boundary or insufficient space.
- **Review.** Only a current, fully displayed read can advance review readiness. With work focus enabled, a repeated complete target in a multi-file recheck gets a single decision cue. The agent chooses whether to approve, object, seek new evidence or pass. Reviewers cannot approve their own files.
- **Delivery.** The Outputs section lists the study's declared submissions and recognized dynamic paths. It serves verified shared text only, up to 512 entries and 8 MiB in total. ZIP exports preserve relative paths and refuse a changed snapshot. Private memory, search logs and hidden files are excluded unless a study explicitly classifies a public text file as a deliverable. The recorded preview and current workspace may differ. An unverifiable older file is excluded from the ZIP. A saved file alone cannot earn a review badge. Treat downloaded code as untrusted.
- **Runtime.** An OS lock identifies the current local owner of a teamwork run. An idle scheduler checks for a stop request from another process. An interrupted independent job may resume from an eligible checkpoint. Synchronized rounds cannot resume mid-round. Inspect `engine/.venv/bin/python engine/scripts/interrupted_round.py RUN_ID` before using `--close` to record failure. No inference from elapsed time. Never overwrite a larger recorded cost or infer free usage from an absent journal. Legacy lockless jobs need independent proof their process exited. This does not establish distributed crash safety.

## Local regression suite

Ordinary host tests use temporary workspaces. The environment variables below opt in to additional checks using the original local database. Anyone without the private traces can run the same files without those variables. The historical cases then skip.

```sh
cd engine
export SWARM_PASSAGE_CASE=aeb719221b424669b2a8cb9c7b3f61c2
export SWARM_RECALL_IDS="f69c9373d14f4731a71415fa91bb60d3 491d831f7f884c23841eee3ac29a5acb"
export SWARM_WRITER_CASE=491d831f7f884c23841eee3ac29a5acb
export SWARM_FOCUS_CASE=42e32e39b9a541d8b847b400f072810e
export SWARM_TARGET_CASE=f1b9be181237453e9ebbecd4f96dcc4f
export SWARM_INTERRUPTED_ID=22e246beede84c2f8896476e68bf112b
export SWARM_LEGACY_ID=c9583a8b033e428e95ebff2d742256f1
.venv/bin/python -m pytest -q tests/test_passage_recall.py tests/test_outputs.py tests/test_interrupted_round.py
```

## Remaining experiments

- [Two further trials](research-flow.md) tracked search, transfer, opening, prompt exposure, link overlap and explicit attribution. Verify the first explicitly credited transfer in a final submission. Ask a replacement writer to identify missing inputs before giving up. Preserve the option to decline unsupported claims.
- Compare one agent, a pair, a communicating team, and a team with isolated assignments at the same cost. Randomize model-to-role assignments across repeated seeds. Measure reviewer disagreement, source coverage, intervention frequency and blind reader preference.
- Check that incentive changes affect who contributes and whose proposals are adopted. Report author concentration, dissent survival, independent evidence and held-out objective values separately. Do not reward message volume.
