# A swarm that can finish work and show how it happened

> Historical review before integration. See the [release report](../release.md) for current checks and limitations. Source line numbers describe the baseline.

**Design review · 30 December 2026 · Proposed changes**
Scope is the baseline preserved at `0c92375`. [Explore 92 recorded cases](swarm-experiment-review.html). The two live cases predate several changes in this tree.

## Decision

Keep the independent agents and one logical shared board. Give the user two ways to run the same study.

- **Work** asks for a result. Agents can keep working while a required outcome is missing, useful actions remain and the approved limits allow it. Show the latest usable version, outstanding checks, and who can act next.
- **Experiment** asks a question. Freeze a condition, run the specified number of steps, and measure what happened even when nothing was produced. Never silently add steps or appoint a writer to improve a score.

The first release should let someone open a failed run and answer **What was needed? What changed? Who owns the remaining work? What stopped it?** Use the same evidence to build the next agent's context. This is the smallest change that helps both the team and the person watching it.

## Evidence and gaps

| What we want | What we can verify | Consequence |
|---|---|---|
| Agents retain responsibility across turns | In independent run `01ef8ef0`, a001 claimed the deck, asked for research and ended its turn. Event 39 showed no active claim alongside the previous successful claim receipt. a002 independently claimed the same file and read one search result three times. All three agents ended step two with pass. | File access and responsibility have different lifetimes. Agents and users need to see both. The prompt ambiguity is observable. Its effect on the model needs testing. |
| A team can finish a useful result | In synchronized run `5edbf298`, a001 held the deck claim while a000 was refused. a001 searched, read four times and passed. All six turns counted as acted. Across both runs there were 12 messages, 19 successful tool calls, zero agent file writes and zero handoffs. | A turn can succeed while the goal has made no measurable progress. Both runs stopped after two steps with tokens left. Neither ran out of tokens. |
| One interface covers many use cases | The current catalog exposes 11 studies. The campaign script creates a temporary database per campaign. Home queries the configured engine's latest 50 runs and places them after configuration. | A campaign can be absent from the UI even if all its runs completed. A larger list alone cannot recover them. |
| More agents improve real work | A one-step planner test ran 1,000 scripted turns at concurrency eight. A shorter two-step round-robin condition started just two of 1,000 identities. The 54-case scripted campaign finished every run, with seven unmet task flags. | Report participation, throughput, and outcome quality independently. No live scaling curve is established. |

An older ten-agent trial, `841d7953`, did produce a deck after one teammate read another's research. It subsequently failed in the blog phase. Preserve intermediate results and phase failures together. A structural pass alone cannot establish factual quality.

## System boundaries

```mermaid
flowchart LR
  UI[Study library and run view] --> R[Run registry and admission]
  CLI[Campaign runner] --> R
  S[Versioned study definition] --> R
  R --> Q[Ready queue and budget]
  Q --> A[Independent agent harnesses]
  A --> B[Work items, messages and file versions]
  B -->|revision or deadline| Q
  B --> V[Study checks on pinned versions]
  V -->|outcome and gaps| Q
  A --> E[Recorded actions and effects]
  B --> E
  V --> E
  E --> P[Progress per run and step]
  P --> UI
  P -->|authorized facts only| A
```

Reuse [the existing runtime](../../docs/architecture.md) and [platform proposal](../../docs/design/platform-rfc.md). The following are incremental design choices.

1. **Study definition.** Pin the goal, permitted tools, input audiences, expected output types, mandatory checks, advisory quality checks, stopping policy, and evaluation version. Accept a single agent where the task permits it. Let the scheduler allocate capacity and let agents decide their own jobs.
2. **Run registry.** Assign a stable study, campaign, condition and run ID to browser, API and command-line starts. Record model or script, revision and working-tree fingerprint, seed, topology, concurrency, participation rule and ceilings. Persist the run before dispatch. Register isolated test campaigns through an explicit export and import path with immutable manifests, checksums, origin and restricted access. Deduplicate by source and run ID. Flag conflicting imports and show “summary only” when trace or file bytes are missing. Never scan temporary folders automatically.
3. **Execution.** Keep private memory, bounded inboxes, shared file versions, capability checks, budget reservations, ordered agent turns and recovery. One active turn per agent. Read only changes since the last observed revision plus unfinished commitments, time remaining and relevant check failures. Authorize reads before including evidence in prompts or dashboards.
4. **Progress.** Project facts from committed actions, board updates, artifact versions and validator results. Use a per-run sequence and stable action IDs. Persist a journal entry alongside a state change when they share a transaction. For separate stores reconcile by receipt ID and mark gaps pending. A snapshot at sequence N plus subsequent events must match a full replay. Keep the recorded result distinct from later workspace edits.
5. **Evaluation.** Bind each check to its input version. Updating that version invalidates the current check until rerun. Keep previous checks available for comparison. Report execution outcome, task result, quality and evidence of peer contribution as separate fields.

