# General-purpose swarm runner · master checklist

[Proposed architecture](design/atlas/target-design.pdf) · [Current implementation and trace](design/atlas/README.md) · [How swarms use evidence](evaluations/teamwork.md) · [Explore 27 recorded swarms](evaluations/teamwork.html)

## Nightly · 1 January 2027 · a6e0194

[Interactive checklist](evaluations/releases/a6e0194.html) · [Run one module or study](evaluations/checklist-guide.md) · [Manifest](evaluations/manifest.json) · [36 live trials](evaluations/release-repair.md) · [Full results](evaluations/releases/a6e0194-checklist.md)

**Work backwards from an outcome.** Find its row in the manifest. Run the linked checks, locate the first broken step, preserve a regression case and repeat on an independent problem. Record results against the revision. Leave behavior open to the agents. Use hard checks for permissions, costs, versions and the declared success rule.

- [x] Map 44 primary source files and 76 test modules across 13 groups. Link every study to focused checks and a separate outcome review.
- [x] Run the engine and archive checks. 914 passed, zero failed, one paid Mistral probe skipped. The local Bash and Python isolation check ran separately. All test modules are represented.
- [x] Verify the independent budget and accessibility commands. The latter ran 122 checks with five archive-dependent skips in standalone mode. The archive-backed suite covered those checks.
- [x] Inspect 239 finished live records across versions. 121 completed with a true task flag. 21 of 30 studies have at least one such result. These counts do not establish reliability.
- [x] Exercise real competing revisions and separate public speech from explicit social choices. Compare solo, isolated proposal selection and a swarm under equal spending limits.

### Open work in priority order

| Priority | Scope | Next evidence needed |
|---|---|---|
| P0 | Runtime and budgets | Interrupt a live generation under controlled suspension. Verify receipts before resuming. Retain uncertain spend until reconciled. |
| P0 | Tool delivery and approvals | Eliminate recurring invalid envelopes without executing malformed replies. Check disputed edits under stale and simultaneous writes. |
| P0 | Strict roundup | Resolve the verified provider-bound requirement for Sonnet. Recheck year coverage, sources and rendered slides. All three Sonnet sizes are blocked. |
| P1 | Prior attempts without passes | Replay supply_ridge and storyboard failures. Repeat majority and competing_incentives with explicit decisions. Keep non-consensus visible. |
| P1 | No finished live record in this archive | Start mobile_planner, lunchbox_design, open_collective and social_meetup independently. Inspect the saved result or observed interaction against its own review rule. |
| P1 | Collective intelligence | Hold total compute fixed on harder unseen work, vary routing, compare use of minority evidence and measure the gain per dollar. |
| P2 | Interoperability | After native checks pass, repeat the same evidence, tool and budget contracts through adapters. Keep new connectors separate. |

## Collective intelligence · 1 January 2027

[Release checklist](evaluations/releases/e519c41-checklist.md) · [35 live Sonnet trials](evaluations/collective-gain.md) · [Results figure](evaluations/collective-gain.png) · [Per-run measurements](evaluations/collective-gain.csv)

- [x] Trace an open five-agent assignment through four peer citations, all four peer reads and the optimal result. Keep its prior allowance separate.
- [x] Compare verified results per estimated dollar with a solo baseline. Separate correct bytes, verified completion and missing usage.
- [x] Test earlier completion on nine matched independent schedules. Keep the three interrupted repeats in the overall denominator.
- [x] Remove substring fallback in private memory, make reservations explicitly public and restrict public recaps to shared evidence.
- [ ] P0 Exercise host suspension with in-flight model calls, reconcile uncertain usage and resume only from a proven safe boundary. Preserve fencing.
- [x] P0 Exercise a real competing revision with version conflicts and a bounded opportunity to reconcile. Preserve final review for open-ended work.
- [ ] P1 Compare solo, independent candidates with a selector and communicating agents on decomposable held-out work with matched evidence access and compute.
- [ ] P1 Measure whether selective routing reduces repeated inbox reads without losing corrections or minority evidence.

## Swarm coordination and visibility

