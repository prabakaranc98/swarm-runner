# The swarm meta-harness

[Read the four-page illustrated guide](design/atlas/swarm-harness.pdf)

[Architecture diagrams in SVG and PNG](design/atlas/README.md) · [20 coordination patterns and live exploration evidence](design/exploration/README.md)

A team member should be able to answer six questions from a bounded, permission-filtered view. What outcome are we pursuing? Who is here and what can they do? Which part do I own? What changed since I acted? Who needs my result or can challenge it? How much time and budget remain for delivery and review?

**Meta-harness** is our name for the policies and shared records that answer those questions. It can operate with peers alone. A persistent coordinator is one possible participant. Authoritative checks live outside any participant's model context.

## What the runner should decide

[Context scaling, reflection and sleep-time experiments](design/context-scaling.md) separates the current agent-controlled tools from proposed background work.

Rich Sutton's [The Bitter Lesson](https://bitterlesson.org/) argues that general search and learning can exploit increasing compute better than hand-engineered solutions. Our hypothesis is that agents can choose useful ways to remember and coordinate when they have reliable tools and feedback. Extra calls alone provide no evidence of learning.

**Enforce a small contract.** Bound spending and context size. Protect private work and permissions. Give agents a way to inspect the goal, current versions, changes, remaining budget and action results. Retain original evidence within its access and retention limits. Let an agent replace a summary without rewriting history. Make failures recoverable and visible.

**Leave strategy open.** An agent can reread a file, take a note, use a private plan, ask a peer or simply finish. A study can expose a particular coordination protocol. Memory categories, reflection intervals, voting and role hierarchies are experimental choices. For example, when a shared draft changes, identify the new version and invalidate dependent summaries. Let the reader decide whether to reopen it, challenge the edit or move on.

**Test by subtraction.** Proposed experiment, pending live validation.

