# Swarm runner architecture

[Current runtime](01-runtime.svg) · [Three patterns](02-patterns.svg) · [Observed behavior](03-evidence.svg) · [Proposed lifecycle](04-lifecycle.svg)

Each figure is available in an editable SVG and a 2400 × 1500 PNG. The first two figures describe the implementation and pattern choices. The third uses saved model runs. The fourth is a proposal.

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