[31 December 2026 · Visibility, scheduling and 25 use cases](evaluations/releases/07c0f04-checklist.md)

[Architecture and twelve-run audit](design/atlas/coordination-validation.md) · [Visibility research](design/atlas/coordination-research.md) · [Framework preflight](design/atlas/interop-research.md)

- [x] P0 Check full follow-up prompts and generated summaries for directed text and private paths. Keep same-name public files visible and preserve operator traces.
- [x] P0 Distinguish missing prompt opportunities after a recipient finishes from messages sent while a turn is active. Replay twelve five-agent runs.
- [x] P0 Add an optional limit on how far ahead independent agents can run. Test five to seven agents, sparse participation, waits, interruption and recovery.
- [x] Audit automatic publication through search, activity summaries, tasks and shared files. Sparse message graphs still have global channels.
- [ ] P0 Isolate or disable each global channel before claiming local-only interaction.
- [x] Compare the turn window, unrestricted execution, a final barrier and synchronized rounds on two unseen inputs. Score saved versions, objective quality, cost and elapsed time.
- [x] P1 Verify that LangGraph and Agno can call SDK preflight with a narrow result and propagate validation failures.
- [ ] P1 Add durable request identity and versioned result references before enabling paid workflow retries.
- [ ] P2 Evaluate worker-level adapters after whole-study recovery, isolation and spending limits hold across hosts.

## Shared goals and evidence

- [x] Trace shared goals, individual plans, task changes, private observations, peer inputs and exact output versions across recorded work.
- [x] Reproduce a correct calculation lost before revision. Fit bounded historical results using only spare space in later prompts.
- [x] Preserve opted-in evidence during drafting and final communication without expanding tool permissions. Verify citations, duplicate detection, prompt limits and legacy checkpoint recovery.
- [x] Add a five-agent SDK assignment with distributed knowledge, open coordination and independently graded alternatives.
- [ ] P0 Test the new policy with live matched teams on changed inputs. Check completion, answer quality, revisions and total spend against a solo baseline.
- [ ] P0 Test whether an agent revises a plan and output after a decisive new peer observation. Show how verification happened.
- [ ] P1 Expand external tools and connectors after the team delivery checks.

[Four-framework comparison](evaluations/frameworks/README.md) · [Explore 56 live swarms](evaluations/frameworks/teams.html)

## Five-agent execution study · 31 December 2026

- [x] Cross four frameworks with two decision patterns, three tasks and two trials. Regrade private evidence, delivery, final decisions, concurrency and cost.
- [x] Test a harder grants instance separately. Track truncated proposals, discarded correct candidates and voting without eligible options.
- [x] Replay the four truncated lead finals at a higher ceiling. Retain the original team failures.
- [ ] P0 Add a budgeted retry after verified no-effect rejection and exercise it on new tasks. Count final quality, cost and duplicate effects.
- [ ] P0 Declare required input availability before dispatch. Check an empty candidate pool and a missing draft without inferring intent from text.
- [ ] P1 Blind voter identities and tie priority. Include a solo baseline and native autonomous teams on unseen inputs.

[Interactive checklist](evaluations/releases/da496db.html) · [Latest findings](evaluations/releases/da496db.md) · [Manifest](evaluations/manifest.json) · [Run the checks](evaluations/checklist-guide.md)

[Release plan and 12 epics](release-plan.md) · [Single-agent audit against LangGraph](evaluations/releases/970857a.md) · [Release checks and study outcomes](evaluations/releases/b4ed87b.md)

## Nightly da496db · [evidence](evaluations/releases/da496db.md)

- [x] Test the combined final-turn barrier and reply limit. All 61 earlier addressed deliveries reached a later prompt. Overall late deliveries increased.
- [x] Verify asynchronous execution, recovery, single-slot wake ordering, action batch completion and the two-reply minimum for panels.
- [x] Require an optional current task receipt in the SDK. Reopen the workspace and invalidate an old receipt after the next write.
- [x] Replay two-sided market receipts against the final ledger. Both live teams failed this requirement.
- [x] Compare two sharing strategies on held-out data. Track model quality, settings, feature families and report delivery independently.
- [ ] P0 Run the simplest action format with live agents. Measure invalid writes, revisions and missing reports.
- [ ] P0 Test the reply cap and barrier independently. Include a changed use case, evaluation of open work and blinded review.
- [ ] P1 Test whether publishing changed evidence once reduces repeated receipt polling. Track agreement separately from fulfillment.

