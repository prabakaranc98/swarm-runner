# Release and experiment plan

30 December 2026 · Private local alpha · [Master checklist](master-checklist.md) · [Architecture choices](swarm-architecture-patterns.md) · [SDK quickstart](../examples/README.md) · [Latest evidence](evaluations/sdk-and-contributions.md)

**Ship a local experiment kit first.** A developer should be able to install it, define an unfamiliar goal, attach a tool and a grader, run a mixed team and explain a failed result without editing the engine. The SDK, API, worker and dashboard should use the same study definitions, capability checks, scheduler, storage and metrics.

## Release gates

| Stage | Work and evidence required | Status |
| --- | --- | --- |
| Private alpha 0.4.0a1 | Build a wheel, install outside the checkout, check data and assets offline, exercise a user-defined study and grader with both providers, inspect a failed draft and a corrected version | Tested on one macOS Python 3.13 environment. Wheel remains local |
| Private alpha 0.4.0a2 | Install the wheel outside the checkout, audit versioned change requests, test a final writer and export an offline report | [Nine mixed and six Luna order trials](evaluations/procurement.md) across development revisions. Mistral HTTP 402 interrupted one trial. Six Luna orders passed. Final board-enabled wheel checked offline on macOS Python 3.13 |
| Reliability gate | Version the public API and example manifest, type the run options, test clean Linux and macOS installs across supported Python versions, corruption and cancellation, reconcile estimates and actual charges, export redacted evidence | Open. Inspect shared files for sensitive content before sharing any local report |
| Alpha 3, collaboration | Assign each unresolved defect to a reachable writer, retain input and outcome together, follow the exact write through recheck and show pending requests in the UI. Make custom study discovery explicit in a host process | Open |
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

See [current release assessment](release.md) for existing use cases and [the trace improvement loop](evaluations/feedback-loop.md) for review practice.
