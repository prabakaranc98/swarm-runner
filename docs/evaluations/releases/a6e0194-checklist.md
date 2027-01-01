# Swarm evaluation checklist

Recorded 2027-01-01T06:28:22+00:00 · revision `a6e0194` · [manifest](../manifest.json)

## Software checks

Each test counts once across the supplied reports. Failures take precedence over passes and passes over skips. Missing counts whole modules without results. Partial reports can omit individual cases.

| Group | Guarantee | Pass | Fail | Skip | Missing |
|---|---|---:|---:|---:|---:|
| 01-files | Private and shared scope, version identity, reads and write collisions | 32 | 0 | 0 | 0 |
| 02-tools | Tool grants, input validation, isolated code execution and missing capabilities | 76 | 0 | 0 | 0 |
| 03-provider | Response parsing, truncation, model adapters and fixture isolation | 44 | 0 | 1 | 0 |
| 04-budget | Admission, usage, retries, attribution and attempt IDs | 12 | 0 | 0 | 0 |
| 05-turn | Individual decisions, tool batches, observation feedback, termination and restart | 92 | 0 | 0 | 0 |
| 06-context | Private notes, prompt fit, recall, changed inputs and self-directed focus | 60 | 0 | 0 | 0 |
| 07-communication | Audience, local visibility, message delivery, shared updates and receipts | 71 | 0 | 0 | 0 |
| 08-work | Planning, ownership, incomplete claims, disputes and revision handoffs | 57 | 0 | 0 | 0 |
| 09-runtime | Parallel scheduling, progress, interruption, restoration and scaling | 102 | 0 | 0 | 0 |
| 10-review | Assembly, review of exact versions, correction, rejection and delivery | 84 | 0 | 0 | 0 |
| 11-traces | Health, telemetry, communication evidence and reproducible audits | 71 | 0 | 0 | 0 |
| 12-sdk | Study registration, composition, projects and public interfaces | 138 | 0 | 0 | 0 |
| 13-domains | Scientific controls, task graders, artifacts, sources and strict delivery | 75 | 0 | 0 | 0 |

## Use cases

Offline SDK previews for `claude-sonnet-5-6`. Sizes are agent counts. An asterisk means the local planning estimate exceeds the proposed cap. SDK examples retain their own supported sizes and budgets. Built-ins use a $2 planning cap. A preview checks configuration only.

History counts finished non-mock runs across versions and providers. A hit requires both completed status and a true task flag in the same run. Sonnet shows hits/runs where every recorded reply used this model and at least one reply exists. Unscored cases may need scientific analysis. Each review below remains an independent task.