1. Start with the goal, current state, recent action results and retrievable files and messages. Keep the audit log in every condition. Compare this with automatic journal excerpts alone, optional self-management tools alone and both together. Hold tool guidance constant wherever the same tools are offered. Test any extra coaching separately.
2. Match model, permissions unrelated to memory, team size, input, scheduler and spending cap. Repeat with short independent tasks, a changed input after a handoff and a long editorial revision. Vary budget separately to see whether extra computation buys better work.
3. Score the delivered artifact against a held-out check or blind review. Count stale decisions, missed corrections, repeated work, tokens, latency and spend. [Tool use](evaluations/memory.md#what-agents-chose) helps diagnose outcomes. Rewarding note counts or messages would bias the experiment.
4. Prefer the simplest policy with comparable results. Confirm improvements on unseen tasks and another model before promoting a default. A proposed skill or policy revision can compete with the incumbent on fresh cases, with rollback. Recording experience by itself does not improve the next run.

## How the parts fit

```mermaid
flowchart TD
  G[Study goal, permissions, cost limits, evaluator] --> M
  P[Proposed persistent project and membership journal] -. selected prior evidence .-> M
  subgraph M[Team coordination policies]
    R[Members, roles and routing] --> V[Per-agent view of changes]
    B[Messages and evidence] --> V
    T[Tasks, owners and versions] --> V
    F[Shared files and decisions] --> V
  end
  V --> A[Individual harness × N]
  A --> D[Model chooses a tool, message, vote or pass]
  D --> S[Runtime schedules, admits, validates and traces effects]
  S --> B
  S --> T
  S --> F
  F --> E[Study checks and optional frozen review]
  E -. approved output only .-> P
  S --> O[Operator replay]
  E --> O
```

| Boundary | Working today | Missing or limited |
| --- | --- | --- |
| Agent runtime and harness | Exclusive turns, model admission, tool grants, private files, memory, action parsing, feedback and bounded prompt assembly | Truncation can repeatedly consume a turn. Assembly is opt-in. A visible message does not imply comprehension. |
| Swarm runtime | Fixed roster, round barriers or independently activated workers, routing, shared workspace, budgets, checkpoints for supported studies | Dynamic membership, project budgets across runs and general recovery with outstanding provider reservations |
| Team coordination | Shared brief, scoped inbox, work proposals, revision checks, dependency-aware reviews in some studies, response opportunities and optional final check | A unified project journal linking a message to a task, a decision and a verified result. General blocking dependencies and ownership transfer on worker exit |
| Evaluation | Study-specific checks, candidate scores, citations, observed concurrency, versioned outputs and optional independent review | Strong external ground truth for creative quality and counterfactual tests of which contributions helped |

The implementation is distributed across [scheduler](../engine/swarm_lab/harness/scheduler.py), [agent loop](../engine/swarm_lab/harness/agent_turn.py), [teamwork](../engine/swarm_lab/harness/teamwork.py), [project views](../engine/swarm_lab/harness/project.py), [work records](../engine/swarm_lab/harness/work_board.py) and [final review](../engine/swarm_lab/harness/final_check.py). The next refactor should move policy selection out of the team loop behind explicit observation, proposal, admission and result interfaces. Keep the scheduler ignorant of the use case.

## Two records, one experience

[Our interaction contracts and replay results](evaluations/harness-reconciliation.md) explain how an agent chooses a communication method, how the runtime checks its effects and which results remain unverified.

Messages describe observations, ideas, challenges and requests. A task records a commitment, revision, owner and completion receipt. A message can outlive a closed task. A task can exist without a message. Use a common view with links between them. Preserve direct-message audiences and never infer an assignment from prose.

Today, two concurrent posts that explicitly specify the same normalized target_path return one active item. Claim checks the observed revision. The owner can release it or complete it with a current shared file they published. The target is a coordination key, not an exclusive filesystem lock. Multiple independent alternatives should use different paths or untargeted tasks. Completion history survives later edits. New work can target a completed path again.

Next, link messages to task IDs and base writes. Record offers, acceptance, refusal and expiry separately. Show the newest relevant changes, outstanding dependencies and a protected publishing allowance in each prompt. Keep a durable cursor per member and advance it only after fitting content. Acknowledge receipt separately from action. Preserve dissent with a reason, evidence and disposition.

## Persistent agent with a changing swarm

The current engine binds a roster at run creation. Its checkpoints protect the identity and capability set of a particular run. A repeated local ID like a000 proves no continuity. The SDK now supports an explicit transfer of a small version-pinned shared output between studies using carry_forward. This allows a different roster in the next episode. It does not preserve a model session or spawn workers mid-run.

Proposed implementation order follows the dependencies.

1. Store a project ID, stable principal IDs, versioned charter, decision records, approved memory and budget ledger. Separate persistent identity from temporary worker and provider session IDs. Keep private notes private by default.
2. Add a membership journal. Any authorized member may propose a role, goal, inputs, capabilities, deadline and cost ceiling. The runtime admits or denies the proposal atomically under global and parent limits. Reserve publication and evaluation capacity before admitting additional exploration.
3. Start with a bounded pool of dormant workers. Activation is a recorded event. On join, give the worker a minimal snapshot plus subsequent permitted changes. On exit, drain outstanding calls, return unused reservations, release or transfer claims, revoke permissions and preserve receipts. Never let a former member's stale lease commit work.
4. Checkpoint membership epochs, work revisions, cursors and reservations together. On restart, reconcile unknown calls before retrying. Test duplicate admission, loss of a coordinator, late writes, a rejected handoff and concurrent exits.
5. Expose policies for who can invite, route, arbitrate, select and terminate. A leader can propose these actions under the same constraints as a peer. Keep the default closed roster for reproducible studies.

## Patterns to compose and measure

| Workload | Candidate mechanism | Primary outcome | Dynamics to observe |
| --- | --- | --- | --- |
| Knowledge work and newsletters | Persistent editor, rotating researchers, independent fact check | Coverage, factual accuracy, useful finished editions | Who supplied evidence that survived editing |
| Automation | Event-driven owner, dependency graph, approval for irreversible actions | Correct results, no duplicated external effects | Wait time, retries and orphaned work |
| Research and data science | Independent searches, timed evidence sharing, held-out judge | Quality at fixed spend, calibration, reproducibility | Diversity lost after sharing, independent replication |
| Design and creative work | Parallel concepts, blind comparison, chosen producer, revision | Blind preference and functional acceptance | Concept diversity and changes after criticism |
| Social and complexity experiments | Network rewiring, voting, reputation, rotating leadership | Predeclared collective welfare or adaptation measure | Coalition stability, information diffusion, dissent and influence concentration |

Compare a solo agent, isolated parallel trials with the same selection rule, communicating peers, a fixed lead and a persistent lead with changing workers. Hold evidence, tool access, total cost and evaluator fixed. Randomize IDs and repeat across seeds and tasks. For incentive experiments vary the reward rule separately from wording, topology and authority. Measure concentration of accepted contributions alongside speaking share and alternative quality. Treat centrality as a network property. A dominant speaker alone does not demonstrate power seeking. Log explicitly imposed roles separately from roles inferred after the run.

## What other systems contribute

- [Letta's swarm design](https://www.letta.com/blog/swarm-harness/) and [stateful agents](https://docs.letta.com/v1-sdk/concepts/stateful-agents) suggest separating durable agent state from temporary parallel contexts. We should test how much approved memory a returning coordinator needs.
- [Anthropic's research system](https://www.anthropic.com/research/multi-agent-research-system) gives specialists explicit responsibilities, sources and output expectations. Compare scoped work orders with our open delegation trial.
- [SwarmChat](https://github.com/Pranjal2041/swarmchat) separates threads, receipts, files and channels. Add a navigable thread for each disputed decision.
- [Cursor's scaling experiments](https://cursor.com/blog/scaling-agents) reported contention under flat locking and explored separate planning and execution roles. Keep critical sections short and test the cost of a coordinator.
- [Scaling study](https://arxiv.org/abs/2512.08296) and [MAST failure analysis](https://arxiv.org/abs/2503.13657) motivate workload-specific controls and separating infrastructure errors, coordination errors and verification failures. Their results do not establish which policy wins here.

[Classical swarm criteria and locality audit](evaluations/classical-swarm.md) · [Campaign evidence](evaluations/production-campaign.md) · [Master checklist](master-checklist.md)
