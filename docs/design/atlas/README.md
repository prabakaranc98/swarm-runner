# Swarm runner architecture

[Agent and swarm (PDF)](figure/swarm-schematic.pdf) · [SVG](figure/swarm-schematic.svg) · [PNG](figure/swarm-schematic.png) · [Swarm runtime only](figure/swarm-runtime.pdf)

![An agent in its environment, a swarm connected by shared state and three coordination patterns](figure/swarm-schematic.png)

The first row reproduces the original agent schematic. The second shows how the runtime schedules agents and mediates their access to messages, tasks and file versions. In the bottom row, A1–A3 are agents and T1–T4 are workflow stages. A stage can use either of the other patterns.

The [figure generator](figure/schematic.py) takes the original horizontal agent PDF and the Figtree variable font as inputs. The exported diagrams use vector outlines so they can be shared without installing the font.

## TikZ variant

[Coordination patterns (PDF)](figure/swarm.pdf) · [SVG](figure/swarm.svg) · [Core only](figure/core.pdf) · [TikZ source](figure/swarm.tex)

![Swarm runtime, an individual agent and three coordination patterns](figure/swarm.png)

**Figure 1. Swarm runtime and composable coordination patterns.** (a) A scheduler activates agents under a common budget. Each agent receives a filtered view of shared records. (b) Agent $A_i$ combines that view with private memory and tool feedback. (c) An orchestrator delegates work and integrates the workers’ responses. (d) Peers coordinate indirectly by reading and updating a shared blackboard. (e) A dependency graph determines stage readiness. After $T_1$, stages $T_2$ and $T_3$ are independent. Both must finish before $T_4$.

Circles represent agents. The rectangles in (e) represent stages, each of which can run a team using either coordination pattern. The [workflow executor](../../../engine/swarm_lab/workflow.py) currently runs stages sequentially in dependency order. Agents within a stage can run concurrently.

[Earlier illustrated guide (PDF)](swarm-harness.pdf)

## Target design

[Share one page (PDF)](target-design.pdf) · [Editable SVG](target-design.svg) · [High-resolution PNG](target-design.png)

![Proposed architecture for a general-purpose swarm runner](target-design.svg)

**Design goal.** A person defines the problem, the limits and what would count as success. Agents can explore independently, share evidence, dispute a result and revise it. The runtime should make those actions safe to run and easy to inspect. For a research study the deliverable might be a reproducible observation of disagreement rather than a consensus.

**Example.** A researcher updates a supplier quote. The project history links it to an open order and identifies who used the older quote. The writer can reconsider the order. A checker tests the exact revision. If the budget ends first, the operator can see which claim remains unresolved.

**Still proposed.** The unified project history, general dependency wake-ups, live changes to membership and free composition of patterns within a single run need further work. See the [capability boundaries](../../meta-harness.md) and [20 patterns to test](../exploration/README.md).

## Inside the teamwork runner

These diagrams follow local `main` at `edbda5e`. Each SVG has editable labels. The 2880 × 2000 PNGs are suitable for slides. The recorded example comes from an earlier run.

| View | What to follow | Files |
| --- | --- | --- |
| System design | Entry points, scheduling, private agents, shared records and verification | [SVG](05-swarm.svg) · [PNG](05-swarm.png) |
| One activation | Context fitting, budget admission, validation, effects and feedback | [SVG](06-agent.svg) · [PNG](06-agent.png) |
| One real failure | How a cheaper order appeared in private results and never reached the shared file | [SVG](07-trace.svg) · [PNG](07-trace.png) · [Evidence](../../evaluations/teamwork.md) |

![How the team works together](05-swarm.svg)

The [SDK](../../../engine/swarm_lab/sdk.py) and service use the [run manager](../../../engine/swarm_lab/harness/manager.py). For teamwork studies, the [teamwork engine](../../../engine/swarm_lab/harness/teamwork.py) applies the study rules, and the [swarm harness](../../../engine/swarm_lab/harness/swarm_harness.py) assembles the participants. The [round scheduler](../../../engine/swarm_lab/harness/scheduler.py) waits for eligible workers to finish each round. In supported studies, the [independent scheduler](../../../engine/swarm_lab/harness/study_scheduler.py) tracks turns in SQLite and can wake agents on work board revisions. Both paths cap concurrent work. No leader model is required. The roster is fixed for the run.

Each member can access **all three kinds of shared records** subject to grants and routing. The [message board](../../../engine/swarm_lab/harness/collaboration.py) records communication, the [work board](../../../engine/swarm_lab/harness/work_board.py) tracks commitments and the [workspace](../../../engine/swarm_lab/harness/workspace.py) stores versions. Claiming a task does not lock the file. A sent update may arrive while a recipient is already deciding.

![Inside one agent activation](06-agent.svg)

An [agent harness](../../../engine/swarm_lab/harness/agent_harness.py) isolates a member’s state. The [turn loop](../../../engine/swarm_lab/harness/agent_turn.py) may make several calls within an activation. A model can choose its own plan, use permitted tools, contact others or pass. A later prompt can include a filtered view of new evidence. Neither receipt nor inclusion proves that a model acted on it.

![The calculation that stayed private](07-trace.svg)

Read the lanes together. The upper lane records what was shared. The lower lane follows a single writer’s observations. A new version requires an explicit write. The [team audit](../../../engine/swarm_lab/harness/team_audit.py) checks observable links through the traces.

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

A lead can call a programmatic workflow. That workflow can launch a peer team. A peer team can negotiate a temporary lead. These are different combinations of the same choices. Treat decision authority and data visibility as separate experimental variables.

## Recommended experiment

Use the same underlying problem, evidence and evaluator with three matched conditions. Keep the combined model allowance and deadline equal. Randomize identities across repeats.

1. Fixed lead allocates work and selects the result.
2. Peers receive only neighbor observations, choose responsibilities and negotiate an answer. First enforce locality across all observation channels. A team-wide board is a separate control.
3. A controller admits new workers only as dependencies appear. Start with an existing bounded pool. Compare against the same peak capacity with fixed membership before adding recursive creation.

Use an isolated individual or parallel baseline where practical. Record task quality, total cost, time to a verified result, contribution diversity, orphaned work and recovery after a worker leaves. Inspect decisions against what was actually in the previous prompt. A message delivered later cannot explain an earlier choice.

## Evidence and precedents

- [Dorigo and Birattari on swarm intelligence](https://www.scholarpedia.org/article/Swarm_intelligence) describe the classical focus on decentralized decisions, local interactions and self-organization.
- [Anthropic's research system](https://www.anthropic.com/research/multi-agent-research-system) gives a lead responsibility for decomposition and integration.
- [Letta swarm harnesses](https://www.letta.com/blog/swarm-harness/) explore concurrent workers with separate contexts and shared memory.
- [LangGraph dynamic workers](https://docs.langchain.com/oss/python/langgraph/workflows-agents) illustrate programmatic dispatch with task-specific input and shared results. General recursive membership is our own design proposal.
- The ring run used 36 agents with nine assigned committed roles. Its agent positions are recorded parser labels. The library run used five agents with open roles and an explicit board requirement. Their outcomes are descriptive and the tasks are different. They do not establish a superior architecture.
