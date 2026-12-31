# Swarm runner design audit

Revision 1a0ba58 · Local research alpha · [Capability counts and review assignments](coordination-evidence.json) · [Previously measured outcomes](../evaluations/luna-mechanics.md)

**The runtime can faithfully execute a plan that has no path to completion.** Check feasibility before spending, preserve the needed capabilities and remaining turns as the run evolves, and prove completion against the current artifacts. Keep creativity, cooperation, dissent and solution quality as separate outcomes.

## The four responsibilities

A **primitive** is an operation with a defined input, permission, state change, failure result and receipt. The **runtime** executes these operations and owns durable state. The **harness** decides which operations and context are available, what gets checked and when the next decision is needed. These are logical responsibilities. Several currently share the same Python modules.

| Layer | Responsibilities and primitives | Main implementation under engine/swarm_lab/harness |
| --- | --- | --- |
| Agent runtime | Serialize a worker's turns, dispatch a model request, reserve and settle spend, perform a permitted effect, checkpoint, cancel, recover | scheduler, policy, budget, activation_store, workspace |
| Agent harness | Assemble a bounded prompt, project skills and memory, parse actions, read a source, update a plan, execute a tool, inspect a receipt, decide to continue or yield | agent_harness, agent_turn, context, personal_plan, kit |
| Swarm runtime | Schedule participants, route messages, publish versions, claim work, signal waiters, enforce shared budgets, persist events | teamwork, topologies, work_board, store, manager |
| Swarm harness | Define a common goal and participation policy, expose public evidence, delegate, request changes, arbitrate disputes, reserve independent checks, apply acceptance and stop rules | contributions, changes, repair, acceptance, review_policy, study plugins |

A turn is capacity to act. A task is an obligation. A message is information. A vote is evidence about a particular version. None substitutes for another.

## What actually happened

The six baseline 5–7 person scheduling and forecasting teams had 36 agent slots, 387 recorded prompts and 20 successful inbox reads. No explicit grant or prompt exposed work_list or work_update. Scheduling had no plan_update grant. Forecasting granted it to all 18 participants and the name appeared in 166 prompts, with zero calls. memory_write appeared in 337 prompts with zero calls. These counts concern explicit tools. Automatic memory handling still runs. A mention does not prove usable access or comprehension. The public score board, message inbox and work-item board perform different jobs.

Of 29 local live records with repair rounds and a saved acceptance gate, ten passed acceptance, 17 had at least one unresolved file, and two had all files approved but too few distinct approvers. This historical set mixes revisions and tasks. It is not a reliability estimate.

- In 6545c31a the last round revised report.md from v1 to v2 and assigned only a003 to recheck it. The policy required two independent reviewers. In 8e9f0fb9 the final round began with an approved v3 and one current reviewer. No recheck started. Both runs failed closed.
- The five-agent run had an invalid selection. The seven-agent run still had an objection. Additional affirmative votes cannot cure either defect.
- The original runtime audit correctly detected no inconsistency in these terminal records. Its checks did not detect that the scheduled assignments were insufficient. This is a missing test of whether the system can make progress.

## Prioritized failure register

**Observed** means a trace or offline reproduction exists. **Design** means code inspection shows a constraint or gap. **Risk** is a hypothesis to test. P0 concerns trust or avoidable dead ends. P1 concerns reliable operation and scale. P2 concerns experiment validity and longer-term extensibility.

