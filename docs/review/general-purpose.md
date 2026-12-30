# Reviewing the swarm runner for hardcoding

The [swarm_reviewer](../../.codex/agents/swarm-reviewer.toml) reviews the code that runs an experiment. A study's peer reviewers evaluate the work produced by the participating models. These are separate roles with separate permissions.

From the repository root, ask Codex to run the reviewer on a change.

> Use swarm_reviewer to review the current diff. Trace a new study through configuration, tool grants, prompt construction, execution, acceptance and the dashboard. Try an unrelated use case. Give a concrete counterexample and regression check for each finding.

The reviewer works read-only. It may inspect existing local evidence. It cannot launch billable work. The [project instructions](../../AGENTS.md) describe how to use the same instructions with a generic subagent.

## Review of changes since `5410637`

The independent reviewer checked the generic outputs reader, activation receipts, runtime ownership and trace checks. The [feedback loop](../evaluations/feedback-loop.md) records evidence from mixed teams. Unrelated checks include a survey report depending on tabular data, a sensor log and a fuel economy study.

- Receipt recovery now checks the actor, round, order and step. Missing historical review IDs produce saved files without a verified approval. Tests cover changing a dependency while preserving the same bytes. The dashboard gets its teamwork flag from the registry.
- An older capstone with 167 replies and no dispatch journal exposed a false zero. The rule now reports unscored. A missing journal cannot replace existing charges. A real interrupted job retained two unresolved reservations. The failure event reaches the diagnostic report.
- Lock acquisition precedes the transition to running. A separate dashboard can signal a sleeping owner, retries check cancellation, and a stop request for an already interrupted owner no longer strands its checkpoint in stopping. The local store tests cover the state transitions. In-flight provider cancellation and cross-host ownership remain unverified.
- The reviewer counted eleven historical files without a digest or write ID. Those are excluded from the verified ZIP. An existing recorded preview can still be shown. No historical votes were recalculated.

## Follow-up on planning and draft ownership

The reviewer inspected the changes on top of `91da228`. [Live trials and replay](../evaluations/personal-plans.md) cover both editing and optimization. The following checks are local host contracts.

| Counterexample | Change |
|---|---|
| A plan crowded out the final tool error at the prompt limit. | Fit normal inputs first. Include the full plan only if it fits, and count omissions. |
| A checkpoint after a read could confuse prior evidence with a read requested in the same reply. | Freeze the pre-dispatch receipt map for pending plan updates and retain it across resume. |
| A reviewer with no writable grant received instructions to revise a draft. The order of two CSV files changed who received the missing one. | Use effective grants for instructions. Prefer an eligible declared lead for a missing draft before distributing unassigned work. Test both checklist orders. |
| A standalone agent could see the plan tool in its environment but miss plan context. | Bind an unspecified turn profile to the actual grants. Preserve an explicit empty set. Bind durable prompts to the original builder so they cannot call themselves. |

Open questions include whether a failed writer should retain the lead after repeated attempts, how to score the quality of a changed decision, and whether additional context earns back its cost across studies.

## Reply limits and review coverage

The read-only reviewer checked the changes after `1ec22f5`. Its counterexample was a one-round dispatch search. An override for a009 changed the estimated cost even when round robin scheduled only a000. Both runtime schedulers and the estimate now share the speaker plan. Additional regressions cover a null default, impossible per-agent or inherited limits and panel evidence from an older policy. An early module name collision with the participation API was caught and removed. The dashboard ignores stale estimates during edits. The report counts provider length stops separately from replies rejected for truncation.

The [live comparison](../evaluations/review-progress.md) separates available tools from actual use. Current peer checks require evidence from a fitted prompt followed by a model reply. A complete page can be a small part of a long file. The runtime cannot infer comprehension. The repair planner can use a spare peer for unanswered reviews and another eligible writer for an absent first draft on a subsequent repair round. Existing authors keep revisions and new peers cannot cancel a recorded objection. The missing-draft change still needs a live repeat.

## First review

The first pass examined local main at `9d58c83`. The second inspected the implementation changes. The evidence below comes from the original records. Historical outcomes remain as recorded.