| Study | Checks | Preview sizes | Runs | Scored | Hits | Sonnet | Review still needed |
|---|---|---|---:|---:|---:|---:|---|
| dispatch_941 | 07-communication, 08-work, 13-domains | 1, 5*, 6*, 7* | 16 | 14 | 11 | 10/14 | Compare solo and four swarm schedules on the same seven rows. Grade saved assignments, revisions, cost and message citations. |
| dispatch_953 | 07-communication, 08-work, 13-domains | 1, 5*, 6*, 7* | 22 | 19 | 17 | 17/22 | Compare solo and four swarm schedules on the same seven rows. Grade saved assignments, revisions, cost and message citations. |
| crew_team | 07-communication, 08-work | 5* | 1 | 1 | 1 | 1/1 | Verify the optimal assignment and a worse feasible alternative. Trace private travel times to the final decision. |
| response_order | 07-communication, 08-work | 5 | 3 | 3 | 3 | 3/3 | Verify private demand and freight updates, optimal vendor, arithmetic and rejected alternative. |
| supply_harbor | 07-communication, 08-work | 5, 6*, 7* | 8 | 6 | 2 | 2/8 | Recompute feasibility, fees and tie breaking by enumeration. Link private inputs to the order. |
| supply_ridge | 07-communication, 08-work | 5, 6*, 7* | 6 | 4 | 0 | 0/6 | Repeat on changed quotes and demand. Compare the gap to the optimum across swarm sizes. |
| session_selection | 07-communication, 08-work | 5 | 2 | 2 | 2 | 2/2 | Recompute every feasible triple. Check the winning score, rationale and actual prompt exposure to public measurements. |
| accessibility_walk | 07-communication, 08-work | 5* | 15 | 15 | 12 | 12/15 | Open guide.md. Verify the timed walk, arrival, navigation and repair checks and match completed claims to files. |
| dispatch_search | 02-tools, 13-domains | 5, 6, 7 | 26 | 25 | 24 | 4/4 | Recompute the submitted policy on unseen jobs against arrival order and a fixed heuristic. Check for leakage. |
| fuel_economy | 02-tools, 13-domains | 5, 6, 7 | 15 | 15 | 6 | 3/5 | Compare held-out prediction error, interval width and 90% coverage to frozen baselines by period. |
| newsletter | 06-context, 10-review | 5, 6*, 7* | 33 | 32 | 12 | 3/4 | Read three distinct pilots for a student, teacher and shop owner. Check sourcing and recurring value. |
| curriculum_2027 | 06-context, 10-review | 5, 6, 7 | 1 | 1 | 1 | — | Open all ten weeks. Check outcomes, runnable exercises, verification and progression for a small business. |
| capstone_roundup | 10-review, 13-domains |  Blocked Anthropic requires a uniform supported Claude roster outside strict capstone | 9 | 9 | 0 | — | Render the deck. Sample citations across the full available year, check missing periods and separate forecasts. |
| startup_studio | 08-work, 10-review | 5*, 6*, 7* | 8 | 7 | 2 | — | Use the landing page and prototype. Verify competitor evidence, customer problem, differentiation and rejected ideas. |
| mobile_planner | 08-work, 10-review | 5, 6*, 7* | 0 | 0 | 0 | — | Try a day plan, journal entry and vision board on a phone viewport. Reopen and verify saved state. |
| lunchbox_design | 08-work, 10-review | 5*, 6*, 7* | 0 | 0 | 0 | — | Check suitability for children, dimensions, material tradeoffs and whether the design can be made. |
| product_3d | 01-files, 10-review | 5*, 6*, 7* | 4 | 4 | 1 | — | Validate and render all three lid mechanisms. Check dimensions, fit and clearance. |
| storyboard | 01-files, 10-review | 5, 6*, 7* | 3 | 3 | 0 | — | Inspect six original pixel panels in sequence for continuity, readable action and consistent shared sprites. |
| calendar_studio | 01-files, 10-review | 5*, 6*, 7* | 17 | 16 | 1 | — | Render every month, verify dates and readability and test the purchase rationale across age groups and regions. |
| open_collective | 07-communication, 11-traces | 5, 6*, 7* | 0 | 0 | 0 | — | Recover the agreed goal and its changes from traces. Independently judge the final artifact against that goal. |
| social_meetup | 07-communication, 11-traces | 5, 6*, 7* | 0 | 0 | 0 | — | Compare the shared account with observed interactions. Distinguish reported meetings from actual participation. |
| market_exchange | 07-communication, 11-traces | 5, 6*, 7* | 6 | 5 | 3 | 3/6 | Reconcile offers, transfers and balances. Test visibility boundaries and compare realized welfare. |
| mechanism_vote | 07-communication, 11-traces | 5, 6*, 7* | 6 | 6 | 2 | 2/2 | Recompute turnout, revisions, abstentions and quorum from ballots. Retain undecided outcomes. |
| naming_game | 09-runtime, 11-traces, 12-sdk | 5, 6, 7 | 4 | 4 | 1 | — | Compare local exposure and convention adoption across seeds. Report disagreement and time to convergence. |
| majority | 09-runtime, 11-traces, 12-sdk | 5, 6, 7 | 2 | 2 | 0 | — | Vary committed share on fixed networks. Check committed opinions, switching and final distributions. |
| public_goods | 09-runtime, 11-traces, 12-sdk | 5, 6, 7 | 5 | 5 | 1 | 1/5 | Hold clues fixed and vary rewards. Measure disclosure, search success and reward distribution. |
| competing_incentives | 09-runtime, 11-traces, 12-sdk | 5, 6, 7 | 1 | 1 | 0 | 0/1 | Compare local and global contact with fixed payoffs. Report stalemates, concentration and group outcomes. |
| notice_revision | 07-communication, 10-review, 13-domains | 5*, 6*, 7* | 12 | 12 | 5 | 5/12 | Trace the correction from the bulletin reader to the saved notice. Verify logistics, body and independent approval of that version. |
| dispatch_977 | 07-communication, 08-work, 13-domains | 1, 5* | 7 | 7 | 7 | 7/7 | Enumerate the optimum. Compare solo, five isolated candidates with plurality selection and a communicating swarm with equal evidence access and equal caps. |
| dispatch_991 | 07-communication, 08-work, 13-domains | 5*, 1 | 7 | 7 | 7 | 7/7 | Enumerate the optimum. Compare solo, five isolated candidates with plurality selection and a communicating swarm with equal evidence access and equal caps. |

## Changes since e519c41

- Changed checks include 04-budget, 05-turn, 07-communication, 10-review, 11-traces, 12-sdk, 13-domains
- Changed studies include accessibility_walk, competing_incentives, dispatch_941, dispatch_977, dispatch_991, majority, mechanism_vote, naming_game, newsletter, notice_revision, public_goods