| Priority | Evidence | Problem and consequence | First test or change |
| --- | --- | --- | --- |
| P0 | Observed | SDK document preview accepts a mandatory tides.md study with only fs_read for every participant. The study can start without a producer. | Validate a scheduled producer for every required effect, including custom tools. Permit output-free studies. See sdk.py and experiments/resolve.py. |
| P0 | Observed | agent_turn.py checks the 12-work-step limit after the batch. Independent review found 17 successful tool actions in a historical 3D reply. This is distinct from a dollar overrun. | With one slot left submit several actions. Check the effect count before dispatch and after restart, including memory exemptions and the legacy loop. |
| P0 | Observed | repair.plan_rechecks skips approved files and usually assigns one peer per open file. acceptance.evaluate also requires distinct reviewers across the entire gate. | Compute current distinct reviewers, then allocate missing eligible peers across files. Preserve objections and never count the author. Test single and multiple outputs, stale votes and scarce peers. |
| P0 | Design | plan_uncovered skips files with votes. One vote can coexist with a missing quorum. | Recompute after actual responses. Use spare peers for missing coverage only. Prohibit replacing a dissenting vote with another verdict. |
| P0 | Observed | A correction can arrive after the writer's last prompt. [Order trials](../evaluations/procurement.md) distinguish this from an ignored visible correction. | Give required transfers a recipient, source version, acknowledgement deadline and explicit fallback. Report blocked work when no eligible turn remains. |
| P0 | Design | WorkBoard completion checks current ownership and bytes. That alone cannot prove the assigned objective or semantic validity. | Require a task-specific verifier when the contract needs one. Reopen dependency checks on replacement or deletion. |
| P0 | Risk | Concurrent effects can outlive a usable recovery cursor. Local state and an external operation can disagree. | Interrupt before dispatch, during execution, after effect and before receipt. Reconcile unknown outcomes before retrying. Never promise exactly-once external effects without support. |
| P0 | Design | Tool permission, filesystem scope and isolation are distinct. The read-only MCP adapter relies on the operator's server contract. | Before multi-user operation, test per-user isolation, least privilege, credential separation, outbound access, cancellation and output limits for Python, shell, MCP and plugins. |
| P0 | Risk | Retrieved web content, messages or skill text may conflict with the assigned goal or request additional authority. | Verify grants outside the model, preserve source identity and test conflicting instructions. No peer-authored content should confer privileges. |
| P1 | Observed | Tool inventory overstates what each profile can use. Authors may assume planning, claims and handoffs are enabled. | Show effective grants per phase, reason for omissions, route availability and which tools appeared in fitted prompts. |
| P1 | Design | A single private plan can become stale. Its file receipts do not capture every assumption or teammate commitment. | Distinguish private reasoning notes from public commitments. Invalidate affected plans when a source or owner changes. |
| P1 | Design | Context fitting protects task text but bounded later content competes for space. A long tool description can crowd out recent feedback. | Record dropped sections, source freshness and retrieval paths. Test oversized briefs and contradictory late evidence across providers. |
| P1 | Design | Journal, working list, explicit notes and activity log have different retention. A pass or idle period does not itself reconcile contradictions. | Test key replacement, expiry and source changes across compaction, idle, checkpoint and resume. Preserve unresolved dependencies outside summaries. |
| P1 | Observed | Repeated reads and repeated experiments consume capacity. In three scheduling trials 134 tests covered five different parameter pairs. | Surface duplicate input fingerprints and negative results. Let studies permit independent replication when appropriate. |
| P1 | Design | An addressed message can be omitted from a bounded prompt. A valid reply can retire a visible message without resolving the request. | Separate sent, routed, exposed, acknowledged, disputed, acted upon and verified. Keep required obligations durable even after inbox retirement. |
| P1 | Risk | A suggested owner, stale claim, departed worker or circular wait can strand work. | Test lease expiry, reassignment, conflicting claims, deadlock detection and stale workers resuming after transfer. |
| P1 | Design | Independent activation improves utilization but peers can see different versions. Synchronized rounds wait for slow participants. | Match total budgets and vary slots separately from population. Measure tail waits, conflicts, time to first valid artifact and starvation. |
| P1 | Risk | Per-run budgets may collectively exceed a provider quota during simultaneous studies. Tool charges and unreported usage complicate admission. | Introduce shared provider admission and unknown-cost accounting. Test cancellation, retries, rate limits and fairness across runs. |
| P1 | Design | Agent loops, phases, prompt policies and study branches coexist in a large teamwork engine. New capabilities can bypass one execution path. | Run the same contract suite through standalone, round, independent, repair and resume paths. Extract interfaces where divergent behavior appears. |
| P1 | Design | A plugin registered inside an SDK process is not automatically installed in the web server. | Display a versioned study and capability manifest. Fail clearly on a missing or incompatible plugin during replay. |
| P1 | Risk | Aggregate counts obscure blocked ownership, stale results and unavailable reviewers. Exporting raw traces can expose private work. | Provide a redacted run timeline with latest artifact, unresolved dependency, responsible agent, remaining capacity and stop reason. Test redaction separately. |
| P2 | Observed | Agents can cite one another in a cycle. Two citations can descend from a single measurement. | Preserve original experiment identity. Count distinct independent measurements and trace adoption separately. |
| P2 | Observed | A validation winner can lose on hidden data. Peer acceptance, score and report correctness can disagree. | Report each dimension separately. Freeze new holdouts and compare against conventional algorithms and equal-cost isolated teams. |
| P2 | Risk | Incentives may reward publishing first, visible activity or popularity over useful work. | Randomize incentives, rotate identities, measure unsupported claims and marginal improvement. Avoid inferring intent from traces. |
| P2 | Risk | A self-edited skill may overfit the current evaluator or carry private context across studies. | Version proposals, isolate evaluation, deny access to grants and graders, require held-out evidence and rollback. |

