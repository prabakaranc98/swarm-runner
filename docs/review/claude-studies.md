# Five-agent studies with Claude

[Runtime audit](claude-runtime.json) · [Coordination evidence](coordination-evidence.json) · [Held-out cases](claude-comparison.json) · [Original Sonnet draft](sonnet-mechanism.md)

Each run used two rounds with five concurrent slots. All four reached five overlapping model invocations and passed the recorded mechanics checks. Inspect the full IDs in the runtime audit in table order. The first two runs used a signed-in Claude Code session. Both Sonnet studies used the saved API key directly through [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create). Estimated [standard Sonnet rates](https://platform.claude.com/docs/en/about-claude/pricing) were $2 per million input tokens and $10 per million output tokens. The four runs totaled $1.795 in local estimates, including $0.976 for Sonnet. Probes and failed calls are separate. These are not invoices.

| Run | Model calls | Messages | Task outcome |
| --- | ---: | ---: | --- |
| Haiku search 7f01ddb2 | 57 | 16 | Passed. Weights (1, −2) scored 1324.75. |
| Haiku successor 3996d3bd | 83 | 10 | Failed. The inherited policy and selected policy both scored 1697.333 on a new split. |
| Sonnet vote 67508d30 | 31 | 12 | Passed. All five voted for majority on revision 1. |
| Sonnet search e9e59e28 | 86 | 9 | Passed. Weights (3, −5) scored 1325.75. |

## What the agents could see

The vote study produced a single draft. One claim used the wrong scope, one succeeded and four conflicted. Peers sent arguments to the writer. Eight of 24 addressed deliveries had no later recipient prompt. The draft retained its pending review note. Choosing a rule does not certify the draft or prove independent judgments. There were no structured handoffs.

The Sonnet scheduling team made 86 successful private scoring calls on 14 distinct inputs. The first prompt in round two showed three distinct published candidates from five submissions. It did not expose every private trial. Of 36 addressed deliveries, 25 appeared in prompts, ten had no later prompt and one had no confirmed prompt match. Six had citations. Duplicate measurements may be independent checks. We cannot infer intent from repetition.

On the same 12 held-out cases, lower mean weighted completion time is better. Arrival order scored 2212.583, shortest job first 1571.5, highest priority first 1551.917, and exact weighted shortest processing time 1298.25. Sonnet matched the 289-pair validation search and scored 2.12% above the exact optimum. Haiku scored one unit lower than Sonnet. A single trial and different transports cannot rank models or establish a swarm advantage.

## Next controlled tests

1. Compare a private search with an optional shared trial index keyed by evaluator version, input and split. Track novel inputs per dollar, deliberate replications and held-out regret. Keep private memory private.
2. Reserve a recipient turn for explicit review requests. Measure exposure, acknowledgement, changes and verification against the current revision. Leave casual conversation optional.
3. All 257 prompts included the runtime guide. No team invoked Bash, Python or context_focus. Test with long-context tasks that require reopening an older fact and running a reproducible check. Compare recall, tool errors, cost and quality with the guide disabled. A grant alone is insufficient evidence of use.
4. Repeat at five, six and seven agents with matched budgets and seeds plus a single-agent baseline. Only five-agent teams ran live here. Six and seven passed offline previews.

Recompute against the private archive using engine/scripts/audit_runtime.py and audit_coordination.py with the run IDs. Pass only search IDs to compare_results.py. The audit counts identical tool arguments without inferring semantic equivalence.