## Nightly 2c6bf9f · [evidence](evaluations/releases/2c6bf9f.md)

- [x] Reproduce the market overflow, record skipped actions without effects and verify the original grants on a live retry.
- [x] Match tool instructions to grants and reject malformed tool names before dispatch. Check inbox receipts and citation allowlists.
- [x] Register a shared document, local scoring tool, public measurement projection and output paths. Reopen counters and files without importing the study.
- [x] Compare independent and synchronized library teams across three pairs. Keep the budget stop and late messages in the results.
- [x] Test a bounded opportunity for final responses. Count missed deliveries, unresolved work, extra tokens and duplicate writes. Leave acceptance and strategy to agents.
- [ ] P0 Independently evaluate the value and fulfillment of trades beyond reciprocal receipt checks.
- [ ] P1 Replicate the custom SDK pair with a changed input, stronger baseline and additional team sizes. Compare solution quality and diversity.

## Priorities for a simpler harness

- [x] [Reproduce the single-agent LangGraph comparison](evaluations/releases/970857a.md). Exercise restricted dispatch, recovery after a partial batch, completion, token pacing and durable inbox presentation.
- [x] [Change a shared dependency between calls](evaluations/releases/dc22e62.md). Compare observations after restart and prevent an identical retry within the turn when a tool times out.
- [ ] P0 Reconcile unknown effects across new turns and process restarts using a durable operation ID. Test with an authorized MCP endpoint.
- [x] [Recheck malformed replies and individual submissions with live Sonnet teams](evaluations/releases/c156fce.md). Track all 60 submission opportunities, including missed writes.
- [ ] P0 Repeat the delivery experiment on a knowledge task and a held-out optimization problem. Fix retry rules across implementations and randomize board visibility before drawing conclusions about convergence.

