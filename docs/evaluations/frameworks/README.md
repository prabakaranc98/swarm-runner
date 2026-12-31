# Four frameworks, one team protocol

**31 December 2026 · Swarm Runner engine ef800ea · private alpha**

[Inspect the teams and their timelines](teams.html) · [Scored calls and team outcomes](scores.json) · [Limit replay](replay.json) · [Reproduce the study](../../../examples/team_compare/README.md)

**Keep Swarm Runner as the baseline.** It delivered all 12 original team answers correctly. The clearest failures crossed framework boundaries. An insufficient response allowance removed every draft and review on the harder lead task. Public priority also made unanimous ballots a poor measure of influence. These results give us no basis for ranking the four libraries or replacing the scheduler.

## Matched comparison

Five Sonnet 5.6 agents received separate private evidence. Each agent sent its facts to a common board. A new wave saw only the completed earlier waves, the task, and its own shard. Every submission, proposed solution, review and ballot was generated live. The study prescribed the interaction pattern and scored the outputs in code.

| Framework | Assignment | Grants | Transfers | Exact | Calls | Mean team time | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Swarm Runner | 4/4 | 4/4 | 4/4 | 12/12 | 156 | 14.30 s | 0.914 |
| LangChain | 4/4 | 4/4 | 4/4 | 12/12 | 156 | 14.51 s | 0.920 |
| CAMEL-AI | 4/4 | 4/4 | 4/4 | 12/12 | 156 | 13.94 s | 0.908 |
| Agno | 4/4 | 4/4 | 3/4 | 11/12 | 156 | 14.50 s | 0.905 |

The original matrix crossed three tasks, two patterns, two trials and four frameworks. Each trial reused the same problem instance with fresh calls. Framework order was shuffled. Two teams ran concurrently in the first block and four in the second. Time sums the team's wave durations including provider latency. Network noise, host contention and sampling limit any speed comparison. There was no solo control, so this study cannot establish a gain from adding agents.

| Task | What each agent knew | Independent check | Simple comparison |
|---|---|---|---|
| Crew assignment | One crew's travel times | Enumerate 120 assignments. Minimize worst time, then total. Optimum 7 and 27 minutes. | Greedy crew order gives 13 and 35. |
| District grants | One district's benefits | Check all 56 triples for budget and conflicts. Maximize weakest district, then total. Optimum 9 and 54. | Maximizing the total alone gives 5 and 67. |
| Stock transfers | Four out-of-order records | Deduplicate, order 18 transfers and reject overdrafts. Final stock [9, 18, 0, 8]. Reject IDs 4 and 15. | Replaying duplicates gets stock right but counts four rejects. |

All 56 teams including the follow-up reached five overlapping model requests. All 280 evidence posts carried their shard's numeric sequence in order. This check measures transmission. It cannot establish comprehension. Replay reconstructed each subsequent prompt and matched its digest against the recorded dispatch.

### Where the team lost an answer

In `reconciliation-lead-1-agno`, the lead drafted the correct inventory result. Four reviewers confirmed it. The raw provider reply for the final contained the same answer and an extra closing brace, so the strict submission failed. A CAMEL-AI reviewer had the same malformed ending. The other reviewers and the final remained usable there. The difference was **where the failure occurred**. The experiment allows one reply per activation. The production agent loop has a separate bounded invalid-reply recovery path.

### Why agreement needs a control

| Original decision rule | Exact teams | Exact accepted candidates | Calls | Estimated USD |
|---|---:|---:|---:|---:|
| Five proposals and five ballots after evidence | 24/24 | 118/120 | 360 | 2.12454 |
| Lead draft, four reviews and final after evidence | 23/24 | 118/119 | 264 | 1.523436 |

Each vote selected an author. A quorum required three valid ballots. All 120 ballots selected the first author in the public tie order, even though no tally required a tie break. In 21 of 24 teams all proposals were equivalent. That makes the identity of the selected author especially weak evidence of leadership. Repeated inputs and visible priority confound any estimate of independent agreement.

## Harder grants repeat

After seeing the high original scores, we changed the instance to five projects from fourteen with four pair conflicts. Seed 42 was selected before live dispatch because total-only selection falls short of the fairness objective. Exhaustive scoring finds 1,146 feasible portfolios among 2,002. The unique optimum [2, 4, 8, 10, 11] yields 42 in the weakest district and 239 total. The total-only baseline yields 38 and 242. One additional team ran per framework and pattern. Keep these exploratory outcomes separate.

