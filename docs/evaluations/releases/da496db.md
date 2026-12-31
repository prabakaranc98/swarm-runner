# 31 December 2026 · What happens at the final turn?

**Keep this nightly private.** Five agents ran concurrently in each of ten live studies. No agent ran two turns at once. A shared final turn gave every recipient a chance to see earlier messages. Many agents then sent new requests or updates too late for a response. Keep this option experimental. Use synchronized rounds as the baseline for joint delivery.

[Explore individual timelines and the checklist](da496db.html) · [Aggregate trace data](da496db-live.json) · [Software and study checks](da496db-checklist.md) · [Earlier scheduling comparison](2c6bf9f.md)

## The change and what it cost

Six live Sonnet 5.6 library teams used the same goal, tools, five slots, three turns, seeds 72–74 and $0.64 estimated ceiling per team. The control ran independently. The treatment kept turns one and two independent, deferred the last turn until earlier turns settled, included a final-turn notice and capped each action turn at four model replies. The intervention bundled these changes. Both arms could choose roles, post tasks, claim work, pass, review and edit.

| Library teams | Control | Shared final turn with reply cap |
|---|---:|---:|
| Finished under the local budget | 2 of 3 | 3 of 3 |
| Earlier deliveries without a later prompt | 14 of 98 | 0 of 61 |
| Final-turn deliveries without a later prompt | 6 of 17 | 28 of 35 |
| All deliveries without a later prompt | 20 of 115 | 28 of 96 |
| Calls | 198 | 145 |
| Reply-recorded input and output tokens | 498,176 | 380,961 |
| Estimated cost | $1.437592 | $1.221578 |
| Median observed time, including budget stops | 40.6 s | 50.4 s |
| Turns ending at the reply limit | 0 | 13 |
| Open or claimed tasks at the end | 1 | 3 |
| Completed runs with a receipt for the final guide | 2 | 2 |

Each delivery is a message–recipient pair grouped by the sender's turn. Missing a later prompt measures opportunity. The trace cannot establish that the recipient understood or acted on the content. A late update may be a simple completion notice. The counts include the control that exhausted its budget. The arms ran in separate batches with some overlap. This small comparison cannot separate timing, model variance, provider load and reply limits.

**The output check was too easy.** All six shared guides contained arrival, navigation, logging and repair checks. For example, the third treatment gave a concrete retest where a movable obstruction returned and the issue reopened. The first treatment produced a guide but left its task claimed. One control created two completed tasks for the same guide version. No guide was rewritten after the initial shared write. Across the six runs there were 40 failed task updates and 12 failed file writes. The trace includes stale task revisions, authors trying to complete someone else's output and attempts to overwrite an unread version. The stricter task receipt is now enabled for the standalone library example. It does not establish editorial quality.

## Could teams reconcile a market?

The first team made 25 distinct valid attestations, including 12 reciprocal pairs. Its ledger still described open obligations. The second team had a receipt lookup tool and additional instructions, with a lower cap. It called the lookup 38 times, had seven reciprocal pairs and never produced a ledger. **Neither passed the new objective.** The lookup remains opt-in.

A pair requires two different enrolled agents, the same trade label and earlier messages from each peer routed to the other. Self-attestation, wrong recipients, future deliveries and repeated use of a delivery by one recipient do not count. A matching structured entry must also appear under the settlement heading of the final ledger. The grader checks records against recorded participation. It cannot prove that the content had value, all obligations were fulfilled, or a claim in free text was true. Three historical market passes used a weaker structural check and remain in the history.

## Did diversity help on unseen data?

| Fuel economy | Immediate measurement sharing | Previous-round team snapshot |
|---|---:|---:|
| Measurements / settings / feature families | 19 / 15 / 8 | 21 / 16 / 11 |
| Saved model files | 4 | 5 |
| Invalid JSON replies | 13 | 12 |
| Mean absolute error in mpg | 3.06578 | 3.74435 |
| Interval coverage | 96.7% | 96.7% |
| Interval score, lower is better | 21.5357 | 22.3759 |
| Held-out objective, lower is better | 5.33847 | 6.31013 |
| Reference model | 6.12501 | 6.12501 |
| Delivery | Missing report | Budget stop, missing report |

