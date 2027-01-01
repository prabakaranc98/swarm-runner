# Swarm evaluation checklist

Recorded 2027-01-01T05:47:46+00:00 · revision `e519c41` · [manifest](../manifest.json)

**Private engineering candidate.** [Live study and limitations](../collective-gain.md) · [Per-trial measurements](../collective-gain.csv) · [Machine-readable checklist](e519c41-checklist.json)

**894 passed, zero failed and one paid Mistral probe skipped.** The five reports cover three disjoint engine groups, the private execution sandbox and a focused rerun including the HTML inspection regression. During development the tests caught an unisolated study registration, incompatible recap expectations, a missing count after recovery and an expired lease. A run spanning two versions of the recap logic also failed recovery comparisons. The final recovery and scaling group passed 52 checks in a fresh process.

**72 of 75 configurations passed preflight across 27 study entries.** Strict roundup rejects Anthropic at all three swarm sizes. The archive covers 203 historical runs across versions and budgets. It includes 189 scored runs and 96 verified by completed status and task flag. See the separate live study for byte checks, uncertain usage, scheduling comparisons and the effect of early completion.

**Release remains gated** on safe interruption handling, recovery of contested revisions and substantive evaluation of open-ended deliverables. No stability claim follows from these test counts.

## Software checks

Each test counts once across the supplied reports. Failures take precedence over passes and passes over skips. Missing counts whole modules without results. Partial reports can omit individual cases.

| Group | Guarantee | Pass | Fail | Skip | Missing |
|---|---|---:|---:|---:|---:|
| 01-files | Private and shared scope, version identity, reads and write collisions | 32 | 0 | 0 | 0 |
| 02-tools | Tool grants, input validation, isolated code execution and missing capabilities | 76 | 0 | 0 | 0 |
| 03-provider | Response parsing, truncation, model adapters and fixture isolation | 44 | 0 | 1 | 0 |
| 04-budget | Admission, usage, retries, attribution and attempt IDs | 10 | 0 | 0 | 0 |
| 05-turn | Individual decisions, tool batches, observation feedback, termination and restart | 89 | 0 | 0 | 0 |
| 06-context | Private notes, prompt fit, recall, changed inputs and self-directed focus | 60 | 0 | 0 | 0 |
| 07-communication | Audience, local visibility, message delivery, shared updates and receipts | 65 | 0 | 0 | 0 |
| 08-work | Planning, ownership, incomplete claims, disputes and revision handoffs | 57 | 0 | 0 | 0 |
| 09-runtime | Parallel scheduling, progress, interruption, restoration and scaling | 102 | 0 | 0 | 0 |
| 10-review | Assembly, review of exact versions, correction, rejection and delivery | 83 | 0 | 0 | 0 |
| 11-traces | Health, telemetry, communication evidence and reproducible audits | 69 | 0 | 0 | 0 |
| 12-sdk | Study registration, composition, projects and public interfaces | 134 | 0 | 0 | 0 |
| 13-domains | Scientific controls, task graders, artifacts, sources and strict delivery | 73 | 0 | 0 | 0 |

## Use cases

Offline SDK previews for `claude-sonnet-5-6`. Sizes are agent counts. An asterisk means the local planning estimate exceeds the proposed cap. SDK examples retain their own supported sizes and budgets. Built-ins use a $2 planning cap. A preview checks configuration only.

History counts finished non-mock runs across versions and providers. A hit requires both completed status and a true task flag in the same run. Sonnet shows hits/runs where every recorded reply used this model and at least one reply exists. Unscored cases may need scientific analysis. Each review below remains an independent task.