| Framework | Lead and review | Vote | Proposals accepted | Optimal proposals |
|---|---|---|---:|---:|
| Swarm Runner | No final | Exact | 3/5 | 1 |
| LangChain | No final | Exact | 2/5 | 2 |
| CAMEL-AI | No final | No proposals | 0/5 | 0 |
| Agno | No final | Exact | 3/5 | 1 |

- **Swarm Runner** received two infeasible proposals and one optimal one. The other two hit the output limit. All five agents picked the optimal proposal. The ballots cited the forbidden pairs in the alternatives.
- **CAMEL-AI** lost every proposal to truncation. Five subsequent ballot calls cost $0.04557 with no eligible author to select. The fixed experiment protocol scheduled these calls. The production scheduler did not make that decision.
- **All four lead teams** lost their drafts, 16 reviews and four finals to the 1,536-token limit. Reviewers saw no accepted draft. There were 37 limit stops across the eight teams. Of these, 27 yielded no visible text.

For a separate diagnostic, we replayed just the four final prompts directly through the provider at an 8,192-token ceiling. All four returned the optimum, using 1,628 to 2,870 output tokens. The prompts still had no draft or review to draw on. Fresh sampling and a direct API path limit causal claims. This demonstrates feasibility with more output room. It leaves open how a whole team would perform with a larger or adaptive allowance.

## What the comparison exercises

| Path | Execution under test | Left outside this study |
|---|---|---|
| Swarm Runner | AgentScheduler, LocalAgentWorker, AgentHarness.run_turn and a submission port | Persistent sessions, full tool registry, UI and recovery loop |
| [LangChain](https://docs.langchain.com/oss/python/langchain/multi-agent/custom-workflow) | create_agent with ChatAnthropic inside RunnableParallel | Autonomous routing and persistent graph state |
| [CAMEL-AI](https://docs.camel-ai.org/key_modules/agents) | ChatAgent.astep joined by asyncio.gather | Workforce coordination |
| [Agno](https://docs.agno.com/reference/workflows/parallel-steps) | Agent.arun inside Parallel workflow steps | Autonomous Team delegation |

The common protocol is the coordinator. No framework could inject a different system prompt, use external tools, see private history from earlier turns, or retry a decision. The adapter verifies the outgoing user message, model and cap. This isolates execution and turn delivery. It does not compare native autonomous teams, long-running memory, emergent roles, tool use, crash recovery or horizontal scaling. All later prompts depend on the team's own posts. The open question is how the native coordination policies handle equivalent evidence and constraints.

## Cost and audit

| Block | Sonnet calls | Estimated USD |
|---|---:|---:|
| Separate 384-token pilot | 60 | 0.244240 |
| Original matrix | 624 | 3.647976 |
| Harder repeat | 104 | 0.958156 |
| Direct limit replay | 4 | 0.090840 |
| Total | 792 | 4.941212 |

The pilot delivered 20 evidence messages, then hit the cap on all 20 proposals and 20 ballots. It was excluded before the matched study. Estimates use recorded uncached usage and the lab's $2 per million input and $10 per million output rates. Actual invoices can differ. All starts settled. Private raw traces remain in the ignored local archive. The HTML and JSON contain only timings, grades, approved structured fields and version information.

## Review and next changes

The independent review found failures in Unicode line handling, ordered versus unordered answers, resuming after code changes, and incomplete paid waves. The current harness checks these boundaries. It archives verified base results before extension, restores the task registry afterward and separates the two matrices. The next release still needs the following work.

1. **Reserve room to finish.** Compare a fixed allowance to one bounded, budget-admitted retry on explicit truncation or rejected syntax. Require a definitive no-effect receipt. Keep the original failure and charge every attempt. Test the same budget with equal team sizes and new inputs.
2. **Make dependencies explicit.** A ballot needs eligible candidates. A review needs a version to review. Allow a study to declare these requirements and expose a blocked state. Leave agents free to revise or propose alternatives. Measure calls spent with no possible valid action.
3. **Separate consensus from attribution.** Blind author identity, shuffle display order per voter and reveal tie priority only after voting. Measure feasible diversity, optimal candidate retention, disagreement and cost independently.
4. **Test native teams next.** Compare autonomous delegation, shared work and recovery on unseen instances with a solo baseline, equal dollar limits and repeated trials. Require final artifacts, traceable receipt of evidence, no duplicate effects and a reason for every stop before broadening release.
