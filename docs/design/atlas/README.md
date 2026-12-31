# Swarm runner architecture

[Combined PNG](figure/swarm-design.png) · [Three-page guide (PDF)](figure/swarm-design.pdf) · [Bottom-up schematic (PDF)](figure/swarm-schematic.pdf) · [SVG](figure/swarm-schematic.svg) · [PNG](figure/swarm-schematic.png) · [Core layers](figure/swarm-runtime.pdf) · [Harness contract](figure/harness-contract.pdf) · [Peer network](figure/peer-interactions.pdf)

![Bottom-up composition of agent execution, individual agents, swarm services and coordination patterns](figure/swarm-schematic.png)

**Read from the bottom up.** Vertical arrows show how capabilities compose. The bottom row shows execution order. A running agent is a model and harness with an identity and private state, executing on a runtime. Multiple agents can share a model service and process. Each retains its own context, history and permissions.

## Execution and policy

A **runtime** carries out operations, enforces resource limits and records what happened. A **harness** shapes what an agent can observe and do. The distinction applies at both scales.

| Scope | Runtime | Harness |
| --- | --- | --- |
| One agent | The [turn loop and ports](../../../engine/swarm_lab/harness/agent_turn.py) call the provider, execute permitted actions and return feedback. | [AgentHarness](../../../engine/swarm_lab/harness/agent_harness.py) binds context, permissions, memory and skills to an identity. The model proposes actions. |
| One swarm | The [swarm engine](../../../engine/swarm_lab/harness/teamwork.py) and [round](../../../engine/swarm_lab/harness/scheduler.py) or [independent scheduler](../../../engine/swarm_lab/harness/study_scheduler.py) run the roster, bound concurrency and account for shared budgets. | [SwarmHarness](../../../engine/swarm_lab/harness/swarm_harness.py), study rules and [routing](../../../engine/swarm_lab/harness/collaboration.py) determine the shared brief, access, communication and handoffs. |

**The swarm** consists of agents interacting under a common objective. Scheduling several isolated workers provides concurrency. A coordination mechanism lets one worker’s action change another’s next choice. A lead is optional. A swarm can also coordinate through local exchanges without every member reading a global board.

These are logical boundaries. The current turn loop also assembles prompts. The swarm engine hosts a fixed roster and implements some coordination rules. The two runtime roles can share a process. No separate supervisory model is required.

## Who can see what?

[Coordination audit and scheduler options](coordination-validation.md) · [Visibility research](coordination-research.md) · [LangGraph and Agno integration checks](interop-research.md)

Choose the audience of a message separately from the visibility of the work it refers to. For example, A can ask B alone to review a shared draft. C can still read the draft if C has access. Alternatively, A can hand B a copy of a private draft and publish only the final result.

| Mechanism | What crosses the boundary |
| --- | --- |
| Direct message or handoff | One reachable peer receives a message. A file handoff also copies the selected version into the recipient’s private [workspace](../../../engine/swarm_lab/harness/workspace.py). The sender keeps its copy, memory and control. Task ownership changes separately. |
| Broadcast | The [routing policy](../../../engine/swarm_lab/harness/collaboration.py) delivers a message to the selected audience. That can be the sender’s neighbors or all other agents. |
| Shared records | Agents with access can revisit a common record. A message board holds discussion, a [task board](../../../engine/swarm_lab/harness/work_board.py) tracks ownership and progress, and shared files hold versioned work. |
| Dependency workflow | An edge sets a prerequisite. A [stage](../../../engine/swarm_lab/workflow.py) receives only the inputs selected from successful parents, such as a brief, documents or starting weights. |

The host keeps run state for scheduling, budgets and auditing. An entry in the run log does not automatically become context for other agents. The current implementation can use one message service for both broadcasts and addressed messages. It maintains separate inboxes even with a broadcast board. Direct routing alone cannot enforce isolation if the same information is also published to a shared workspace.

## What Swarm Runner supports

![Swarm Runner configuration and execution controls](figure/harness-contract.png)

**Swarm harness.** A study sets a shared objective. The SDK accepts shared guidance (<code>shared_brief</code>), individual goals (<code>agent_goals</code>) and persona instructions (<code>agent_behavior</code>). Personas guide model behavior. Tool grants and routing rules constrain what an agent can actually do. Coordination patterns are composed through study settings, guidance, tools, topology and workflow stages.

