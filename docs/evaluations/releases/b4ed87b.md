# Release review · 30 December 2026

**Keep the local alpha for trusted operators. Hold external beta and production.** The engine can run concurrent teams. We have yet to demonstrate reliable completion, independent installation and recovery under a frozen release configuration. No new paid runs, deployment or distribution took place during this review.

[12 epics](../../release-plan.md) · [Current evidence](b4ed87b.json) · [Earlier evidence](c32cbea.json) · [Reproduce the checks](README.md)

## What changed

**E01 and E03 · Can a reviewer reconstruct the evidence behind a decision?** At `c32cbea`, the broad suite passed 684 checks and skipped 40. Enabling the private archives separately gave 110 passes, one skip and three failures. Two forecasting reviews and a newsletter review could no longer reconstruct their original evidence hashes.

All three hashes matched using the original code at `04d0b60`. Six new pressure diagnostics had entered the review prompt. In the newsletter case a changed communication audit also counted 23 messages where the original included two extra disagreement events. This was a change to what the reviewer saw. The saved submissions and reviews stayed untouched.

At `3280461` the review now has a versioned list of process fields. New reviews use v4. Replay of v3 reconstructs its message counting and exposure rules, checks the original hash and validates quotes. All three hashes matched. Two older v1/v2 reviews have quote checks only. Replay does not establish that a model would give the same judgment twice. The next regression test should capture a v4 review including a changed dependency.

## Checks on the candidate

The package and test sources are from `3280461`. Subsequent commits added the preview, archive commands and reporting. The full rerun and the snapshot both used `b4ed87b`. The dashboard sources were unchanged since the build at `c32cbea`. Both local wheels have version 0.4.0a7. Use their SHA-256 digests to distinguish them and assign a new version before distribution.

| Check | Result | Boundary |
| --- | --- | --- |
| Full engine suite | 686 passed, 40 skipped in 154.37 seconds | Includes software contract tests. No behavioral score. |
| Archive suite | 115 passed, 1 skipped | Paid Mistral deadline probe disabled. Suite overlaps the full suite. |
| Local wheel | 149 entries, packaged sources checked byte for byte. Earlier wheel rejected against current source | macOS, CPython 3.13.7, offline installation into a fresh environment outside checkout. One machine. |
| SDK | Install check and programme preview succeeded. All 26 organization previews matched the installed wheel | Configuration and estimates only. |
| Exploration matrix | 72 valid, 24 rejected out of 96 | All rejections were trials shared on a topology without all-to-all visibility. |
| Dashboard | Lint and Next.js 16.5.3 production build passed in a separate source copy with existing dependencies | Clean dependency install, browser acceptance and independent operator walkthrough remain open. |

The restricted run had 685 passes, 40 skips and one failure when the parent sandbox prevented macOS from starting the private execution sandbox. The full suite was rerun with permission to start it. No isolation check was disabled. The recorder preserved the failed result, returned a nonzero exit and rejected an overwrite in a separate test.

**E06 · Operator data.** The [local dashboard API](http://127.0.0.1:4317/engine/campaigns) exposed 24 indexed records including three interrupted attempts. The [archive comparison](check_campaigns.py) verified all 37 displayed shared files against the final write hash, author and version. Two approvals matched the displayed revisions. Ten records had no indexed files. Altering a returned file in memory triggered the expected rejection. This measures the running API and its selected files. A browser was unavailable for visual verification.

## How the teams actually performed

The local archive contains 139 distinct finished records across 16 studies configured with OpenAI (98), Anthropic (28) or Mistral (13). These are configured providers. A failed run can end before a model answers. The studies span revisions, budgets and rubrics. A historical task flag cannot certify current quality. A missing score remains unknown.

| Terminal status | Task true | Task false | Unscored |
| --- | ---: | ---: | ---: |
| Completed | 50 | 8 | 0 |
| Budget exhausted | 2 | 9 | 0 |
| Failed | 0 | 62 | 8 |

Only 50 records combine completion with a true task flag. Two historical budget stops have a true flag and must stay visible as stops. Of 52 records with peer acceptance checks, 12 passed. Two had all listed files approved but too few distinct reviewers. This is a separate population from the 52 true task flags.

| Study | Finished | Completed | Scored | Task true |
| --- | ---: | ---: | ---: | ---: |
| accessibility_walk | 1 | 0 | 1 | 0 |
| calendar_studio | 17 | 1 | 16 | 1 |
| capstone_roundup | 9 | 1 | 9 | 1 |
| curriculum_2027 | 1 | 1 | 1 | 1 |
| dispatch_search | 25 | 24 | 24 | 23 |
| fuel_economy | 12 | 6 | 12 | 5 |
| majority | 2 | 2 | 2 | 0 |
| mechanism_vote | 5 | 1 | 5 | 1 |
| naming_game | 4 | 4 | 4 | 1 |
| newsletter | 31 | 10 | 30 | 10 |
| product_3d | 4 | 1 | 4 | 1 |
| response_order | 3 | 3 | 3 | 3 |
| startup_studio | 8 | 2 | 7 | 2 |
| storyboard | 3 | 0 | 3 | 0 |
| supply_harbor | 8 | 2 | 6 | 2 |
| supply_ridge | 6 | 0 | 4 | 1 |
| **Records** | **139** | **58** | **131** | **52** |

### Why the first milestone is delivery

In the [Sonnet campaign](../production-campaign.md), the 12 matched procurement runs reached the requested five to seven concurrent calls without overlapping turns for one agent. None completed. Six teams saved orders. Five orders were optimal. Four runs lacked outputs, four exhausted their budgets and four hit an observer bug. Two subsequent five-agent runs completed after several settings changed together. The pair cannot isolate the effect of any one change.

The library team saw all 29 recipient deliveries in full. Fourteen replies reached the output limit with incomplete writes. **No write executed.** The agents could negotiate a writer and still leave the user empty-handed. A more forceful coordination prompt would leave that failure path intact.

## Next decision

1. **E01–E06.** Replay an incomplete write, a successful multi-part publication and a changed dependency. Compare the stored bytes, review version, API and dashboard. An incomplete action must have no effects. A superseded approval must never count. Show a budget stop with its last valid artifact and outstanding work.
2. **E07–E09.** After the delivery path passes, compare open peers, a nominated coordinator, a single publisher and the combined role against solo controls. Fix total spend, tools and task within each comparison. Measure time to a verified write, uptake of other agents’ evidence, distinct contributions and blind quality. Reserve unseen inputs. No automatic spending.
3. **E12.** Reproduce installation and recovery on a second machine and run unaided onboarding. A hosted service also needs independent checks of authentication, tenant and tool isolation, quotas, secret handling and rollback. Keep dynamic recruitment and cross-run learning in research until their failure modes are tested.
