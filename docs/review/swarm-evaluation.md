# How to tell whether a swarm works

> Historical review before integration. See the [release report](../release.md) for current checks and limitations. Source line numbers describe the baseline.

[System design](swarm-system-design.md) · [Run explorer](swarm-experiment-review.html) · [Offline checks](../../engine/scripts/evaluate_swarm.py) · [Observed results](swarm-checks.json)

## The problem to solve

Given a goal, a bounded amount of compute, a set of inputs with different audiences and a rule for judging the outcome, can agents work independently, exchange only what they need, and combine their work into a better result than a single agent could produce at the same total budget? Can an observer reconstruct the result and explain a failure from recorded actions?

The platform also needs to support experiments where a group is allowed to disagree, defect, stall or fail. A simulator should reproduce those conditions faithfully. A work service should help agents recover from them. Measure these separately.

## What actually failed

| Question | Evidence from this review | What to change |
|---|---|---|
| Can the intended configuration start? | The two live runs did start. Their driver explicitly set `luna_responses=True` in an isolated, preflighted process. The current form omits that field and defaults the strict OpenAI capstone to `gpt-4o-2024-08-06`. The default UI therefore cannot reproduce those settings. | Show effective model, route, readiness, ceilings, enabled tools, eligible agents and output checks before start. Reuse the engine's admission check. Retain the account and budget gates. Record preflight failures separately from failed work. |
| Can an agent finish a sequence? | In both scheduling modes an offline agent was ready to claim, then message, then write on successive calls. Only the first two calls ran during its one turn. The turn loop ends on a message-only reply after a work tool. A successful message also qualifies as acted. | In work mode make a message a communication event. Require a separate continue, yield, wait, finish or blocked outcome within a bounded turn. Explicitly expire the file lock and carry a separate work commitment forward. |
| Can agents work separately? | Four scripted agents wrote four distinct notes under each scheduler. The probe used one slot to isolate identity and routing. Existing tests separately verify parallel overlap and that a slow peer need not block progress. | Evaluate private-task correctness and independence with a slow peer, shuffled order and a failed peer. Distinct files alone establish neither autonomy nor useful division of labor. |
| Does information arrive? | The live traces contained 15 exact matches in later prompts for 16 intended message-recipient pairs. The missing earlier message was followed by another from the same sender. The current context builder keeps the latest line per sender. | Keep bounded chatter. Deliver outstanding requests, corrections, cancellations and decisions by stable ID until acknowledged, superseded or expired. Record what was omitted from context. |
| Is communication scoped correctly? | A directed message from a000 to unreachable a002 in a four-agent ring was refused. A meeting with the same explicit audience was marked successful and reached a001 and a003. The sender's reachable neighbors became the audience when filtering left an empty list. | Reject unreachable explicit audiences. Use the default audience only for an intentionally open invitation. Test mixed reachable and unreachable lists, empty lists, duplicate IDs, self, and zero neighbors. A meeting invitation is not attendance or agreement. |
| Did collaboration produce work? | The historical live teams logged 39 generations, 10 successful shared reads, zero agent writes and zero handoffs. They stopped at two main steps with budget left. The current deterministic dependency fixture computes 151, changes to 155 when one private input changes, and produces no answer when it is withheld. | Transfer the same hidden-input challenge to real agents. Separate team communication from dependency on a peer's work. The newer board and wait tools were absent from these live prompts. |
| Was a collective decision reached? | Three fixture agents ran. One wrote “No decision was made.” to `mechanism.md`. No one voted. The engine reported completed, task success true, and winner `deck`. Four of seven teamwork studies accepted the same placeholder at the file gate. | Separate valid submission, quality of a rule proposal, ratification and decision correctness. Require decision evidence whenever the study claims a decision. Keep free discussion available without imposing a vote. |
| Can we see and reproduce a run? | Separate temporary campaign databases, a 50-run query, and separate scheduled-step, work and trace panels make the path hard to follow. The 92-case explorer consolidates three reports for diagnosis. | One searchable catalog with campaign provenance, an outcome-first run page and per-agent work history. Link every displayed fact to a receipt or label it unavailable. |