| Finding | Evidence | Change and regression check |
|---|---|---|
| A file's name selected rules for the whole team | Naming an unrelated file `strategy.md` required two searches. A file named `decision.md` changed which approvals counted. | The study declares research, dependencies, reviewer count, revision policy and bounded previews. A test uses all the old filenames together with no domain rules. |
| A change to the promise left earlier approvals in force | Of five newsletter runs that ended in ordinary peer acceptance, two had two editions with no later approval. In [one](http://127.0.0.1:4317/runs/75dfa9d8c49f4e18a2e332ca8fa53f78#work), student and owner approvals ended at traces 1027 and 1408 before pitch write 1731. In [another](http://127.0.0.1:4317/runs/51881528e83343c4b6e422fb98030700#work), teacher and student ended at 1295 and 1337 before pitch write 1504. | Bind each review to its target and declared source write IDs. Reopen affected checks when a source changes. These timestamps show missing verification. They do not establish a factual contradiction. |
| Some work requests could never pass | A solo newsletter team and a team with no reviewer grants both passed configuration. | Check grants against declared writer tools and eligible independent reviewers before starting delivery work. Allow deliberately constrained observation experiments. |
| Independent reviewers received competing instructions | All 34 prompts across three [panel replays](../evaluations/panels.md) offered messaging while enforcement blocked it. The focused run had zero such offers in 14 prompts. | Build panel prompts directly from the objective, brief, assigned objections and turn evidence. Exclude prior tool returns, private preferences and board updates. Restrict actions to shared reads, reviews and pass in either focus mode. |
| A newsletter and a regression report received slide scores | The observer treated unfamiliar output types as slides. | New observation specifications default to documents. Only slide and view studies opt into their respective heuristics. Custom output types carry no slide score. |

The second pass caught an additional issue with version tracking. Writing, publishing or previewing could mark a version as seen. Peer checks now require a successful shared file read that returned content and matched a recorded write ID. This proves access to a page of the version. It cannot prove the model read every page or understood the material.

## Live checks on December 30, 2026

Both private runs used [the same brief and grants](../evaluations/newsletter-handoff.json), four rounds, ten slots, four Luna agents and six Mistral agents across Flash, Nano and Large. The first tested dependency binding. The repeat added actual read receipts, explicit wait guidance for missing inputs, policy versioning and stronger panel isolation. Neither run invoked a panel. The final byte-integrity check was additionally verified by local re-evaluation on both runs. [Aggregate trace export](../evaluations/live-review-policy.json)

| Measure | [First run](http://127.0.0.1:4317/runs/a40c43a10d3249d9beb4a5746f4271bf#work) | [Repeat](http://127.0.0.1:4317/runs/0798e43938094c4a9afd48599e6b03a5#work) |
|---|---:|---:|
| Peer acceptance | 4 approving reviewers | 7 approving reviewers |
| Rejected model replies | 17 / 186 | 15 / 169 |
| Failed tool actions | 16 / 198 | 1 / 186 |
| Failed file reads | 12 / 115 | 0 / 117 |
| Addressed deliveries visible in a later prompt | 68 / 70 | 82 / 82 |
| Handoffs opened and acknowledged | 0 / 1 | 1 / 1 |
| Handoffs cited in a write | 0 / 1 | 0 / 1 |
| Tokens | 534,076 | 518,081 |
| Estimated cost | $0.15880 | $0.15489 |

In the repeat, a007 read teacher v1 at trace 677. A revision landed at 718. The runtime refused the stale review at 742. The same reviewer opened v2 at 756 and requested changes at 782. The author wrote v3 at 800. Reviewers approved it at 1022 and 1349. The final nine recorded verdicts across four files refer to current writes. The opt-in trace check verifies the reviewer's earlier shared reads, including the pitch for all three editions.

The [output](http://127.0.0.1:4317/runs/0798e43938094c4a9afd48599e6b03a5#artifacts) still illustrates a quality gap. Multiple reviewers repeated a one-word overrun already measured by the host. The owner edition went from 181 to 179 words. The editor opened the private counterproposal after writing the pitch and acknowledged it, but made no subsequent pitch edit. Passing this checklist demonstrates neither creative quality nor uptake of feedback. Both runs missed the 5% invalid-reply target. Two samples with several simultaneous changes cannot isolate the effect of a prompt.

The newsletter above used a historical policy. To verify recorded version 3 decisions without provider calls, use these local studies from the project root.

```bash
cd engine
SWARM_REVIEW_IDS="9be355aaca1b4617b7124e1269a2c76e e4f222601312455c8c02b1aef1182659" .venv/bin/python -m pytest -q tests/test_review_policy.py
```

## Adding a different study

An installed Python study with a delivery checklist can declare the following class attributes. Register the plugin through `register_study`. The kit supplies `peer_check` automatically. No special filename or new condition in the runner is required.

```python
from swarm_lab.harness.review_policy import Dependency, ReviewPolicy

criteria = {
    "assumptions.txt": "Are the constraints explicit?",
    "allocation.csv": "Check capacity against the stated constraints.",
}
review_policy = ReviewPolicy(
    dependencies=(Dependency("assumptions.txt", ("allocation.csv",)),),
    previews=(("assumptions.txt", 600),),
    reviewers=1,
    require_revision=False,
)
```

Declare every direct source that should invalidate a vote. A preview supplies context. Only a shared read satisfies a required read. An optional `Research` rule checks distinct queries and cited hosts against recorded search results. It cannot establish truth. Studies that use a custom writer should declare its tool name in `writer_tools`. The built-in newsletter, storyboard and studio studies keep their two-reviewer and revision requirements.

The dashboard retains the original acceptance decision after a run finishes. A newly commissioned dispute replay requires a matching recorded policy version. Earlier unversioned cases remain inspectable but cannot be submitted to a new panel. This avoids attributing source reads to reviewers without evidence.

## Research flow review after e33cc16

The independent reviewer found premature acknowledgment, credit from a future
prompt, impossible single-use grants, hardcoded search eligibility and a race
between source and dependent corrections. The local checks cover all five.
The audit replays the original study with transfer exposure delayed past the
last shared write. It must then report no overlap. A separate schema and data
example checks scheduling order and preserves parallel independent work.

Runtime admission and panel import require the current policy fingerprint.
Historical dependency audits can recognize an exact older read contract even
when the URL counting policy has changed. The original study scores stay intact.
Newly registered evidence adapters still need live verification. The scheduler
orders acyclic edits by owner. Cyclic ownership or two related edits by the same
agent still require a final version check and can leave unresolved work.

## Remaining work

- Verify a real dispute with independent panelists under the new policy and measure the effect on dissent. A run that ends before a panel convenes cannot verify that path.
- Exercise the dependency check with unrelated live workloads. Structural tests cover arbitrary path names and multiple sources.
- Move study-specific model defaults, rendering tools, voting rules and roundup conditions out of shared code where an unrelated study can trigger them. Keep cost limits and permission checks enforced by the host.
- Evaluate personal plans and memory consolidation separately. A review receipt invalidates a vote. It does not revise a private journal or guarantee that an agent updates its plan.
