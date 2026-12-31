# Memory, handoffs and the board

**December 30, 2026 · local research preview.** [Live runs](http://127.0.0.1:4317/evaluations) · [Historical counts](memory-history.json) · [Trial costs](live-memory.json) · [Prompt and version audit](memory-replay.json)

## What a teammate actually remembers

The [private plan trials](personal-plans.md) add an optional, replaceable plan with shared file dependencies alongside the journal described below.

1. The runtime seeds a private working list with the initial goal, opinion or clue. Tool outcomes and communication append short observations. Overflow triggers compression at the configured entry limit. The first slot is protected, older summaries are excluded, and simple priority rules preserve selected events. Synchronized work also compacts every third round and at the normal end of the main phase. Independent main turns lack the every-third-round barrier. Waiting and passing do not run a separate reflection model or start an idle timer.
2. Each run gives each agent a private Markdown journal, a SQLite log and checkpoints. The journal appends activity and explicit notes. Beyond 6,000 characters it retains recent distinct activity and prioritizes current keyed notes that fit. A full journal read can contain earlier versions. The log is separate from the bounded working context. A new run starts fresh.
3. The action loop builds each prompt anew. It selects up to two recent working notes and four journal entries and then takes the configured tail, three by default. This often leaves no working-list entries. The objective also appears separately. Automatic notes are terse. They can describe an operation without retaining the reasoning or what to do next. The prompt receives bounded earlier tool results, workspace changes and peer updates. A changed shared write ID invalidates an earlier tool result. Private conclusions still require rechecking.
4. Agents with grants can deliberately save a short decision through `memory_write` and retrieve it through `memory_read`. Reusing a key makes the newer value current. The updated exact-key lookup checks explicit records first, then falls back to text search for legacy notes. The audit distinguishes a successful save, a superseding save, a fitted journal excerpt and a tool read. Seeing text cannot establish whether a model relied on it.
5. On the run page, open **Who did what → Prompts and memory**. The per-agent table separates explicit actions from automatic summaries. The model table measures system share by characters in fitted prompt/reply pairs. Use the token table for metered input and output. A conflict link identifies a call dispatch, a peer write to the same path and a rejected operation in trace order. Concurrent edits can occur even when an agent obeys the original prompt.

## What agents chose

The [campaign replay](../../examples/campaign_audit.py) covered 21 recorded Sonnet 5.6 runs with 119 agent assignments. It includes failures and exhausted budgets and excludes three interrupted attempts. Count each agent once per run per tool, even if it made many calls.

| Tool | Configured | Listed in a system prompt | Called at least once |
| --- | ---: | ---: | ---: |
| inbox_read | 119 | 119 | 65 |
| work_list | 47 | 47 | 2 |
| work_update | 47 | 47 | 5 |
| memory_write | 42 | 42 | 5 |
| memory_read | 42 | 42 | 2 |
| plan_update | 32 | 32 | 0 |
| context_focus | 32 | 32 | 0 |

The automatic journal, injected updates and private files also carry information. A zero cannot establish that an agent failed to plan or remember. Earlier [plan trials](personal-plans.md) recorded explicit plans under different conditions. These runs cannot isolate the effects of the model, task length, prompt or tools.

All 459 recorded context_focus listings ended in an ellipsis. The invocation and reset syntax survived, but the explanation of automatic reset was incomplete. The new 185-character description fits the shortest observed description space of 202 characters. The plan prompt now describes a choice. No live improvement is claimed. See the [proposed comparison](../meta-harness.md#what-the-runner-should-decide).

To reproduce, run `PYTHONPATH=engine engine/.venv/bin/python examples/campaign_audit.py` from the repository root with the original private campaign index. Exclude interrupted rows and sum each tool's fields across runs.

## How information travels

**Board.** An addressed message stays addressed. The topology limits who can receive it. A recent mailbox is bounded per recipient. The action loop packs up to eight messages with a default budget of 1,760 characters. An omitted update can be retried while it remains in the mailbox. A just-shown update can bridge another call. The durable inbox serves three messages per page. Full inclusion, excerpts, later responses and write citations are different observations. Recipient counts do not classify a message as a request.

**Experimental board filtering.** With `context_policy.fresh_board`, a valid nonempty action response retires fully shown message IDs from that agent's automatic mailbox if the agent has inbox access. The durable log is unchanged. An explicit inbox read can bring the message back. Excerpts stay eligible. The one-call bridge is still available. Checkpoints persist the reduced mailbox. This setting also prompts agents with memory grants to maintain and revise decisions. The two changes should be isolated in a later comparison.

**File handoff.** The sender names a reachable teammate and a project file. The runtime copies the private source, or a shared source if no private file exists, into the recipient's private workspace. A collision gets a fresh incoming path. Memory directories and runtime databases cannot be handed off. The recipient sees a notice and an excerpt. Acceptance requires opening the transferred version and verifying that it has not changed. A cited read in a shared write gives stronger evidence of use. Neither a message nor a transfer imports the sender's whole prompt, goals or journal.

## Historical evidence

The [73 terminal live runs](memory-history.json) through the [baseline](http://127.0.0.1:4317/runs/9804c240bcc94df1ba73651954a6d6cd#work) span different studies, permissions and instrumentation. Sixty-five runs recorded 1,182 runtime summaries. Sixteen recorded 162 successful memory reads. Only two recorded an explicit write, nine writes in total. Thirty recorded 748 inbox reads. These are activity counts across the archive. They are unsuitable as estimates of behavior given a particular tool grant.

Only nine runs had tagged deliveries. Of 2,274 recipient deliveries, 2,101 appeared in prompts and 233 of those were excerpts only. Of 69 one-recipient deliveries, 54 arrived in full and five had no later prompt. There were 1,678 repeated full board appearances across recipients and nine explicitly cited deliveries. Reappearance includes intentional reminders. A missing citation does not prove that a suggestion had no effect.

Of 85 recorded handoff events, 14 had a verified file open. Older agents returned 33 acceptance receipts across four runs. Those receipts predated the version fields needed to validate acceptance. The current strict audit credits zero verified acceptances and zero attributed shared writes in this historical sample. Multiple receipts can address the same transfer. Some handoffs have no file.

In the baseline, a002's last summary highlighted a rejected write even after the same author had successfully revised the same shared file at trace 1527. The working-memory update now reconciles outcomes for the same operation, scope and path. It preserves unrelated failures. A skipped duplicate is recorded separately. The runtime also stopped writing a misleading round-zero note claiming the agent had read files when the host was checking a write. The trace remains the authoritative history.

## Four new live runs

The baseline and first two comparisons used the [same role briefs](newsletter-plan.json), seed 7, four rounds, ten slots, 850,000 tokens, a $1.15 ceiling and Luna, Mistral Large, Flash and Nano in the same assignments. All content came from the agents. The last two used the [handoff brief](newsletter-handoff.json), with changed goals for the editor, skeptic and cross-edition reviewer. These two runs overlapped for part of their duration. Differences in workload, sampling and timing prevent causal conclusions.

| Run | Version conflicts | Tool errors | Invalid replies | Full delivery | Repeated board appearances | Tokens | Peer verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| [Earlier baseline](http://127.0.0.1:4317/runs/9804c240bcc94df1ba73651954a6d6cd#work) | 12 | 14/196 | 12/172 | 219/249 | 140 | 492,721 | Pass |
| [Focused prompts](http://127.0.0.1:4317/runs/75dfa9d8c49f4e18a2e332ca8fa53f78#work) | 6 | 17/237 | 15/203 | 115/122 | 160 | 587,946 | Pass |
| [Add public leads](http://127.0.0.1:4317/runs/b7d8091f89a14c34b0e6a9f3223075a8#work) | 0 | 4/165 | 16/156 | 111/120 | 132 | 450,682 | Pass |
| [Private handoff and fresh board](http://127.0.0.1:4317/runs/51881528e83343c4b6e422fb98030700#work) | 3 | 11/189 | 21/177 | 131/133 | 26 | 502,863 | Pass |
| [Repeat after transfer fixes](http://127.0.0.1:4317/runs/69a1badc3cee4ac991d6efb43e847074#work) | 0 | 12/234 | 18/209 | 85/90 | 40 | 595,315 | Review limit |

The four new trials used 2,136,806 tokens, an estimated $0.65715, and zero search credits. The baseline is excluded from that sum. Every run missed the 5% invalid-reply target. Tool errors exclude rejected messages and handoffs, which are recorded separately. High message visibility coexisted with failures to finish.

**Ownership.** All twelve baseline version conflicts involved a peer who wrote after dispatch and before tool execution. The focused setting removed the second imperative list of team gaps and asked reviewers to check promises and offer alternatives. Agents still saw their own private roles but had no common view of ownership. In the first comparison, two critics claimed and drafted work intended for the editor and student writer. Five claims failed. With the [public map](newsletter-leads.json), all four designated authors wrote their own files. The public list is guidance for open work. It changes neither permissions nor private profiles. The standard and experimental modes remain selectable. Eight of nine rejected Nano replies in this public-leads run were empty and cut off at the output limit.

**Memory.** In the first handoff run a008 saved an audit concern at trace 396, read memory at 419 and superseded the same key at 501. Prompt event 373 in the next round included the replacement. These numbers use different clocks. Across both handoff trials nine private notes were saved, three superseded earlier notes, and six distinct notes were observed in full as fitted journal excerpts. This measures inclusion. It does not establish durable understanding. No idle reflection call was made.

**Handoff.** The first team passed editorial review even though all three transfer attempts failed. At event 70 the skeptic named a file before creating it. The batch ended with pass. The editor also attempted to send a nonexistent file. At event 467 the skeptic used a reserved memory path. The updated prompt explains the source file requirement, ordinary project paths and recipient-only acknowledgement. In work mode a definite failed interaction can now use one follow-up within the turn budget. It leaves the retry decision to the model. Unknown effects do not trigger automatic resending.

In the repeat, a004 created a private critique at trace 139 and handed it to a000 at 147. The editor opened the exact transferred bytes at 621, accepted at 727 and wrote the [pitch](http://127.0.0.1:4317/runs/69a1badc3cee4ac991d6efb43e847074#artifacts) at 731. The critique identified signup friction. The resulting pitch offered a fallback and measured account barriers. There is evidence of use, although similar requirements appeared in the shared brief. The transfer succeeded directly, so the retry branch still needs a live failure and recovery.

**Attribution.** Prompt event 387 showed read ID `2.a000.1.1`. Reply 446 cited it under `args.uses`. The original harness inspected only the sibling `uses` field. The dashboard now displays the recovered link separately from original citations, matching actor, turn, read receipt, handoff identity, file digest, action and shared write. New write and publish actions accept either location and reject conflicting lists. Only references visible in the fitted prompt qualify. The unchanged historical records still contain zero formal handoff citations.

**Why the repeat failed.** The editor sent an extra closing brace before a trailing pass at events 969, 989 and 1007. All revisions were rejected. The editor then passed. The shop edition also depended on existing AI access despite the fallback promise. Two independent panelists upheld the outstanding objections at 1852 and 1859. This is the first observed in-run panel in this series. The parser now reports the failing line, column and unexpected delimiter. It never executes repaired guesses. The original provider output passes through the new citation parser and all three invalid writes remain rejected with specific feedback in replay. These parser changes still need fresh live confirmation.

## Repeat the audit

From the project root in Bash, the following commands use local records or validate inputs. They do not call models. To commission new work, append `--live` to the final command only.

```bash
PY=engine/.venv/bin/python
export SWARM_PROMPT_IDS="9804c240bcc94df1ba73651954a6d6cd 75dfa9d8c49f4e18a2e332ca8fa53f78 b7d8091f89a14c34b0e6a9f3223075a8 51881528e83343c4b6e422fb98030700 69a1badc3cee4ac991d6efb43e847074"
export SWARM_MEMORY_IDS="51881528e83343c4b6e422fb98030700 69a1badc3cee4ac991d6efb43e847074"
export SWARM_ATTRIBUTION_IDS="69a1badc3cee4ac991d6efb43e847074"
"$PY" engine/scripts/memory_report.py --through-run 9804c240bcc94df1ba73651954a6d6cd
"$PY" engine/scripts/live_report.py --since-run 75dfa9d8c49f4e18a2e332ca8fa53f78 --through-run 69a1badc3cee4ac991d6efb43e847074
"$PY" engine/scripts/trace_evaluation.py $SWARM_PROMPT_IDS --rules docs/evaluations/trace-rules.json --plan docs/evaluations/newsletter-plan.json
(cd engine && .venv/bin/python -m pytest -q tests/test_prompt_audit.py tests/test_memory_reconciliation.py)
"$PY" engine/scripts/live_newsletter.py --focus-work --concurrency 10 --repair-rounds 1 --dispute-panel-size 2 --pace-tokens --file-leads docs/evaluations/newsletter-leads.json --fresh-board --plan docs/evaluations/newsletter-handoff.json
```