The two new behavioral failures are independent of the historical capstone. Neither a misrouted meeting nor an erroneous vote was observed in those two trials. The trials establish a failure to produce work, without isolating how much each prompt, model, step limit or scheduling choice contributed.

## Where runtime responsibility belongs

| Boundary | Owns | Contract to the next layer |
|---|---|---|
| Primitive | A single filesystem, memory, search, script, or remote operation | Typed input, scope, version, deadline and receipt with observed outcome or uncertainty |
| Agent harness | Private workspace and journal, permissions, available tools, input context, attempt accounting and action parsing | An authorized observation and a bounded way to act, with exact read and write references |
| Agent runtime | One identity across turns, commitments, feedback, retries and verification | A checkpoint plus reason to continue, wait, yield, finish or request help |
| Swarm runtime | Worker slots, topology, message delivery, board revisions, subscriptions, shared budget and recovery | Globally consistent shared state, explicit eligibility, terminal cause and replayable events |
| Study and evaluator | Goals, evidence requirements, optional decision rule, success criteria, comparison conditions | Independently recomputable result with uncertainty and limitations |

The current code has four starter social studies using a round-based message loop, four teamwork studies using the legacy conversation/tool loop, and three teamwork studies using the structured action loop. Scripted mock plans are another execution path. Run the same contract probes where a capability is advertised. Preserve social rounds where synchrony is the experimental variable.

### Agent runtime

On activation, reconstruct a short work record from the last checkpoint and new receipts. Include the goal, open commitments, dependencies, remaining allowances, new evidence, last failed check and next legal operations. Reconcile expired claims before presenting historical tool success. Never infer a completed action from generated text.

After each action, compare the version, dependency or check state before and after. Re-reading an unchanged input without a new question is a stall signal. Give the agent the evidence to decide whether to try a different operation, save a draft, wait or report a blocker. Count repeated non-progress against a fixed allowance. An agent may legitimately pass when no useful action is available. Preserve the agent's freedom to choose its work.

### Swarm runtime

Run at most one activation per identity and a bounded number across the team. The scheduler grants an execution slot. Agents claim work themselves. A work item, an edit lock and a worker slot have independent lifetimes. Release the slot during waits. When work changes, wake subscribed peers using an item ID and revision. Replay a wake without repeating the committed effect. Detect circular waits, expired owners, missing producers, unreachable recipients and budget starvation separately.

Keep message, meeting, shared-file and task-board visibility as separate policy dimensions. A ring constrains messages but may leave a global board readable. A no-communication control must also remove shared files, board notices, shared search results and recaps that convey the answer. Keep private tasks and capability keys outside shared prompts.

Record a run sequence, agent, activation, cause, operation ID, subject version, intended and actual recipients, result, elapsed time and usage on relevant events. Track a message through requested → accepted → delivered → shown → acknowledged → used. Some stages will be unknown. Only a controlled variation demonstrates that the result depended on that input.

### Collective decisions

First ask whether the study is about designing a rule, agreeing to it, or using it. For an actual decision, freeze the proposal version, eligibility, deadline, quorum, permitted choices, abstention, tie policy and whether ballots can change. Bind each ballot to a registered identity and proposal revision. Store private ballots with separate visibility from the public tally. Deduplicate repeated operation IDs. Replay the tally independently, retain dissent and record whether the selected option was implemented.

The external grader in the offline script uses a deliberately simple example with three eligible agents, quorum two and two votes required to win. It checks ten cases including duplicate and stale votes, abstention, order changes, a pivotal vote flip and missing evidence. These are reference checks, **not a voting service in the current engine**. For tasks with ground truth, evaluate correctness separately from agreement. For preferences, report support, dissent and sensitivity to ordering.

## Evaluation sequence

Use each lower layer to localize failures. A passing fixture means a specified behavior is possible under controlled inputs. Evaluate model choices separately.

