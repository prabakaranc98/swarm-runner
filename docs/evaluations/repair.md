# Can a swarm close a review?

**December 30, 2026 · Local live trials.** [Inspect all runs](http://127.0.0.1:4317/evaluations) · [Configure a team](http://127.0.0.1:4317/configure?study=newsletter) · [Token and tool ledger](live-repair.json) · [Replay and checks](repair-replay.json) · [Earlier trials](context.md)

The [previous trial](http://127.0.0.1:4317/runs/bace8f465de74aea8f61ab548ab67fd6#work) spent 701,373 tokens and ended with two of four files approved. Critics could discover a real defect after the last author had already finished. More tokens alone would not have scheduled an author to fix it.

## What changed

In a live study with a review checklist, enable **Stage the final review**, set **Rounds reserved for corrections** and optionally enable **Pace token use**. The reserve defaults to zero and requires at least two earlier synchronized rounds. With four rounds and one reserved, rounds one and two are open work. In round three, authors finish before independent readers when the roster permits. Round four is for corrections and rechecks. Teams can stop early on acceptance. Files, judgments, market claims and creative decisions come from the models.

1. Read the current gate. Route files that need changes to their last authors if scheduled and granted read and write access. Assign missing files to eligible writers by load. Keep approved files out of the edit batch.
2. Pass the current task, checks and a bounded share of each objection. The current assignment temporarily replaces the standing goal in the prompt. An author can disagree and explain why. The host limits writes to assigned paths and validates configured word, line or character counts before saving corrections. A rejected candidate leaves the last version intact.
3. Wait for writers, recompute version dependencies, and schedule eligible peers. Reviewers can read related files but can submit verdicts only for assigned files. The author and anyone scheduled to edit in that cycle cannot review. Available original critics are preferred. Unchanged files retain objections until those critics reconsider. An unavailable critic cannot be silently replaced on the same version.
4. Verify the exact saved write ID and later check by a different agent. A recheck can still request changes. Existing acceptance rules require the current files to pass, at least two distinct approving reviewers overall, substantive revision following feedback and the study's other checks. A changed file does not require every prior dissenter to vote again. This is weaker than unanimous consent.
5. Inspect **Who did what** to see before and after states, blocked paths, assignments, edits, verified checks and actor histories. Open **Token use by round and stage** for metered usage. A closed run without an ending event is shown as interrupted. Rejections and rereads are investigation leads. Reopening a file may be justified after an excerpt or a lost response.

## Three observations under the same ceiling

All used the [same plan](newsletter-plan.json), seed 7, ten slots, four rounds, 850,000 tokens, a $1.15 local cap and four Luna, three Mistral Flash, two Nano and one Large assignments. Each trial used real provider calls. The operator chose the brief, constraints and models. No content was sent to newsletter subscribers.

| Trial | Approved before → after | Tokens | Rejected replies · tokens including input | Repeated pages | Peak calls · occupancy | Seconds | Estimated cost |
|---|---|---:|---:|---:|---:|---:|---:|
| [A · One critic per revision](http://127.0.0.1:4317/runs/61afbf581cb044df9ce1b59a99fcbc69#work) | 1 → 3 of 4 | 686,121 | 26/216 · 105,918 | 52/166 | 10 · 32.7% | 254.52 | $0.1965 |
| [B · All available critics](http://127.0.0.1:4317/runs/ecdec263411f44a3bc39f1c744c48afa#work) | 2 → 4 of 4 | 684,431 | 43/239 · 142,735 | 49/142 | 10 · 34.1% | 239.20 | $0.1913 |
| [C · Focused goals and tool input](http://127.0.0.1:4317/runs/a6044bdbb2434547a14cfbf6b56b6698#work) | 3 → 3 of 4 | 548,269 | 15/197 · 53,502 | 40/122 | 10 · 39.0% | 187.82 | $0.1568 |

Together these trials used 1,918,821 tokens and an estimated $0.54454 with no external search credits. All six saved corrections received a check from a different agent on the same write ID. Four of those six became approved. No file approved at the start of a correction cycle was rewritten. One team met the full gate. [Read its files](http://127.0.0.1:4317/runs/ecdec263411f44a3bc39f1c744c48afa#artifacts).

**A · Reopen a reviewed file.** The pitch stayed at v3. Changes to the owner and teacher editions at traces 1835 and 1845 were approved at 1947 and 1928. The student writer alternated between the same two files after a truncated reply, then saved v5 at 1880. A critic at 1989 correctly measured 189 words against the maximum of 180. Only one prior critic was routed per changed file in this trial. The run failed.

**B · More critics and smaller prompts.** Send a revision back to every eligible prior critic. Remove redundant review receipts and show the current criteria for assigned files. Validate candidate sizes before saving. Both new versions passed without exercising the rejection branch. The teacher edition went from 185 words to 172 and gave pupils ways to answer without folding paper or writing. The student edition used a history example with a paper alternative. These are peer judgments, without classroom or student testing.

A passing run still exposed two defects. Agent a002 was told to review the teacher file while its original goal still said to write the owner edition. Event 1226 shows both instructions. It tried the wrong path eight times and hit the step limit. Agent a008 failed to submit a new verdict. Other peers approved the changes. Also, 31 rejected replies used a tool name directly as the action. Removing examples and rejecting partially invalid batches changed how many errors were observed. There is no single-variable causal estimate here.

**C · Temporary goals and input handling.** Replace the active goal for a repair turn without mutating the agent profile. Name pending files in rejection feedback. Accept a shorthand action only for a registered, currently allowed tool with explicit argument object and no conflicting fields. It still passes through the same scope, permission, version and assignment checks. Log normalization separately from execution. Consolidation now excludes prior generated summaries and keeps the initial clue or goal even in one slot. Eight of twenty summary events in A had contained another summary.

C recorded 28 shorthand actions, no out-of-assignment calls and zero nested summaries in 20 events. It used 19.9% fewer tokens than B. Its final round needed just one correction, compared with two in B. Its mean input fell from 2,376 to 2,285 tokens per call. The smaller workload, sampling and several simultaneous changes prevent attributing those differences to one fix. The repeated page fraction was still 32.8%. Full message visibility fell to 169 of 196 deliveries. Twelve had no later prompt and 15 were absent despite a later prompt. Only three deliveries were cited in a shared write. All three runs exceeded the 5% limits on invalid replies and failed tools.

**Two separate failures in C.** In round three, prompt 3.a002.3 contained the entire teacher file. Later prompts retained just the first 350 characters. Trace 1492 questioned whether the ending was present. After this run the excerpt policy changed to retain both ends, mark the gap and prompt the reviewer to reopen the file when needed. This change has a mechanical regression test only.

The final objection was different. At event 1073 the reviewer received the full revision including the oral extension. Trace 1746 still claimed an oral extension was missing. The text explicitly asks learners to label a ray diagram or describe one orally. Two peers approved at 1760 and 1767. The remaining objection blocked acceptance. The historical result stands. The updated reviewer instruction asks for the nearest passage and the precise unmet requirement before claiming something is absent. Its effectiveness remains untested with live models. The next design question is how to challenge a mistaken veto with independent evidence.

The CLI totals use local pricing. Occupancy measures average simultaneous provider calls divided by slots across the traced interval. A repeated page has the same actor, round, write ID and offset. An invalid reply's tokens include its input and output and are a subset of total usage. Rechecks are measured separately from approvals.

## Repeat and audit

From the project root, validate or run the current configuration. Only the second command incurs model charges.

```sh
engine/.venv/bin/python engine/scripts/live_newsletter.py --concurrency 10 --repair-rounds 1 --pace-tokens
engine/.venv/bin/python engine/scripts/live_newsletter.py --concurrency 10 --repair-rounds 1 --pace-tokens --live
```

The following checks are read-only against the local evidence. Private workspaces and the database stay out of git.

```sh
set -- 61afbf581cb044df9ce1b59a99fcbc69 ecdec263411f44a3bc39f1c744c48afa a6044bdbb2434547a14cfbf6b56b6698
engine/.venv/bin/python engine/scripts/trace_evaluation.py --rules docs/evaluations/trace-rules.json --plan docs/evaluations/newsletter-plan.json "$@"
engine/.venv/bin/python engine/scripts/parallel_audit.py "$@"
(cd engine && SWARM_REPLAY_IDS="$*" .venv/bin/python -m pytest -q tests/test_repair.py tests/test_repair_replay.py)
```

Trace tests require a complete run, matching ledger totals, authorized paths and authors, no simultaneous editor and reviewer role, and checks against exact saved versions after edits. The configurable trace rules evaluate call failures, delivery and prompt size separately. A failing quality rule does not retroactively rewrite a study outcome.

## Next release tests

- Track each objection across versions through resolution, justified rejection or escalation. A new version invalidates the prior vote, but the substance of the objection can survive.
- Test blocked or unavailable critics, incomplete review after interruption, conflicting goals and a common-goal control across multiple seeds. Keep total token and cost ceilings fixed.
- Compare usefulness with blinded readers. Track whether a reader can complete the task, identify the tradeoff and explain why they would return. A peer vote cannot establish this.
- Compare synchronized barriers against independent task wakeups. Pacing is a soft allocation. It cannot guarantee a future call under a hard cap. Both admission and the review checklist remain necessary.