**Swarm execution.** Scheduling limits simultaneous work and prevents overlapping turns for a single agent. Separate workspaces keep private files and memory scoped to each agent. Token and estimated spending caps apply across the swarm. Estimates can differ from provider billing.

### Restricted configuration example

**The host owns the execution contract.** The operator installs and versions the engine, trusted tools, routing policies and evaluators. Experiment authors submit data. The host validates that data against an explicit schema and the operator’s limits, then resolves it to a plan. The runtime checks each operation again at execution time. A requested setting can narrow the host’s grant. It cannot expand it.

**Example.** An author can ask an agent to independently check dates, reduce the number of recalled notes, or remove file writing from its tools. The same input cannot install a Python callback or raise the cost ceiling. A text instruction about permissions conveys intent. Actual enforcement belongs at the execution boundary.

The [offline profile example](../../../examples/harness_profile.py) implements the configuration step on the existing SDK. It accepts per-agent guidance and tool subsets, swarm coordination guidance and a bounded memory window. Run it from the repository root with the following command.

~~~sh
PYTHONPATH=engine engine/.venv/bin/python examples/harness_profile.py
~~~

The [SDK tests](../../../engine/tests/test_sdk.py) cover omitted settings, explicit empty grants, invalid agent IDs, attempts to add tools and forbidden runtime overrides. The broader SDK supports additional configuration. The restricted profile exposes only the settings listed above.

**Current limit.** This profile is an example entry point. The full [Python SDK](../../../engine/swarm_lab/sdk.py) accepts trusted in-process code, including tool implementations and graders. A person who can edit the host or run arbitrary Python in that process can bypass the example. A hosted product needs a separate operator-controlled service that accepts only the author profile and returns only authorized outputs. It should record the runtime version, resolved profile, effective grants and limits for replay.

## Four composable patterns

An orchestrator delegates and integrates. A blackboard lets peers coordinate through shared records. A dependency graph defines when work is ready. Open peer communication lets agents choose whom to approach within the allowed network. These choices can coexist. For example, a stage may host peers who use both direct messages and a task board. The [workflow executor](../../../engine/swarm_lab/workflow.py) runs stages in dependency order, sequentially. Agent turns inside a stage can overlap.

## Observed peer network

[PDF](figure/peer-interactions.pdf) · [SVG](figure/peer-interactions.svg) · [Anonymous routes](figure/peer-counts.json)

![Cumulative counts after three, seven and eleven direct messages in a five-agent swarm](figure/peer-interactions.png)

Only the peer network uses measured traffic. The [independent study](../../../examples/coordination_recheck.py) with seed 74 used five Claude Sonnet 5.6 agents with no assigned leader and equal grants. The archive is <code>coordination-recheck/independent-74</code>. Labels A1–A5 correspond to a000–a004. Snapshots follow event sequence because agents have independent clocks.

Each edge sums unique, single-recipient message IDs between two agents in both directions. Line width scales linearly with the count. Five broadcasts are excluded. A2 received eight direct messages and sent two. The A2–A3 link includes two messages each way. Placement is fixed for readability. Message volume alone establishes neither leadership nor influence. The observed connections represent choices inside a shared board topology. The runtime still mediated delivery.

**What reached a prompt?** The [route extractor](figure/peer_counts.py) matches message IDs and recipients to [prompt receipts](../../../engine/swarm_lab/harness/agent_turn.py), counting each pair once across rereads. It reads metadata only. A receipt establishes prompt inclusion. Understanding, acceptance and use require further evidence.

| Traffic | Messages sent | Intended deliveries | Appeared in a prompt | Recipient had no later prompt |
| --- | ---: | ---: | ---: | ---: |
| Direct | 11 | 11 | 9 | 2 |
| Broadcast to four peers | 5 | 20 | 9 | 11 |

All 13 missing receipts occurred after the respective recipient’s final prompt. This run had no explicit handoff actions. For a critical handoff, check whether the recipient gets a subsequent turn and acknowledges the transferred version before treating the work as accepted.

