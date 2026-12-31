# Why agents measured successfully but failed to submit

31 December 2026 · [Interactive evidence](c156fce.html) · [Live decisions](c156fce-live.json) · [Software checklist](c156fce-checklist.md) · [Prior evidence](dc22e62.md)

**The strongest signal in this pilot was the delivery protocol.** Twenty agents across four teams completed a measurement. Only five produced a valid submission on their first attempt under the initial output limit. The same agents' evidence boards supported 19 first-attempt submissions under a simpler response format with more output room. The model made every decision. The host validated and scored files without repairing incomplete replies.

## Matched trials

Two five-agent teams worked on scheduling and two on forecasting fuel economy. Each task ran once with our AgentHarness loop and once with an independently defined LangGraph StateGraph. Both used Sonnet 5.6, the same tool implementations and permission checks, per-agent workspaces, a fixed stage boundary and a shared parser. All four reached five overlapping provider calls. This measures the model/dispatch loop and artifact delivery. It does not exercise the production scheduler, open-ended planning, an autonomous reviewer, native API tool calling or an entire data science report.

First each actor could propose one candidate independently. The host published a board of parameters and measured performance to that actor's team. Agents decided what to submit. Validation selected a winner before hidden scoring. Between implementations, the agents generated different boards. Across submission trials for a given team, the board stayed fixed. The host recomputed measurements and checked the prompt digests before sending another request.

| Submission condition | First attempt | After retries | Output limit reached | Closing delimiter errors | Estimated cost |
|---|---:|---:|---:|---:|---:|
| Action array, 288 tokens | 5/20 | 15/20 | 15 | 5 | $0.173368 |
| Action array, 576 tokens | 15/20 | 18/20 | 0 | 7 | $0.106340 |
| Single action, 576 tokens | 19/20 | 19/20 | 0 | 1 | $0.093400 |

The first condition includes 20 initial measurement calls. The next two repeat delivery only. The first two allow one syntax retry. The direct condition has no retries and requires one whole JSON object. Error counts include retries. First-attempt prompts were identical across the two array limits. The direct trial changed the envelope example. Task order changed for that trial. Retry feedback differed between implementations and the runner's duplicate error display was fixed before the second trial. The totals are descriptive observations. There is one original board per task and implementation, no randomized replication and no basis for ranking frameworks.

| Team | First / final at 288 | First / final at 576 | Direct at 576 | Direct held-out score | Baseline |
|---|---:|---:|---:|---:|---:|
| Runner · scheduling | 1 / 5 | 3 / 5 | 5 | 1326.583 | 2212.583 |
| LangGraph · scheduling | 1 / 3 | 5 / 5 | 5 | 1325.750 | 2212.583 |
| Runner · Auto MPG | 0 / 4 | 5 / 5 | 4 | 5.29053 | 6.12501 |
| LangGraph · Auto MPG | 3 / 3 | 2 / 3 | 5 | 5.49761 | 6.12501 |

Lower scores are better. The scheduling teams beat arrival order and remained behind the [duration-to-priority rule at 1298.25](dc22e62.md). Both Auto MPG teams achieved 88.33% coverage against the 90% target. The [audit](../../../examples/audit_decisions.py) checked the model, reservation, reported usage, first prompt, final file identity, saved bytes, validation winner and independent held-out score. It recomputed the regression using NumPy least squares and scheduling costs using job prefix sums. It verified 52 delivered submissions out of 60 opportunities, including retries. All 100 calls settled. No raw prompts, hidden reasoning or provider credentials are required to view the aggregate report.

## What emerged

In the direct condition the runner's Auto MPG team measured three distinct feature sets. The LangGraph team measured five. Each team submitted only one distinct feature set, although the numeric parameters could still differ. Seven of nine submitted models matched another agent's measured parameters while differing from the writer's own trial. This is observable agreement after exposure. It cannot establish influence or whether the agents would have converged independently. The next control should hide peer results from a randomly selected matched team and score diversity alongside quality.

## Changes to the harness

- **Pacing.** A one-tool turn previously received the halfway instruction before acting. The runner now compares actual progress with the limit. A host can omit generic pacing text through `TurnProfile.include_turn_guidance` while preserving limits.
- **Context.** An error that fit in full could be shown twice, followed by a false truncation marker and an unnecessary trace pointer. Short results now pass through unchanged. Long results include the diagnostic and pointer inside the size allowance.
- **Parsing.** A direct Auto MPG reply had an extra closing brace after a complete action. The study guard prevented execution. The shared parser now rejects unmatched closers in both entry points. No malformed action is salvaged by the new check. The direct trial preceded this parser change. New behavior was verified by replay and regression tests.
- **History.** The [compatibility scan](c156fce-envelopes.json) reclassified 47 of 13,829 previously accepted archived replies with saved, nonempty, unclipped provider text as invalid JSON. Of those, 44 had an extra closer and 32 of those included a write. One citation regression depended on a malformed historical message. Its test now verifies recorded file arguments and recovered input references separately while requiring the current parser to reject that message. No old run was rewritten.
- **Accounting.** The original quick invalid counter used the permissive parser. It missed one empty output-limit reply and one stray brace blocked by the experiment. The evidence table uses provider finish states, complete actions and verified files. The example now reports those rejections explicitly.

The three conditions used $0.373108 estimated of the remaining scheduling and data science allowance, bringing that allocation to $5.918528 of $6. The two earlier allocations together now total $14.772312 of $15 including previous reservations. These are local estimates, not invoices. This experiment keeps decisions in separate private journals. The older 139-run inventory has unchanged denominators.

## Verification

The final engine suite passed 726 tests with 40 skips. The overlapping archive suite passed 125 with one paid probe skipped. Merging by exact JUnit identity yields 774 passes, 36 skips and zero failures. Ten new test identities passed in the agent turn group. The four earlier LangGraph replays, artifact inventory and historical syntax report reproduced their previous results. The local HTML view passed Chrome checks at 375 and 1180 pixels, including all three expandable conditions and 60 per-agent entries.

See the [reproduction steps](../../../examples/README.md#compare-individual-decisions-with-langgraph). Keep the original journals private and preserve prior snapshots when repeating this experiment.

## Release decision

Keep the private alpha. Retain support for both single actions and batches. For a one-operation turn, test the simpler example as a configurable prompt choice. Keep action grants, scope checks and accounting independent of that choice. Before changing defaults, repeat with fresh boards, counterbalance launch order, measure a different task family and use one frozen retry policy. The 576-token setting is an experimental condition, not a global recommendation.