## Design to develop

Use one execution engine with a study-selected collaboration policy. Start with independent proposals for search, a dependency graph for coupled deliverables, a coordinator for synthesis, or an explicit voting protocol for collective decisions. Separate the live social interaction network from the dependency graph. An agent may hear from many peers while owning only one required result.

1. **Compile the contract before launch.** Declare required artifacts, allowed producers, evidence sources, reviewers, deadlines, limits and stop conditions. Compute feasibility against effective grants and scheduled phases. Open exploration can omit mandatory deliverables.
2. **Track obligations separately from conversation.** Persist task ID, owner, inputs and versions, state, remaining attempts, deadline, verifier and escalation. Agents decide how to solve the task and may propose changes.
3. **Recompute after each material change.** Invalidate dependent receipts, assign the smallest sufficient set of reachable workers and reserve revision and review capacity. Surface a specific blocker if the remaining schedule cannot satisfy the contract.
4. **Keep model context small.** Supply stable goal and constraints, active assignment, unresolved decisions, recent changes, evidence references and remaining budget. Retrieve details on demand. Record what actually survived prompt fitting.
5. **Separate four verdicts.** Did the software obey its constraints? Was the task still schedulable? Was the deliverable correct? Did coordination add value relative to matched alternatives? Only the first two should be deterministic harness checks.

## Reading that informs these choices

- [Multi-agent failure taxonomy](https://arxiv.org/abs/2503.13657) distinguishes system design, agent alignment and verification failures. Classify the earliest failure before attributing downstream behavior to prompting.
- [Anthropic on context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) discusses compaction, structured notes and retrieval. Evaluate what survives each transition.
- [Anthropic's research system](https://www.anthropic.com/engineering/multi-agent-research-system) describes delegation and parallel exploration. Use this pattern when evidence collection can be partitioned.
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) separates checkpoints and persistent stores. Treat execution recovery and knowledge retention as different requirements.
- [Earlier comparison of SwarmChat, Letta and other builders](../swarm-architecture-patterns.md) explains alternative communication and memory designs.

## Reproduce

From the repository root run `engine/.venv/bin/python engine/scripts/audit_coordination.py RUN_ID ...` with the IDs in the accompanying JSON. It reads the local database without making provider calls. Prompt mentions are literal name counts. Explicit grants exclude implicit defaults. The audit shows recorded states, not an agent's mental process. The independent reviewer also flagged the step limit and unreachable document output. The SDK counterexample was reproduced offline. No new live runs or runtime changes were made for this review.