| Study | Preview sizes | Runs | Scored | Hits | Sonnet | Review still needed |
|---|---|---:|---:|---:|---:|---|
| dispatch_941 | 1, 5*, 6*, 7* | 13 | 11 | 9 | 8/12 | Compare solo and four swarm schedules on the same seven rows. Grade saved assignments, revisions, cost and message citations. |
| dispatch_953 | 1, 5*, 6*, 7* | 22 | 19 | 17 | 17/22 | Compare solo and four swarm schedules on the same seven rows. Grade saved assignments, revisions, cost and message citations. |
| crew_team | 5* | 1 | 1 | 1 | 1/1 | Verify the optimal assignment and a worse feasible alternative. Trace private travel times to the final decision. |
| response_order | 5 | 3 | 3 | 3 | 3/3 | Verify private demand and freight updates, optimal vendor, arithmetic and rejected alternative. |
| supply_harbor | 5, 6*, 7* | 8 | 6 | 2 | 2/8 | Recompute feasibility, fees and tie breaking by enumeration. Link private inputs to the order. |
| supply_ridge | 5, 6*, 7* | 6 | 4 | 0 | 0/6 | Repeat on changed quotes and demand. Compare the gap to the optimum across team sizes. |
| session_selection | 5 | 2 | 2 | 2 | 2/2 | Recompute every feasible triple. Check the winning score, rationale and actual prompt exposure to public measurements. |
| accessibility_walk | 5* | 14 | 14 | 11 | 11/14 | Open guide.md. Verify the timed walk, arrival, navigation and repair checks and match completed claims to files. |
| dispatch_search | 5, 6, 7 | 26 | 25 | 24 | 4/4 | Recompute the submitted policy on unseen jobs against arrival order and a fixed heuristic. Check for leakage. |
| fuel_economy | 5, 6, 7 | 15 | 15 | 6 | 3/5 | Compare held-out prediction error, interval width and 90% coverage to frozen baselines by period. |
| newsletter | 5, 6*, 7* | 32 | 31 | 11 | 2/3 | Read three distinct pilots for a student, teacher and shop owner. Check sourcing and recurring value. |
| curriculum_2027 | 5, 6, 7 | 1 | 1 | 1 | — | Open all ten weeks. Check outcomes, runnable exercises, verification and progression for a small business. |
| capstone_roundup |  Blocked Anthropic requires a uniform supported Claude roster outside strict capstone | 9 | 9 | 0 | — | Render the deck. Sample citations across the full available year, check missing periods and separate forecasts. |
| startup_studio | 5*, 6*, 7* | 8 | 7 | 2 | — | Use the landing page and prototype. Verify competitor evidence, customer problem, differentiation and rejected ideas. |
| mobile_planner | 5, 6*, 7* | 0 | 0 | 0 | — | Try a day plan, journal entry and vision board on a phone viewport. Reopen and verify saved state. |
| lunchbox_design | 5*, 6*, 7* | 0 | 0 | 0 | — | Check suitability for children, dimensions, material tradeoffs and whether the design can be made. |
| product_3d | 5*, 6*, 7* | 4 | 4 | 1 | — | Validate and render all three lid mechanisms. Check dimensions, fit and clearance. |
| storyboard | 5, 6*, 7* | 3 | 3 | 0 | — | Inspect six original pixel panels in sequence for continuity, readable action and consistent shared sprites. |
| calendar_studio | 5*, 6*, 7* | 17 | 16 | 1 | — | Render every month, verify dates and readability and test the purchase rationale across age groups and regions. |
| open_collective | 5, 6*, 7* | 0 | 0 | 0 | — | Recover the agreed goal and its changes from traces. Independently judge the final artifact against that goal. |
| social_meetup | 5, 6*, 7* | 0 | 0 | 0 | — | Compare the shared account with observed interactions. Distinguish reported meetings from actual participation. |
| market_exchange | 5, 6*, 7* | 6 | 5 | 3 | 3/6 | Reconcile offers, transfers and balances. Test visibility boundaries and compare realized welfare. |
| mechanism_vote | 5, 6*, 7* | 5 | 5 | 1 | 1/1 | Recompute turnout, revisions, abstentions and quorum from ballots. Retain undecided outcomes. |
| naming_game | 5, 6, 7 | 4 | 4 | 1 | — | Compare local exposure and convention adoption across seeds. Report disagreement and time to convergence. |
| majority | 5, 6, 7 | 2 | 2 | 0 | — | Vary committed share on fixed networks. Check committed opinions, switching and final distributions. |
| public_goods | 5, 6, 7 | 1 | 1 | 0 | 0/1 | Hold clues fixed and vary rewards. Measure disclosure, search success and reward distribution. |
| competing_incentives | 5, 6, 7 | 1 | 1 | 0 | 0/1 | Compare local and global contact with fixed payoffs. Report stalemates, concentration and group outcomes. |

## Changes since 07c0f04

- Changed checks include 02-tools, 06-context, 07-communication, 08-work, 13-domains
- Changed studies include crew_team, dispatch_941, dispatch_953
