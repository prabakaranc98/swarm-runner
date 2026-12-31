# How a swarm explores, exchanges evidence and selects a result

[Pattern map](pattern-map.svg) · [Results](exploration-results.svg) · [Local dashboard](http://127.0.0.1:4317/campaigns#exploration)

## Compose mechanisms by phase

A run can move from parallel search to a peer challenge, then use a fixed evaluator and finish with a single writer. The message graph, decision authority, memory policy, participant lifetime and stop test can change independently in the design. In the current runner many of those choices are fixed within a study. A workflow can chain studies with different choices.

| Pattern to test | How participants work | Mechanism available today | Strong comparison |
| --- | --- | --- | --- |
| Parallel candidate search | Each member submits a candidate to a common test | Scheduling and Auto MPG have author-verified submissions | Same budget for one agent and a team |
| Specialist coverage | Give agents different questions or evidence | Agent goals and scoped context documents | Same goals for everyone, with the same input access |
| Shared blackboard | Claim work and leave evidence for peers | Tasks, messages, versioned files and explicit target paths | With and without task tools |
| Neighbor diffusion | Information crosses one edge per social round | Ring or reshuffled pairs in social studies | Global board with the same incentives |
| Competitive selection | Keep the best validated proposal | Study evaluator with separate held-out results | Blindly select one candidate under the same spend |
| Peer critique and revision | A reviewer can challenge a specific version | Tracked change requests, response rounds, optional frozen review | Single draft with the same total allocation |
| Human-defined integration | One designated writer reconciles evidence | Named writer or per-file ownership for compatible studies | Peers negotiate ownership |
| Vote after discussion | Test a common decision rule | Existing voting study | Validation ranking on a shared task needs an adapter |
| Successive generations | A later group starts from an earlier result | SDK workflow and scoped carry-forward | Fresh group with no inherited evidence |
| Competing hypotheses | Assign rival explanations and request falsifiers | Possible through briefs and goals. Falsification is not enforced | Blind initial hypotheses followed by common evidence |
| Independent replication | Test the same claim with independent methods | Can request different methods and compare submitted reasons | Seal results until replications are submitted |
| Adversarial review | Seek a counterexample before accepting a proposal | Reviewer role instructions | Same reviewer with a neutral brief |
| Delayed disclosure | Commit first, reveal together, revise once | Needs a reveal barrier across messages, tasks and files | Immediate disclosure versus permanent isolation |
| Branch and prune | Expand alternatives, stop weak branches and backtrack | Needs a reusable branch state and admission rule | Fixed-width parallel search |
| Quality-diversity archive | Retain a strong candidate per behavior class | Family counts are available. A persistent archive is proposed | Single winner with the same number of trials |
| Auction or contract net | Agents bid for tasks based on cost and capability | Requires bids, allocation, expiry and reassignment | First valid claim |
| Temporary leadership | Agents elect an integrator, replace it if blocked | Requires explicit authority transfer and expiry | Fixed lead |
| Recursive teams | Admit subteams as dependencies appear | Proposed bounded membership lifecycle | Preallocated pool with identical peak capacity |
| Island exchange | Independent groups exchange a few candidates at intervals | Requires subgroup visibility and timed migration | Full disclosure at every step |
| Event-driven recovery | Reactivate only members affected by changes | Independent waits and activation primitives exist. General dependency propagation needs work | Scheduled rounds at the same deadline |

A briefing can ask an agent to behave a certain way. Only runtime constraints establish a controlled condition. In particular, disabling trial sharing leaves other communication channels available. A ring in a tool-using team still permits some global workspace observations.

## Live evidence from four earlier runs

Each comparison used five Sonnet 5.6 agents and two work rounds. The within-task switch was disclosure of successful measurements before submission. The later replay did not send any new model calls.

| Study | Early sharing | Tests | Different settings | Families | Distinct final settings / submissions | Held-out score ↓ |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Scheduling | Off | 86 | 20 | 17 | 1 / 5 | 1325.75 |
| Scheduling | On | 63 | 17 | 14 | 1 / 5 | 1325.75 |
| Auto MPG | Off | 20 | 17 | 11 | 5 / 5 | 5.36602 |
| Auto MPG | On | 23 | 17 | 8 | 2 / 4 | 5.63634 |

- In scheduling with sharing off, 13 of the first round's 43 measurements were new settings. The second round added seven settings in 43 measurements. All five agents submitted the same weights. Agreement on a policy does not establish why it was chosen.
- In Auto MPG with sharing on, a003 first measured the model later selected from a000's submission. The submitted explanation credits a003 and compares alternative interval widths. This supports an explicit reuse claim. It does not establish that early sharing improved performance.
- In the other Auto MPG run, a002 reported checking its submission with a personal script. We found no matching study-tool measurement before publication. Private scripts can produce legitimate work outside the measurement counter.
- The smaller newsletter team's first round recorded 12 peer file reads, seven writes and three review requests for changes. The fourth round had two reads, one write and one approval. These are events, not a final acceptance calculation. A change can invalidate a review.

## Interpretation and evaluation

First means earliest successful measurement recorded in trace sequence. Concurrent arrival order does not establish who thought of an idea first. Every repeat is classified once. A peer repeat is the actor's first test of a setting already measured by another member. Later tests by that actor are own repeats. Replication can be useful.

Families are study-defined. Scheduling reduces integer pairs by their positive greatest common divisor, preserving sign and order. Prediction groups by sorted feature sets, ignoring regularization and interval radius. These are proxies for breadth. Neither measures conceptual diversity across all tasks. The dashboard exposes submitted explanations from indexed shared files and aggregate activity. It does not export private journals or infer hidden reasoning.

For knowledge work, define a coverage grid before the run, such as source organization × event month × subject. Ask for verifiable claim, source, date, conflicting evidence and decision. Map a proposal to the evidence included in a specific published version. Score unique supported claims, missed categories, source independence, corrections retained and unsupported claims. For design, blind the concepts before selection and compare usability and distinct approaches. For social studies, log assigned roles, participation, dissent, changes after earlier exposure and recovery from removal of an active participant. Do not assign persuasion from timing alone.

## Reproduce and extend

From the repository root with the current checkout installed or on the Python path, run the following offline commands.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/pattern_matrix.py --json out/pattern-matrix.json
PYTHONPATH=engine engine/.venv/bin/python examples/campaign_audit.py >out/exploration.json
```

The matrix crosses two tasks, three populations (5, 6, 7), two message graphs, two goal assignments, two retention policies and two early sharing policies. The SDK accepts 72 configurations. It rejects 24 that request early global trial sharing with ring routing. Preview validates configuration only. The second command needs the local campaign index and trace databases. Use the current source checkout for these changes.

The next study should compare immediate versus delayed disclosure at fixed population before scaling. First enforce the delayed condition across all channels. Randomize identities, counterbalance treatment order, use multiple seeds and keep the total generation budget, inputs, evaluator and tool grants fixed. Compare held-out quality per dollar and time to first valid result alongside breadth and selection. Report interrupted, failed and incomplete runs in the denominator.

## Research precedents

[Anthropic's building blocks](https://www.anthropic.com/research/building-effective-agents) cover parallelization and iterative evaluation. [Multiagent debate](https://arxiv.org/abs/2305.14325) motivates peer challenge. [Tree of Thoughts](https://arxiv.org/abs/2305.10601) illustrates branch search within a reasoning task. Applying it to teams requires new control logic. [MAP-Elites](https://arxiv.org/abs/1504.04909) motivates retaining multiple high-quality solutions by behavioral niche. These references motivate experiments and do not predict the outcomes here.