### What happens when an agent says “I'll write it”

A message is observable intent. Only an explicit board action creates an obligation. The current [work board](../../engine/swarm_lab/harness/work_board.py) already supports post, claim, release and completion with a published version. Reuse it. A short-lived file claim guards editing. Its expiration should emit an event and invalidate the displayed current holder while preserving the historical receipt.

| Transition | Rule | What viewers and agents see |
|---|---|---|
| Open → claimed | A peer voluntarily claims a specific revision. Concurrent losers refresh. | Owner, expected result and latest revision |
| Claimed → waiting | Owner names a dependency revision and bounded deadline. Release the worker slot and any unused file lock. | Waiting on which input, since when, and wake condition |
| Waiting → ready | A dependency changes or the timer fires. Recheck the revision when registering the wait. | Wake reason, current input and remaining allowance |
| Claimed → submitted | Owner publishes a version linked to the item. Current board completion supplies the version receipt. | Author, version and evidence cited |
| Submitted → accepted or needs revision | Run study checks against that exact version. Retain the failed version. | Passed checks, actionable gaps and affected dependents |
| Owner unavailable → open | After a bounded lease and recovery check, reopen unfinished work with a new revision. Reject stale commits. | Previous owner and release reason |

Here “waiting” is an execution state. “Submitted” and “accepted” are review states layered on board completion. They do not require changing the meaning of historical board records. No automatic inference of commitments from free text. A single agent can directly publish a valid result without manufacturing peer tasks.

**Worked example.** A writer requests verified sources on the board, then waits. A researcher claims that request and publishes a note. The writer wakes, reads that exact version, writes a draft and cites the read. Review flags an unsupported claim. A teammate can revise or challenge it. The display links each step to the actual receipt. If nobody accepts the source request, show “Waiting for sources · unclaimed” and the deadline. The scheduler never selects a researcher based on agent ID.

### Completion and stalls

For work mode, check required outcomes after each relevant change and before admitting another turn. On success, preserve the accepted version and finish required phases. Optional follow-ups have separate status. When no one can act, wait for an actual pending signal or deadline. If a full eligible cycle repeats the same reads or messages without a new version, resolved dependency or improved check, surface a stall and offer one bounded opportunity to revise, release or report the blocker. Stop with an explicit reason if the same state recurs. Tune this policy experimentally. Keep hard step, time, call, token and money ceilings. Preserve uncertain effects for review.

In experiments, record the same stall signal passively. Study-specific outcomes can include “no consensus” or “no trade.” Those are valid observations. Only a defined objective can determine whether they are failures.

| Study family | Progress evidence | Outcome |
|---|---|---|
| Research presentation | Verified source → draft version → reviewed claims | Renderable deck plus separately scored factual support |
| Planner or product design | Requirements → design → executable preview → tested behavior | Schema pass, usable app workflow or dimensioned design, with explicit review gaps |
| Naming, consensus or public goods | Participation, opinion distribution, contributions over time | Prespecified convergence or payoff measure with stopping condition |
| Market or mechanism | Offers, accepted exchanges or rule proposals and votes | Ledger consistency or rule validity, then efficiency or distributional measures |

## The interface

**Home opens on studies and runs.** Keep Configure behind New run. Group by study and campaign. Show the goal, latest outcome, live versus scripted evidence, currently active runs, finished samples, and the comparison question. Filters cover study, mode, model, population, schedule, seed and failure reason. Keep archived evidence visible if the engine is offline.

**Run opens on work.** For the independent trace at the end of step two the first screen should read as follows.