| Layer | Controlled challenge | Acceptance or measurement |
|---|---|---|
| Primitive | Read a known value, write a version, overwrite from stale state, omit scope, interrupt a write | Exact content and author, no unauthorized mutation, previous version recoverable |
| Harness | Restrict capabilities, change document audiences, supply malformed actions, exhaust budget, restart | No inaccessible content exposed, actionable failure, no duplicate side effect or overspend |
| Single agent | Give a complete task to one agent, then vary a fact or a tool error | Correct result, recovery rate, verified output, time and cost to first valid version |
| Independent agents | Disjoint private tasks with one slow or faulty peer | Correct per-agent outputs, overlap when slots permit, no identity cross-talk, bounded queue delay |
| Communication | Direct, group and broadcast routes with controlled nonces, burst traffic and unreachable targets | Zero unintended recipients. Count intended, delivered and later visible pairs separately |
| Collaboration | Split essential facts, change a pivotal fact, withhold it, or introduce an irrelevant one | Result changes only when required. No fabricated completion. Trace the peer version to the final output |
| Collective decision | Known votes, tie, abstention, invalid and stale ballots, missing quorum, misleading majority | Replay matches the declared rule, no fictitious winner, truth and consensus reported separately |
| Swarm outcome | Compare one fully informed agent, independent agents with a fixed aggregator, and communicating peers | Accepted outcome rate, blinded quality, time, total cost including failures, duplicate effort and unique contributors |
| Durability and scale | Increase enrolled identities and active slots independently, stop a worker mid-effect, replay | No lost acknowledged result, unresolved effects held for review, bounded memory, tail latency and UI lag |
| Operator experience | Ask someone to identify the goal, last contribution, blocker and next option from a saved run | Time to a correct explanation, incorrect conclusions, agreement with recorded evidence |

### First controlled experiment

Start with the existing three-private-fact sum task. Compare one agent with all facts, three isolated agents with a predefined reducer, three communicating agents, then the same team with the durable board enabled. Define the reducer in advance and count its cost. In separate paired comparisons vary only schedule or horizon. Shuffle identities and fact ownership. Use the same model, inputs, cost and time ceilings across matched conditions. Include change, withdrawal and irrelevant-input controls. Verify every accepted answer against the hidden inputs. Repeat on a planner with distributed requirements, then a presentation with independent source checks.

Keep development examples, frozen regression cases and unseen acceptance cases separate. Predeclare the minimum useful improvement and acceptable cost and latency. Pilot for variability before choosing the number of independent tasks and repetitions. Compare paired differences across tasks with uncertainty intervals. Count timeouts, invalid outputs and budget failures in the denominator. Repeated calls within one run are not independent samples. Use blinded, randomized pairwise human review for qualitative results and report disagreement. Do not claim a swarm advantage from one seed or scripted policies.

## Reproduce this review

From the repository root, run the following with the existing Python environment.

```sh
engine/.venv/bin/python engine/scripts/evaluate_swarm.py > /tmp/current-checks.json
```

The script initializes temporary stores and substitutes an in-process policy for hosted generation. It reads the archived live database in read-only mode if available. It returns 1 while behavioral gaps or selected test failures remain. The planning probes deliberately omit a valid planner so a missing planner is expected. Score those probes on the specific action, audience or file, independently of overall run status.

The 121 selected checks passed across primitives (16), harness (22), turn execution (13), communication (5), scheduling and durability (24), collaboration (22), social dynamics (3) and evidence (16). They overlap the larger suite. The 387-test run recorded 385 passes and two outdated lunchbox expectations, detailed in the [design review](swarm-system-design.md#verification-on-this-workspace). The separate routing and decision probes still fail. No new paid inference was used.

### Implementation anchors

- [Current form](../../src/components/lab/config-form.tsx#L184), [strict admission](../../engine/swarm_lab/harness/teamwork.py#L213) and [campaign setup](../../engine/scripts/smoke_campaign.py#L98)
- [Agent loop exit](../../engine/swarm_lab/harness/agent_turn.py#L408), [context selection](../../engine/swarm_lab/harness/context.py#L67), [meeting routing](../../engine/swarm_lab/harness/teamwork.py#L2384) and [board transitions](../../engine/swarm_lab/harness/work_board.py#L211)
- [Generic file gate](../../engine/swarm_lab/experiments/plugin.py#L106), [decision study](../../engine/swarm_lab/experiments/swarm_studies.py#L352), [teamwork metrics](../../engine/swarm_lab/harness/teamwork.py#L3136) and [private input controls](../../engine/tests/test_study_registration.py#L89)
