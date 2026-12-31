# Swarm Runner release plan and epic tracker

[Four-framework comparison](evaluations/frameworks/README.md) · [Explore 56 live teams](evaluations/frameworks/teams.html)

The matched study verifies five simultaneous provider calls per team. The harder lead task failed on all four execution paths. Keep recovery under bounded budgets and native end-to-end coordination as open release checks.

[Interactive checklist](evaluations/releases/da496db.html) · [Latest findings](evaluations/releases/da496db.md) · [Manifest](evaluations/manifest.json) · [Run the checks](evaluations/checklist-guide.md)

**Decision on 31 December 2026 — keep the private local alpha. Hold external beta and production.** The target is a trusted operator who can install the kit, define an unfamiliar study, run a team, inspect the final artifact and explain a failure without changing the engine. A hosted multi-user service is a separate release decision.

[Latest agent audit](evaluations/releases/970857a.md) · [Release assessment](evaluations/releases/b4ed87b.md) · [Detailed engineering checklist](master-checklist.md) · [SDK examples](../examples/README.md) · [Architecture](meta-harness.md) · [Visual guide](design/atlas/README.md)

## Work backward from the user's result

Start with the artifact or scientific observation and its acceptance rule. Trace it backward through the published version, independent evaluation, decision, inputs seen by the author, delivery, permissions, scheduler and budget. Repair the earliest missing guarantee. Recheck the same path from primitive to outcome. A message count, a high concurrency peak and a successful build each answer a different question.

### Order of work

```mermaid
flowchart LR
  A["E04 · Single agent and tools"] --> C["E03 · Peer receives the right version"]
  B["E02 · Budget and recovery"] --> D["E01 · Publish and verify"]
  C --> D
  D --> E["E06 · Operator explains the result"]
  F["E05 · Independent installation"] --> G["E12 · Release review"]
  E --> G
  E --> H["E07 · Compare organizations"]
  H --> I["E08 · Quality across use cases"]
  H --> J["E09 · Influence and incentives"]
  I --> G
  J -.-> K["E10 · Dynamic teams"]
  J -.-> L["E11 · Learning over time"]
```

Solid arrows show which checks inform the next decision. Dotted arrows identify later research. Begin E05 in parallel with the delivery work. A blocker in a research study should limit the relevant claims in the release notes.

### Epics

Each row is a separate deliverable with an exit condition. **Partial** means a mechanism exists and a material check is outstanding. **Open** means the required capability or release evidence is absent. These are work priorities. Research epics do not all block a local kit.