The [diagram generator](figure/schematic.py) uses the checked-in routes and a Figtree variable font to produce portable outlined lettering. The original standalone agent PDF remains unchanged.

## Design references

[LangChain distinguishes runtime services from harness capabilities](https://docs.langchain.com/oss/python/concepts/products). [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview) illustrates a harness using an underlying runtime. [AutoGen’s runtime architecture](https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/core-concepts/architecture.html) assigns identity, lifecycle and communication to the host. [OpenAI’s multi-agent patterns](https://openai.github.io/openai-agents-python/agents/#multi-agent-system-design-patterns) distinguish central delegation from passing control between peers. Our direct messages can exchange evidence without transferring control.

## TikZ variant

[Coordination patterns (PDF)](figure/swarm.pdf) · [SVG](figure/swarm.svg) · [Core only](figure/core.pdf) · [TikZ source](figure/swarm.tex)

![Swarm runtime, an individual agent and three coordination patterns](figure/swarm.png)

**Figure 1. Swarm runtime and composable coordination patterns.** (a) A scheduler activates agents under a common budget. Each agent receives a filtered view of shared records. (b) Agent $A_i$ combines that view with private memory and tool feedback. (c) An orchestrator delegates work and integrates the workers’ responses. (d) Peers coordinate indirectly by reading and updating a shared blackboard. (e) A dependency graph determines stage readiness. After $T_1$, stages $T_2$ and $T_3$ are independent. Both must finish before $T_4$.

Circles represent agents. The rectangles in (e) represent stages, each of which can run a swarm using either coordination pattern. The [workflow executor](../../../engine/swarm_lab/workflow.py) currently runs stages sequentially in dependency order. Agents within a stage can run concurrently.

[Earlier illustrated guide (PDF)](swarm-harness.pdf)

## Target design

[Share one page (PDF)](target-design.pdf) · [Editable SVG](target-design.svg) · [High-resolution PNG](target-design.png)

![Proposed architecture for a general-purpose swarm runner](target-design.svg)

**Design goal.** A person defines the problem, the limits and what would count as success. Agents can explore independently, share evidence, dispute a result and revise it. The runtime should make those actions safe to run and easy to inspect. For a research study the deliverable might be a reproducible observation of disagreement rather than a consensus.

**Example.** A researcher updates a supplier quote. The project history links it to an open order and identifies who used the older quote. The writer can reconsider the order. A checker tests the exact revision. If the budget ends first, the operator can see which claim remains unresolved.

**Still proposed.** The unified project history, general dependency wake-ups, live changes to membership and free composition of patterns within a single run need further work. See the [capability boundaries](../../meta-harness.md) and [20 patterns to test](../exploration/README.md).

## Inside the swarm runner

These diagrams follow local `main` at `edbda5e`. Each SVG has editable labels. The 2880 × 2000 PNGs are suitable for slides. The recorded example comes from an earlier run.

| View | What to follow | Files |
| --- | --- | --- |
| System design | Entry points, scheduling, private agents, shared records and verification | [SVG](05-swarm.svg) · [PNG](05-swarm.png) |
| One activation | Context fitting, budget admission, validation, effects and feedback | [SVG](06-agent.svg) · [PNG](06-agent.png) |
| One real failure | How a cheaper order appeared in private results and never reached the shared file | [SVG](07-trace.svg) · [PNG](07-trace.png) · [Evidence](../../evaluations/teamwork.md) |

![How the swarm works together](05-swarm.svg)

The [SDK](../../../engine/swarm_lab/sdk.py) and service use the [run manager](../../../engine/swarm_lab/harness/manager.py). For collaborative studies, the [swarm engine](../../../engine/swarm_lab/harness/teamwork.py) applies the study rules, and the [swarm harness](../../../engine/swarm_lab/harness/swarm_harness.py) assembles the participants. The [round scheduler](../../../engine/swarm_lab/harness/scheduler.py) waits for eligible workers to finish each round. In supported studies, the [independent scheduler](../../../engine/swarm_lab/harness/study_scheduler.py) tracks turns in SQLite and can wake agents on work board revisions. Both paths cap concurrent work. No leader model is required. The roster is fixed for the run.

Each member can access **all three kinds of shared records** subject to grants and routing. The [message board](../../../engine/swarm_lab/harness/collaboration.py) records communication, the [work board](../../../engine/swarm_lab/harness/work_board.py) tracks commitments and the [workspace](../../../engine/swarm_lab/harness/workspace.py) stores versions. Claiming a task does not lock the file. A sent update may arrive while a recipient is already deciding.

![Inside one agent activation](06-agent.svg)

An [agent harness](../../../engine/swarm_lab/harness/agent_harness.py) isolates a member’s state. The [turn loop](../../../engine/swarm_lab/harness/agent_turn.py) may make several calls within an activation. A model can choose its own plan, use permitted tools, contact others or pass. A later prompt can include a filtered view of new evidence. Neither receipt nor inclusion proves that a model acted on it.

![The calculation that stayed private](07-trace.svg)

Read the lanes together. The upper lane records what was shared. The lower lane follows a single writer’s observations. A new version requires an explicit write. The [swarm audit](../../../engine/swarm_lab/harness/team_audit.py) checks observable links through the traces.

## Earlier figures and proposed extensions

[Current runtime](01-runtime.svg) · [Three patterns](02-patterns.svg) · [Observed behavior](03-evidence.svg) · [Proposed lifecycle](04-lifecycle.svg)

Figures 01–04 are also available as 2400 × 1500 PNGs. The first two figures describe the implementation and pattern choices. The third uses saved model runs. The fourth is a proposal.

## Architecture choices

The individual harness gives each worker a model, private state, permitted actions and observations. The swarm harness connects agents. Its coordination policies can be set by a study, a controller program, a lead agent or the participants. This higher-level policy is what we call the meta-harness. It can run without a lead model.

| Design question | Options | Current constraint |
| --- | --- | --- |
| Who decides what to do? | Assigned lead, peer claims, vote, evaluator selection | Studies define available mechanisms. A final writer can be designated. |
| What can each agent see? | Neighbors, all members, topic or task, local environmental signals | Direct routing supports sparse graphs. The shared workspace and board can still expose global activity. |
| When can a worker act? | Synchronized rounds, independent activations, events and dependencies | Scheduling supports both rounds and independent turns. A general workflow compiler is open work. |
| How long does each member exist? | Single turn, run, persistent project, temporary child | The live roster is fixed at start. Evidence can transfer between runs. |
| How does work meet? | Artifact revision, merge, selection, consensus, independent review | The study supplies the test of success. Review can be diagnostic. |

A lead can call a programmatic workflow. That workflow can launch a peer swarm. A peer swarm can negotiate a temporary lead. These are different combinations of the same choices. Treat decision authority and data visibility as separate experimental variables.

## Recommended experiment

Use the same underlying problem, evidence and evaluator with three matched conditions. Keep the combined model allowance and deadline equal. Randomize identities across repeats.

1. Fixed lead allocates work and selects the result.
2. Peers receive only neighbor observations, choose responsibilities and negotiate an answer. First enforce locality across all observation channels. A swarm-wide board is a separate control.
3. A controller admits new workers only as dependencies appear. Start with an existing bounded pool. Compare against the same peak capacity with fixed membership before adding recursive creation.

Use an isolated individual or parallel baseline where practical. Record task quality, total cost, time to a verified result, contribution diversity, orphaned work and recovery after a worker leaves. Inspect decisions against what was actually in the previous prompt. A message delivered later cannot explain an earlier choice.

## Evidence and precedents

- [Dorigo and Birattari on swarm intelligence](https://www.scholarpedia.org/article/Swarm_intelligence) describe the classical focus on decentralized decisions, local interactions and self-organization.
- [Anthropic's research system](https://www.anthropic.com/research/multi-agent-research-system) gives a lead responsibility for decomposition and integration.
- [Letta swarm harnesses](https://www.letta.com/blog/swarm-harness/) explore concurrent workers with separate contexts and shared memory.
- [LangGraph dynamic workers](https://docs.langchain.com/oss/python/langgraph/workflows-agents) illustrate programmatic dispatch with task-specific input and shared results. General recursive membership is our own design proposal.
- The ring run used 36 agents with nine assigned committed roles. Its agent positions are recorded parser labels. The library run used five agents with open roles and an explicit board requirement. Their outcomes are descriptive and the tasks are different. They do not establish a superior architecture.