- [x] [Replay the memory and interaction changes](evaluations/harness-reconciliation.md). Check repeated text addressed to separate peers, nested audiences, key replacement, bounded recall and stale summaries.
- [ ] P0 Compare actual prompt size, cost and quality on a fresh live run. Include a transfer that changes after the recipient reads it.
- [x] [Audit tool exposure and use](evaluations/memory.md#what-agents-chose). Make planning optional in the prompt and fit the focus reset instructions into previously observed space.
- [ ] P0 Protect the ability to finish. Reproduce publication failures and verify recovery, budget accounting, permission checks and stale-write handling before adding coordination steps.
- [ ] P0 [Compare memory policies](meta-harness.md#what-the-runner-should-decide) on short tasks and long tasks with changes. Include a minimal baseline. Measure final quality and total cost.
- [ ] P1 Test requests, commitments and review as separable options. Keep a richer default only if it improves held-out outcomes across task families. Keep specialized policies available to study authors.

The remaining sections track capabilities and experiments. They do not prescribe a sequence of actions for every agent.

[Meta-harness and roster lifecycle](meta-harness.md) · [Production campaign and failure audit](evaluations/production-campaign.md)

- [x] Replay agent turns, task revisions, shared writes, truncated replies and final checks in one campaign view.
- [x] Test concurrent posts to a single output and scoped transfer of a verified prior file between studies.
- [ ] P0 Compare assembly, reply limits and target-based ownership separately. Protect budget for publication and independent evaluation.
- [ ] P0 Test a persistent project with explicit admission, exit, revocation and crash recovery before enabling dynamic workers.
- [ ] P1 Compare isolated search, peer-led, fixed lead and changing-team designs across tasks at matched cost.

[Project awareness, reviewer exposure and trial repetition](evaluations/project-review.md)

- [x] Trace a five-agent Sonnet draft through two cited peer requests, a revised decision and a reviewer opening that revision.
- [x] Retire stale private summaries, preserve full page receipts for long reads and replay measurements from 33 live configurations.
- [ ] P0 Establish how often revisions escape review when authors work in parallel. Measure the effect of version-aware reminders on repeated reads.
- [ ] P1 Compare opt-in trial disclosure against post-submission sharing at equal cost, including independent replication and held-out quality.

[Response round and five-agent Sonnet comparison](evaluations/response-round.md)

[Current twelve-area engineering audit and use-case results](review/release-audit.md)

[Five-agent Sonnet and Haiku trials](review/claude-studies.md) · [Agent and swarm runtime risk register](review/runtime-risk-register.md) · [Coordination trace evidence](review/coordination-evidence.json)

[Release gates and experiment plan](release-plan.md) · [SDK for external studies](../examples/README.md) · [Architecture patterns](swarm-architecture-patterns.md) · [Measured collaboration and SDK trials](evaluations/sdk-and-contributions.md)

- [x] Separate [runtime guarantees from experimental outcomes](evaluations/luna-mechanics.md). Replay ten real runs and detect five classes of damaged evidence.
- [x] Build a private wheel, test a custom experiment outside the checkout and trace an attributed correction to a graded file.
- [x] Expose optional verified contribution minimums in scheduling and forecasting, including recorded outcomes.
- [x] Follow versioned correction requests through prompt exposure, decisions and cited writes. [Nine live procurement trials](evaluations/procurement.md) include two validated orders.
- [ ] P0 Force a final submission under step pressure, then verify independent recheck and provider-failure recovery. One live Luna final writer corrected a draft before the limit. Measure wasted calls after validation.
- [ ] P1 Compare onboarding with fresh developers, match single-agent and swarm budgets, and verify scaling across provider limits.

**Release status · local research preview, December 30, 2026.** One main branch. A study defines a goal, permissions and judging rules. Live models choose their actions. One agent and ten agents should work through the same private harness. Increasing population is useful only when the measured outcome improves at an acceptable cost.

[Memory, prompts and handoffs](evaluations/memory.md) · [Live dispute reviews and final corrections](evaluations/panels.md) · [Repair trials and costs](evaluations/repair.md) · [Trace audit and context trials](evaluations/context.md) · [Parallel execution](evaluations/parallel.md) · [Agent-drawn storyboards](evaluations/storyboards.md) · [System design](architecture.md) · [Audit, use cases and evaluation procedure](release.md) · [Live campaign](evaluations/live-release.json) · [Local run explorer](http://127.0.0.1:4317/evaluations) · [Configure a study](http://127.0.0.1:4317/configure)

Checked means the particular capability or measurement exists. It does not certify general reliability. Open items identify a specific missing test or behavior. **P0** blocks trusting the output. **P1** blocks scaling or reuse across operators. **P2** expands the research program.

## 1. How one run works

[Independent output review and goal delivery](evaluations/output-review.md) covers five live teams, measured outcomes, actual prompt exposure, planning, publication and evaluator errors.

[From a failed turn to a tested change](evaluations/feedback-loop.md) covers shared outputs, paired provider trials, interrupted jobs and repeatable evaluation. Open [approved newsletter editions](http://127.0.0.1:4317/runs/42e32e39b9a541d8b847b400f072810e#artifacts) or [partial calendar work](http://127.0.0.1:4317/runs/f69c9373d14f4731a71415fa91bb60d3#artifacts).

[Live reply limits and rechecks](evaluations/review-progress.md) covers the calendar trials, missing drafts, actual provider output and checklist failures.

```text
Operator → study brief, profile overrides, tools, metrics, budgets
             ↓
Run manager → schedule turns → admit bounded model calls → providers
                    ↓                    ↑
            private agent harness → JSON action → check scope and arguments
                    ↑                                  ↓
        current goal + evidence ← receipt ← tool, file, message or vote
                    ↕
     team workspace, inbox, handoffs, work board, review by version
                    ↓
       evaluator → stop reason + artifact provenance + replay
```

The scheduler allocates time. A study can assign responsibilities or leave specialization to the agents. Goals, incentives, tool access and model choice can vary independently. A role is a prompt instruction, not an access control boundary. Models have no automatic access to each other's private work.

## 2. Primitives and integrations

- [x] Private and shared file lists, reads, writes, publication, version checks and ownership claims.
- [x] Reject missing write content. Reject invalid scopes. Preserve evidence IDs through normalized actions.
- [x] Per-agent databases, Markdown journals, context document access lists and assigned skills.
- [x] Search with labeled fallback briefings, pinned references and opt-in Firecrawl. Inspect provenance in the run.
- [x] Reserve one attempt per granted Firecrawl agent in its run database. Reopen versioned private results across turns. [Research and transfer trials](evaluations/research-flow.md).
- [ ] **P0** Verify a researcher-to-writer transfer with explicit attribution on the latest deliverable and independently judge whether the cited passage supports the claim.
- [x] Local Bash subset and private Python script checks on macOS. Restricted read-only processes. Two live Python calls succeeded in the initial campaign.
- [x] Explicitly granted read-only MCP bridge. One real local protocol handshake and one denied caller.
- [x] Extensible study registration, typed tool descriptions and per-agent permissions.
- [ ] **P0** Check a claim against the passage and date of the underlying source. Test a real link attached to an unrelated claim.
- [ ] **P1** Have a live agent discover, select and cite a granted MCP result. Test timeout, revocation and an unavailable server.
- [ ] **P1** Add isolated cross-platform workers before multi-tenant use. No persistent Python REPL today.
- [ ] **P1** Add run-wide restart-safe tool credits, per-provider queues and tool latency/error dashboards.

## 3. Agent loop, prompts and context

- [x] Trace matching earlier passages to a real read, clip to the shared allowance and withhold credit for omitted context. Return one whole rejected draft when it fits, with an exact size delta.
- [x] Compare the same provider input with one intervention and retain the original decisions. Track whether a correction reached a file and whether a ready reviewer gave a verdict.
- [ ] **P0** Measure repeatability across seeds and unrelated tasks. Check decisions against independent evidence before adopting the change generally.

- [x] Assemble system objective, private goal, preferences, capabilities, current task, recent messages and bounded tool feedback.
- [x] Normalize and validate model actions. Avoid sending placeholders for missing message text. Reject ambiguous recipient fields.
- [x] Preserve the newest distinct earlier reads within a review activation. Only displayed read IDs can receive explicit credit.
- [x] Return errors to the agent, constrain invalid replies and repeated reads, record attempts and settle token usage.
- [x] Test one real agent against a held-out dispatch problem at one and four steps.
- [x] Skill proposals and explicit trial overrides for a future run. No automatic code replacement.
- [x] Suppress outdated shared reads, remove action echoes, batch full messages, bound retained evidence and count input and output tokens separately.
- [x] Optional final repair then review batches for checklist studies. Optional per-turn token targets are recalculated at each round or batch.
- [x] Reserve synchronized rounds for unresolved files within the run limit. Check candidate size before accepting an assigned correction. Attribute edits, rechecks and remaining disagreement to recorded agents.
- [x] Measure rejected reply tokens and repeated file pages. Preserve the initial goal or clue and exclude older summaries from consolidation.
- [ ] **P0** Guarantee sufficient synthesis and review capacity under token pressure. Test conflicting briefs, partial output and an unavailable original reviewer in a live run.
- [x] Reconcile retries for the same file operation, supersede keyed notes and measure explicit notes shown again in a later prompt. Separate repeated board appearances from initial delivery.
- [x] Trace conflicts to specific peer writes during model calls. Expose optional public file leads and focused prompts without publishing private goals.
- [x] Configure ordinary live reply limits independently of run budgets. Verify per-agent reservations, length stops, peak outputs, scheduled estimates and versioned read receipts.
- [ ] **P0** Test parser feedback, prompt cost and output limits independently across multiple seeds. Confirm whether another authorized writer can complete a missing draft and preserve the evidence needed for review.
- [ ] **P0** Measure ordinary generation deadlines in long synchronized runs. Check whether timely work gets lost, record unknown usage and compare with independent scheduling.
- [x] Persist a private objective, open question, next action and optional evidence. [Live plan trials](evaluations/personal-plans.md) measure later prompt inclusion, stale revisions and updates after new reads across both schedules.
- [x] Preserve an eligible public lead's writable turn when the assigned draft is missing. Replay a real stranded lead and test reversed checklist order.
- [ ] **P0** Test whether a changed source actually changes an agent's decision when appropriate. Compare decisions with a blinded review of the changed content. Count unresolved objections and late revisions without rechecks.
- [ ] **P1** Measure whether an agent can explain its goal, remaining work, constraints and most recent correction from its actual input.
- [ ] **P1** Compare shared-goal-only and distinct perspectives at fixed tools, model mix and spend. Test private-goal leakage.
- [ ] **P2** Audit a proposed skill against held-out work. Require explicit adoption, version history and rollback.

## 4. Parallel runtime and scale

- [x] One async worker identity per teammate, a per-agent turn lock and bounded execution slots per run.
- [x] Round mode enqueues distinct identities, admits up to the configured limit and waits for all admitted turns before advancing.
- [x] Independent mode tracks agent-local progress and durable activations. An agent can start its next turn while peers are still working.
- [x] Separate locks cover shared mutable workspace, event ordering and budget admission. Model calls can overlap.
- [x] Verify actual transport intervals, queue delays and agent overlap using [parallel audit](../engine/scripts/parallel_audit.py).
- [x] Compare 1, 4 and 10 real agents on the same held-out tasks. Run 36-agent ring and broadcast conditions.
- [x] Verify ten mixed-provider agents had ten simultaneous calls for 3.76 seconds. Same held-out score with four slots.
- [x] Test four concurrent dashboard readers. Cache recent participation totals and invalidate on new event or trace sequence.
- [ ] **P0** Set a provider-wide limit across simultaneous studies. Honor request and token rate limits, deadlines and retries. Test one slow provider alongside fast agents.
- [ ] **P1** Compare the reserved review window to asynchronous rechecks. Measure unused slots, starvation and wait time by model.
- [ ] **P1** Replace repeated history scans with incremental projections. Repeat cold and warm replay load tests at fixed background load.
- [ ] **P1** Test crash, resume and exactly-once effects across separate hosts before distributed claims. Current execution is local.
- [ ] **P2** Run budget and population sweeps across matched seeds. A configurable ceiling of 1,000 is not live evidence at that scale.

## 5. Communication, decisions and coordinated work

- [x] Directed and broadcast messages, meetings, file handoffs, inbox history, recipient responses, work claims and waits.
- [x] Audit delivery counts, later prompt matches, missing next turns, opens, acknowledgements and explicit use in shared writes.
- [x] Flag empty messages, similar recent wording and possible completion claims without an earlier shared write. Retain original history.
- [x] First valid ballot counts once. A group can end undecided. Record dissent and distinguish abstention.
- [x] Review current files by another author. Changed versions lose approval. Studio acceptance requires revision and multiple reviewers.
- [x] Add a [read-only design reviewer](review/general-purpose.md), validate reviewer grants for delivery work, and let studies declare which source changes invalidate dependent reviews.
- [ ] **P0** Verify the isolated panel path with a fresh contested case and track the difference between access to evidence and correct interpretation.
- [x] Route current objections to eligible authors. Let available dissenters recheck revisions. Show the independent verdicts in the run view.
- [x] Offer optional independent review of contested current versions. Verify exact quotations, preserve dissent and replay historical cases separately. [Inspect decisions](evaluations/panels.md).
- [x] Observe an independent panel in a full run. Both readers upheld objections to the owner edition.
- [ ] **P0** Validate panels on held-out disputes with independent labels, including unavailable peers and correlated mistakes.
- [ ] **P0** Record the disposition of each objection, including a reasoned rejection, escalation, supersession and unresolved dissent across versions.
- [x] Trace message IDs from addressed recipients through fitted prompts and model responses to explicitly attributed shared writes. Legacy runs retain estimated prefix matching.
- [x] Keep private files intact on handoff collisions. Require the first page of the transferred version to reach the recipient's prompt before acceptance.
- [ ] **P0** Exercise the latest handoff and dependency ordering checks with a new team, including simultaneous edits, an unavailable sender and unrelated source domains.
- [x] Enforce operator-defined size requirements for declared text files at review. Evaluate prior work against these requirements separately.
- [ ] **P0** Measure adoption of a specific correction across versions, including uncited changes and justified rejections. A prompt receipt alone cannot show adoption.
- [ ] **P0** Prevent repeated critiques and simultaneous rewrites from consuming the final round. Test an objection arriving during the last writer turn.
- [x] Verify one private file delivery, matching open, acceptance and a recovered read citation in the shared pitch. Distinguish historical attribution from the original metrics.
- [ ] **P1** Verify native citation capture and failed transfer recovery on fresh runs. Measure changes in the final work across repeated trials.
- [ ] **P2** Compare leadership, promotion, competition, role rotation and minority persistence. Measure proposal adoption, editing control and access to resources separately from speaking time.

## 6. Evaluation matrix

| Use case | Demonstrated | Acceptance still needed |
|---|---|---|
| AI 2026 roundup | Live research, unsupported links detected, failed drafts preserved | All quarters, December, verified events and claims, independent editorial signoff |
| 2027 curriculum | Ten modules, one primary writer | Learner progression, original exercises, tests and evidence of peer integration |
| Startup | Page, prototype and strategy produced in some runs | Consistent positioning, real alternatives, working end-to-end path, demand test |
| Calendar | Launch drafts, multiple critiques | Usability across locales, valid dates, accessibility, evidence of demand |
| 3D concepts | Agent-authored geometry in a host viewer | Fit, collisions, tolerances, dimensions and real user evaluation |
| [Newsletter](evaluations/context.md) | Five context trials, [three correction trials](evaluations/repair.md), [one further full run and three live re-reviews](evaluations/panels.md), [four prompt and memory trials](evaluations/memory.md) | All current files accepted and independent readers able to use each example |
| Pixel stories | Six rendered shots in each of two drafts, shared cast and text previews | Resolve ambiguous poses, approve latest cast and frames |
| Social reasoning | Real ring and broadcast comparison, rule election and incentive trial | Replicated seeds, withheld information and calibrated influence measures |
| [Fuel economy](evaluations/forecast.md) | Four initial mixed trials and [two with independent output review](evaluations/output-review.md). Ten concurrent calls, one versus nine published models, verified scoring | Fresh test period, rolling calibration, solo control and a controlled trial of early contribution guidance |
| Discovery | Solo and group policy submissions with held-out scoring | Equal-cost ablations, independent baselines and generalization across tasks |

## 7. Release checks for every new study

- [x] Display saved outputs before diagnostics and bind approval badges to the version and its dependencies. Test single files and relative paths in the ZIP.
- [x] Compare two recorded runs with study-specific rules. Fail on missing evidence under enforcement. Preserve reported and unknown charges when reconciling an interrupted round job.

- [ ] Define the intended user, deliverable, forbidden effects, success conditions, allowed disagreement and failure conditions before spending.
- [ ] Validate input, outcome and permission boundaries for every primitive. Test failure, cancellation, retries and stale versions.
- [ ] Run solo, pair, then team. Record expected vs reported model, run ID, seed, grants, schedule, token use, tool credits, elapsed time and stop reason.
- [ ] Compare independent workers to a communicating team with the same total budget. Use repeated seeds and blinded human evaluation.
- [ ] Inspect the final artifact from the user's perspective, then work back through edits, reviews, messages, prompts and tool receipts.
- [ ] Separate execution success, file validity, peer acceptance and human usefulness. Save the failed and successful cases.
- [ ] Gate a release on the target use case's acceptance tests. No public launch or autonomous external sending is enabled by this checklist.

The highest priority is closing the loop from evidence to a reviewed revision. Increasing model population, token limits or message volume alone did not reliably improve the observed work.