The validation winners faced the same 60 unseen cars from 1981–82. The reference used weight and year and had a mean absolute error of 4.04683 mpg, 85% coverage and an interval score of 19.5848. Both teams reduced mean absolute error. The study [scores the worst annual mean absolute error plus 10% of the interval score](../../../engine/swarm_lab/experiments/mpg.py). Only the immediate team beat the reference on that combined measure. The snapshot team explored more feature families in this pair. One pair gives no reliable ranking. Both could send messages and inspect shared files. The automatic projections differ in recency, format and amount of history. The first team's designated editor failed both turns after malformed action envelopes. The second team also had a truncated reply. The harness now demonstrates the existing single-action format and directs retries away from nested batches. It still rejects malformed batches in full.

## Verification boundary

These ten private studies recorded 640 Anthropic Sonnet 5.6 calls and $5.449050 in local cost estimates, with no unsettled calls. Across the latest $15 allowance the total is $14.366480 estimated plus $0.201530 held for eight earlier unconfirmed calls. About $0.43 remains. Provider invoices may differ. No live workers remain.

The runs were incremental. Controls preceded the intervention. The treatment used a final-turn notice. Earlier reminders, simpler JSON instructions, task conflict feedback, grant checks, the stricter SDK task receipt and its detached refresh fix were verified offline afterward. The receipt lookup was added for the second market run. It is disabled by default in the candidate. No live result establishes a benefit from the later edits.

A reviewer reproduced an impossible one-reply panel, an inflated low-cap preview, missing work-board evidence after a workspace refresh and a legacy market plan without any confirmation grants. Regression tests now exercise the panel and preview limits, a museum catalog revision and disconnected trade partners. The release plan grants the tool to every market participant. The queue display labels barrier waiting.

The final engine suite passed 770 checks with 40 skips. The overlapping archive suite passed 131 with one paid Mistral probe skipped. All checklist groups had results. The historical dashboard now covers 167 completed or terminated live runs and 24 studies. Fourteen studies have a historical pass, six ran without a pass and four remain untried. Grades reflect the checks in force for each run.

The private wheel installed from committed engine sources in an isolated macOS Python 3.13 environment. SHA-256 is `7791498d3af2688a80de605f4e5e1b628c9632187593359e3735c793eb980fe9`. TypeScript and the changed UI lint checks passed. The local page and API returned the ten studies, timing and settlement data. Browser rendering was not independently inspected for this build.

## Next release gates

1. Separate the reply limit from final-turn synchronization in a randomized comparison. Include an unfamiliar task. Track time to first shared draft, number of distinct revised versions, response opportunity and the cost of unresolved obligations.
2. Test the simpler action envelope against the failures above. Verify successful resubmission and require both a model and an integrated report. Keep predictive performance separate from delivery.
3. Compare optional lookup against a bounded notice of changed receipts. Measure repeated polls, actual writes and independent review of the final ledger. Keep all strategy choices in the study.
4. Run new live teams against the version-bound task receipt. Require blinded output review before promoting a default. Repeat with different team sizes and a separate installation.

## Reproduce from the private archives

The following reads the explicitly indexed local campaigns and makes no provider calls. Raw prompts, board text and private workspaces stay outside the published tree.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/audit_coordination.py closing-control closing-window market-settlement market-visible exploration-timing > .swarm-lab/window-summary.json
SWARM_CLOSING_ROOT=../.swarm-lab SWARM_RECHECK_ROOT=../.swarm-lab sh docs/evaluations/releases/archive-checks.sh -rs
python3 docs/evaluations/releases/render_checklist.py docs/evaluations/releases/da496db-checklist.json docs/evaluations/releases/da496db-artifacts.json .swarm-lab/window-report.html .swarm-lab/window-summary.json
```

See the [SDK guide](../../../examples/README.md) for offline previews and the [release procedure](README.md) for engine checks.