```text
AI roundup                              Live model · Ended without a draft
Goal          Publish a sourced presentation                  Open checks
Result        Deck missing · Blog skipped                    View evidence
Last change   a002 read search/a000.md again, then passed
Ownership     No active file claim · Task board data unavailable for this run
Participation 3 of 3 started · 6 turns finished · 2 active slots allowed
Budget        22,707 / 49,000 tokens · 2 / 2 scheduled steps used
```

Below that, show work items grouped by state with owner, dependency, age and version. Select an item to see its timeline and artifact diff. Select an agent to see actions, failures, and cited inputs. Put raw prompts, graphs and tool traces behind evidence links. For historical runs, show “unknown” when evidence is absent. Never convert spent turns into a percentage of the goal achieved.

**Compare opens on outcomes.** Show matched conditions, differing settings, sample count, accepted output rate, quality, cost per accepted result, time to first usable draft, and stalls. Include failed attempts in cost. Mark zero accepted results as undefined cost per success. Keep script and model results separate. A citation establishes declared use. Test causal dependence by changing and withholding the input.

## Required corrections before comparing teams

The [layer-by-layer evaluation](swarm-evaluation.md) reproduced two additional failures. Fix meeting routing first so an explicitly named but unreachable audience never turns into an invitation to other peers. Then replace the generic teamwork success flag with a versioned, study-specific outcome. A placeholder decision document currently earns a success flag and a winner of `deck`. Preserve old metrics as historical data and mark any new rescoring separately.

## Delivery order and checks

1. **Make one complete run understandable.** Register campaigns, save immutable outcomes, expose current ownership and expired claims, and build the work-first summary. Replay the two live failures, an older partial success, a completed planner and a social case. Check that duplicate imports, missing archives, private input access and restart do not corrupt the view. A new user should identify the result and last blocker within 30 seconds without opening raw logs.
2. **Test collaboration before adding scale.** Use a two-input task with a deterministic answer. Give two peers one fact each. Compare one agent with both facts, two agents without the durable board, and two with it. Hold aggregate compute, model, time ceiling and evaluation constant. Change one fact, then withhold it. Expect the answer to change and then become explicitly incomplete. Check claim expiry, message-only turns, simultaneous claims, wake races, stale writes and crash recovery. Run fixtures first. Live trials require a separately agreed budget.
3. **Repeat on different tasks.** Test a presentation, a planner and a social condition. Hold participants and inputs fixed while changing one condition at a time. Compare short and long horizons separately from scheduling. Use repeated paired trials, report variability and review deliverables without revealing condition. Keep single-agent execution available when it wins.
4. **Scale active work.** Replay identical workloads at 10, 100 and 1,000 enrolled identities with explicit participation and worker limits. Track peak active work, unique contributors, queue delay, event lag, memory, contention, fanout, cost and accepted outputs. Page details, stream changes with resumable cursors, and scope notifications to interested peers. Keep the local service until measurements identify a bottleneck. Before multiple hosts, move leases, budget reservations, versioned writes and event publication behind shared transactional ownership and test worker loss.

## Verification on this workspace

- Read the two live SQLite event histories and campaign summaries. The [interactive review](swarm-experiment-review.html) covers 2 live runs, 54 scripted campaign runs and 36 scripted comparison cases across 11 studies. The two live runs share one seed. The current board, waiting support and final-turn notices need their own live evaluation.
- Ran the local engine suite with provider credentials disabled. **385 passed, 2 failed**. Both schedules failed the same lunchbox fixture. Its [expected text](../../engine/tests/test_lunchbox.py#L209) ends after “Packout fit.” The [current review](../../engine/swarm_lab/experiments/lunchbox/plugin.py#L57) adds “Three WebGL concepts.” Both cases passed in a temporary copy with only that expectation updated. Prefer checking stable check IDs and versions independently of display wording. The repository tests remain unchanged.
- Current implementation references include [turn completion](../../engine/swarm_lab/harness/agent_turn.py#L228), [claim cleanup](../../engine/swarm_lab/harness/teamwork.py#L1269), [campaign storage](../../engine/scripts/smoke_campaign.py#L80), [home layout](../../src/components/lab/lab-home.tsx), [run query](../../src/lib/lab-api.ts#L83) and [scale evidence](../../docs/evaluations.md#private-storage-for-enrolled-agents).