| ID | User outcome and owner area | Evidence today | Next check and exit condition |
| --- | --- | --- | --- |
| E01 · P0 | A user opens the requested output and knows whether it passed. Delivery and evaluation | Partial · [37 file versions verified](evaluations/releases/b4ed87b.md) and [campaign](evaluations/production-campaign.md) | Reproduce a truncated multi-part write, a missing deliverable, a stale approval and an incomplete reviewer quorum. Require the same current bytes and acceptance status in the grader, API and UI. |
| E02 · P0 | A user can trust the spending cap and resume interrupted work. Runtime | Partial · [turn recovery](evaluations/releases/970857a.md), [budget tests](../engine/tests/test_budget_admission.py) and [recovery tests](../engine/tests/test_study_recovery.py) | Stop during dispatch, tool effects, publication and review. Show no duplicate effects or concurrent turns for a principal. Reconcile pending usage and provider charges before retry. |
| E03 · P0 | A teammate can see, dispute and revise another's work. Communication | Partial · [durable inbox](evaluations/releases/970857a.md) and [interaction replay](evaluations/harness-reconciliation.md) | Supply a changed file after a handoff. Trace recipient, version opened, decision, resulting write and recheck. Count unanswered and late requests. Keep independent review isolated. |
| E04 · P0 | A single agent can work with bounded context and appropriate tools. Agent harness | Partial · [20 tool measurements reproduced](evaluations/releases/970857a.md), [memory](evaluations/memory.md) and [context](design/context-scaling.md) | Compare minimal and assisted context under the same cap. Verify per-agent grants, Bash and Python isolation, unavailable web or MCP tools, stale notes and context loss. Preserve private boundaries. |
| E05 · P0 | A developer installs and adapts a study locally. SDK and packaging | Partial · [external install](../examples/README.md) | Repeat on an independent machine and supported Python/OS matrix. Freeze public options, version policy and migration tests. Verify old checkpoints fail safely on incompatible capabilities. |
| E06 · P0 | An operator can follow progress, costs, errors and outputs. Dashboard | Partial · [API checked](evaluations/releases/b4ed87b.md) across 24 [local campaign records](http://127.0.0.1:4317/campaigns) | Independently open one success, one failed run and one interrupted run. From the UI alone, locate the last valid artifact, owner, blocker, spend and next possible action. Verify redacted export. |
| E07 · P1 | A study author can choose how a swarm organizes. Swarm harness | Partial · [26 previews](../examples/organization.py) | Run the comparison below. Verify permissions, real overlap, fairness and the actual collaboration graph separately. Evaluate shared progress under independent scheduling. |
| E08 · P1 | A user can judge quality across domains. Use cases | Partial · [16-study inventory](evaluations/releases/b4ed87b.md) | Freeze grading, repeat a knowledge, optimization and creative task on the same build, compare solo and team, and count missing submissions. Add social results with their own scientific criteria. |
| E09 · P1 | Researchers can distinguish influence from coincidence. Collective intelligence | Partial · [network audit](evaluations/classical-swarm.md) | Vary topology, information access or incentives one at a time. Track exposure, adopted evidence, prior choices, concentration, diversity and welfare. Test role rotation and an isolated control. |
| E10 · Research | A project can recruit and retire temporary workers. Membership | Open · [lifecycle proposal](meta-harness.md#persistent-agent-with-a-changing-swarm) | Start with bounded admission. Exercise crash, leader loss, stale leases, authority revocation and budget return before recursive spawning. |
| E11 · Research | Experience improves later work. Memory and learning | Open · [sleep-time experiment](design/context-scaling.md) | Compare agent-requested reflection and idle review with no review. Require net benefit on unseen tasks after charging background calls. Maintain rollback. |
| E12 · Release | A new user runs safely without the original developer. Distribution and operations | Open · [release gates](#release-gates) | Complete unaided onboarding, independent install and restore, data and license review, release notes and rollback. A hosted deployment also needs tenant isolation, authentication, egress controls and quota enforcement. |

### First milestone

Close one complete E01–E06 path before adding more mechanisms. Use the library guide that previously exhausted its budget without a file. Prove the final stored version, its review and the operator view agree. Add a different deliverable and a changed dependency to check generality. Then compare organization patterns on a single frozen task. A failed run whose cause is visible is a useful diagnostic result and remains a failed task.

### Organization is an experiment

[Run the free SDK preview](../examples/organization.py). Hold the task, scoring, model, topology, turn allowance, budget and all tool permissions except publishing fixed. Cross five, six and seven agents with two schedules and four organizations. Two solo schedules bring the total to 26. The preview does not launch a model.

| Pattern | Coordination cue | Shared writer permission | What the comparison isolates |
| --- | --- | --- | --- |
| Open peers | None | Everyone | With independent scheduling, agents can act without waiting for the whole team. Observe whether leadership develops. |
| Leader and shared forum | Named coordinator | Everyone | Effect of a coordination request with equal authority |
| Publisher only | None | One member | Effect of centralizing publication alone |
| Coordinator and publisher | Named coordinator | The same member | A fixed lead with a publication bottleneck. Worker conversations remain open. |
| Solo control | None | Sole participant | Whether a team improves the result at equal total spend |

Both schedules have bounded participation and a fixed roster. Independent scheduling removes the global barrier. It still has a queue, admission order and per-agent limits. All members can access messages and the task tools. Automatic project summaries are currently restricted to synchronized rounds, so the matrix omits them in both schedules. A named coordinator has no new power to schedule or spawn others.

**Separate mechanisms worth testing next**

| Mechanism | Existing support | Missing evidence or engineering |
| --- | --- | --- |
| Orchestrator with workers | A lead can request work on the board and integrate results | A lead with exclusive delegation, cancellation and worker admission needs a separate authority model. The publisher comparison only controls writes. |
| Local interaction | [Routing and exploration matrix](../examples/pattern_matrix.py) includes a ring | Hold information access constant where possible. Compare delay, loss, duplication and adoption with a broadcast team. |
| Independent search and selection | [Scheduling and prediction](evaluations/production-campaign.md) have measurable candidates | Compare blind selection, shared scores and peer deliberation on fresh instances at equal spend. |
| Persistent lead and temporary teams | [Carry verified output forward](../examples/README.md#inspect-a-live-campaign-without-spending) across runs | Transferring a document does not preserve an agent or change membership during a run. Start with E10. |

Keep a message stream for speech and a task board for commitments, ownership and revision checks. Link both to the same versioned files and show their changes together to the operator. A message should never silently grant authority or mark work complete. Measure who received a change, who opened the relevant version and which action followed. Leave strategy to the team.

A team that invents a division of labor once demonstrates a candidate behavior. To investigate learning, rotate actor identities, repeat with fresh inputs, compare with and without preserved experience, and measure whether the organization adapts to a changed bottleneck. Record who proposed, claimed, revised, verified and published. Inspect outputs blind to the arm. Do not treat a single dominant speaker as proof of leadership.

### How to keep this current

For every change, use the [failure review procedure](evaluations/feedback-loop.md). Append a dated record under [evaluations/releases](evaluations/releases/) with revision, epic IDs, hypothesis, checks, evidence, failures, decision and next falsifiable test. Preserve failed results. Update the affected row above and the latest link. Keep raw traces, receipts, keys and personal data local. A new build cannot inherit a behavioral pass from a historical campaign.

## Release gates

| Stage | Work and evidence required | Status |
| --- | --- | --- |
| Historical alpha 0.4.0a1 | Build a wheel, install outside the checkout, check data and assets offline, exercise a user-defined study and grader with both providers, inspect a failed draft and a corrected version | Tested on one macOS Python 3.13 environment. Wheel remains local |
| Historical alpha 0.4.0a2 | Install the wheel outside the checkout, audit versioned change requests, test a final writer and export an offline report | [Nine mixed and six Luna order trials](evaluations/procurement.md) across development revisions. Mistral HTTP 402 interrupted one trial. Six Luna orders passed. Final board-enabled wheel checked offline on macOS Python 3.13 |
| Nightly da496db | Shared final turn, receipt checks and held-out prediction | [Ten live runs](evaluations/releases/da496db.md). Hold promotion until final delivery and unresolved tasks improve |
| Nightly 2c6bf9f | Recover from tool limits, inspect live visibility, repeat scheduling and reinstall the SDK | [Local evidence](evaluations/releases/2c6bf9f.md). Pending settlement checks, late message handling and broader reliability gates |
| Local alpha 0.4.0a7 | Check installed package, archive fidelity, SDK configurations and dashboard build | [Local verification](evaluations/releases/b4ed87b.md). Hold broader release |
| Reliability gate | Version the public API and example manifest, type the run options, test clean Linux and macOS installs across supported Python versions, corruption and cancellation, reconcile estimates and actual charges, export redacted evidence | Open. Inspect shared files for sensitive content before sharing any local report |
| Collaboration gate | Assign each unresolved defect to a reachable writer, retain input and outcome together, follow the exact write through recheck and show pending requests in the UI. Make custom study discovery explicit in a host process | Open |
| External beta | At least three fresh developers each install and adapt a study unaided. Target median under 15 minutes to preview and under 30 to explain a completed or failed live result. Record first error, edits, time, cost and redaction failures. Reproduce on two machines | Open. An isolated developer test is only a proxy |
| Public 1.0 | Resolve distribution license, data attribution and dependencies. Publish compatibility and migration policy, supported tool trust boundary, example pack, known failures, checksums, changelog and rollback instructions. Require frozen evaluation results and human release review | Hold. No public upload or deployment |

Before sharing a wheel, inspect its contents for secrets and run data. Keep provider keys, raw prompts and private workspaces local. Trusted in-process tools are suitable for a local operator. An untrusted shared service would additionally require authentication, per-user isolation, constrained execution and egress, audited secret handling and provider-wide quota control. Keep the prior wheel and an offline data backup. Test restore on a copy before any storage migration.

## Experiments in priority order

[Luna results and software contracts](evaluations/luna-mechanics.md) · Use five to seven agents for the next live comparisons. Check scheduler invariants offline at additional sizes. Keep the collaboration score separate from the release checks. The local alpha includes an opt-in public measurement board.

These are proposed trials, with no automatic spend. Each batch needs an aggregate estimate, remaining campaign allowance and a stop rule. Use real providers for behavior. Offline checks can replay saved traces or verify deterministic contracts.

| Priority and question | Matched comparison | Primary outcome and guardrail |
| --- | --- | --- |
| P0 Can a correction reach the final file? | Same objective across unseen tasks. Vary writer instructions and bounded measurement recall independently in a 2×2 design. Hold permissions fixed. | Verified correction before deadline given a valid critique. Count unsupported edits and false passes. Review uncited changes separately |
| P0 When should work stop? | Fixed rounds vs opt-in objective check at round boundary vs a proposed safe pause at the next action boundary | Correct outcomes per dollar, new calls after first valid write, outstanding decisions and invalidated versions. Never skip required peer review |
| P0 Where does evidence disappear? | Default context vs paired measurements vs versioned decision log with acknowledgement. Introduce delayed evidence and a superseded file | Prompt exposure, acknowledged receipt, accepted revision, stale citations, repeated tool arguments, input tokens and retrieval misses |
| P1 Does the swarm help? | Single agent, isolated parallel search, peer exchange and coordinator. Match aggregate USD, tools and time. Test one decomposable and one sequential task | Held-out score or blinded reviewer preference, latency to usable output, errors propagated and per-agent idle time |
| P1 Does a contribution quota improve diversity? | Scheduling and forecasting, minimum off vs half vs all eligible writers. Randomize order and rotate model assignments | Valid measured candidates, distinct behaviors on fresh instances, selected model regret, held-out quality and peer citations. Track pressure to submit weak work |
| P1 How does capacity scale? | Hold team size at six and vary slots 1, 3, 6. Then vary population 5, 6, 7 at fixed slots. Separately increase per-agent context and total token ceiling under a fixed USD ceiling | Peak actual requests, successful turns per minute, p50/p95 queue and completion, cost, rate limits, duplicate effects and quality. Stop at quota pressure or a quality regression |
| P2 Do incentives distort collaboration? | Shared reward vs promotion framing, equal vs differentiated goals, sparse vs fully connected networks. Randomize persona and model placement | Team utility, concentration of accepted suggestions, dissent retained, reciprocity and exclusion. Inspect transcripts before attributing intent |
| P2 Can agents improve their harness? | Frozen skill vs agent-proposed skill reviewed and enabled only for a held-out cohort | Quality and spend on unseen tasks, new failure classes, evidence of reward gaming. Keep scorer, quotas and permissions immutable |

## Evaluation procedure

1. Freeze goal, expected files, target audience, tool permissions, grader version, model aliases, topology, schedule, seeds, time and dollar cap before running. Separate development data from untouched evaluation data. A seed does not freeze a remote model.
2. Start at the primitive. Test input validation, scope, errors, stale versions and recovery. Reconstruct prompts from recorded inputs, verify that references exist and run a single-agent task before adding peers.
3. Use two or three paired seeds for diagnosis. For a promotion decision, use at least ten fresh pairs per family, counterbalance order, report all failures, paired differences and uncertainty. Add trials if inconclusive and affordable. Predefine the minimum useful improvement and maximum acceptable cost for that family. No automatic rollout on a small pilot.
4. Inspect final stored bytes first. For creative work, blind at least two judges to treatment and order. Require explicit reasons for disagreements. For 2026 coverage, check dates against a frozen independently sourced event list. For code, execute the promised user journeys in isolation. For data science, freeze selection on validation and reveal held-out results once.
5. Trace each failure back through output, write, action, fitted prompt, message delivery, measurement and assignment. Record first broken link, counterexample and regression check. Compare alternative mechanisms with one changed factor. Preserve the control and a rollback path.
6. **Block promotion** for a false success, lost accepted output, unauthorized action, repeated non-idempotent effect after recovery, uncontrolled spend or private-data exposure. Treat plan quality, activity volume, raw token budget and participant count as diagnostics.

See [the earlier release assessment](release.md) for existing use cases and [the trace improvement loop](evaluations/feedback-loop.md) for review practice.
