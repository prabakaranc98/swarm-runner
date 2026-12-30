# Trace audit and working context

**December 30, 2026 · Private, local trials.** [Inspect runs](http://127.0.0.1:4317/evaluations) · [Configure](http://127.0.0.1:4317/configure?study=newsletter) · [Trace findings](context-replay.json) · [Provider, tool and budget ledger](live-delivery.json) · [Historical failure counts](trace-summary.json)

## What went wrong

The team could share a message without seeing its conclusion. In the first trial each board line had a 220-character limit, including sender, reference and truncation notice. The recorded messages averaged over 400 characters. Of 263 addressed deliveries, 239 reached a later prompt, and only six had a recorded full copy. A response to that prompt could discuss something else entirely.

File state was also inconsistent. The change notice could label the latest write with its round number while the shared listing counted actual revisions. In the second trial, a round-three prompt for a000 showed pitch.md as both v3 and v4. The first trial recorded nine attempts to overwrite unread versions, four reviews of unseen versions and three self-reviews. The runtime rejected these actions. The trace cannot establish how many were caused by the misleading notice.

The review process found substantive problems. In the fourth trial a reviewer pointed out that a shop owner was supposed to use a browser while customers were waiting. A teacher edition drifted from the recurring promise in the pitch. The last student file in the third run had peer approval at 191 words despite a 180-word maximum. Peers can miss objective requirements. Checking length alone cannot establish usefulness.

## Five mixed-provider trials

The common [brief](newsletter-plan.json) asked ten live agents to develop a newsletter pitch and three different pilot editions. All used four rounds, ten slots, seed 7, a ceiling of 850,000 tokens, and a local cost ceiling of $1.15 each. Assignments were four OpenAI Luna, three Mistral Flash, two Nano and one Large. The host supplied the goals, artifact contract and tools. The agents wrote, critiqued and revised the files. No emails were sent.

|Trial|Full deliveries / addressed|Cited in shared writes|Input tokens / call|Total tokens|Invalid / replies|Tool errors / calls|Stop|
|---|---:|---:|---:|---:|---:|---:|---|
|[Excerpts](http://127.0.0.1:4317/runs/1c34a9a54dd9484ca2e3bad343e03ba1#work)|6 / 263|0|2,707|740,818|19 / 228|16 / 265|review limit|
|[Whole messages](http://127.0.0.1:4317/runs/dcd1d13a99d84002b80af94647accb58#work)|373 / 404|1|2,884|843,945|30 / 241|21 / 281|token budget exhausted|
|[Compact and staged](http://127.0.0.1:4317/runs/d8083aa97df44f8d928dd477256e0d48#work)|258 / 267|2|2,542|844,212|20 / 272|20 / 328|token budget exhausted|
|[Paced](http://127.0.0.1:4317/runs/3e7aa14c8dde4c60b124f08171157118#work)|191 / 206|0|2,636|722,971|30 / 223|17 / 266|review limit|
|[File limits](http://127.0.0.1:4317/runs/bace8f465de74aea8f61ab548ab67fd6#work)|275 / 285|2|2,646|701,373|18 / 220|21 / 266|review limit|

1. **Tagged excerpts.** Track each delivered message by ID. Count only rendered updates that survived prompt fitting.
2. **Whole messages.** Pack complete updates within the existing character allowance and retry omitted ones while they remain in the inbox. Clarify how to cite a message.
3. **Compact context and staged review.** Remove redundant tool inputs, reject superseded evidence, shorten retained excerpts and replay a recent update once. Give current authors a final editing window, followed by reviewers who cannot write shared files. Reviewers started 50.8 seconds after the first editor. A stale read can still arrive while a model call is in flight. The write and review checks remain necessary.
4. **Paced turns.** Recompute a soft allowance from the unreserved token balance, remaining rounds and speakers. After a response, compare the agent's mean call size this turn with its remaining share. If it would exceed the share, yield before the next prompt. The global admission check still applies to every call. The team used 121,241 fewer tokens than trial three, but the final reviewers waited 67.62 seconds and two files still needed changes. Tool scope hints and validation also changed.
5. **Explicit output constraints and memory retention.** Require 90–180 whitespace-separated words per edition, including headings. Check the actual file at review time. Keep the newest explicit journal correction ahead of repeated tool activity. Older trials were rescored for length only. Their original outcomes are unchanged.

**Final result.** All five trials reached ten simultaneous provider calls. Their average occupancy ranged from 31.3% to 52.4% of available call slots. Combined usage was 3,853,319 tokens and $1.14892305 at local rates, with no Firecrawl credits. None earned team acceptance. The last trial used 701,373 tokens and yielded 13 turns under the soft policy. Its reviewers started after all four editors finished, 41.58 seconds into round four.

[Open the final work](http://127.0.0.1:4317/runs/bace8f465de74aea8f61ab548ab67fd6#artifacts) or [inspect its audit](http://127.0.0.1:4317/runs/bace8f465de74aea8f61ab548ab67fd6#work). The shop-owner edition measured 189 words in a002's prompts at events 971 and 984. Its next shared write, trace 1641, brought that to 161. One peer explicitly verified the new count. The final student, owner and teacher editions measured 172, 161 and 178 words. The pitch and owner edition were approved. One reviewer wanted the student's required materials stated explicitly. Several reviewers questioned whether the teacher's explanation task required more than recall. One approved it. A single unresolved change request still blocks that version. The final review phase cannot reopen editing.

**Historical scope.** The summary covers all 66 terminal live runs found locally, including six earlier runs outside this campaign. Eighteen stopped with a missing deliverable, 11 hit the review limit and five exhausted their token budget. Invalid JSON appeared 362 times in 50 runs. There were 395 file-read rejections without a more specific code in 34 runs. The traces span different engine versions and studies. These are historical counts, not current failure probabilities.

Each row is a single observation. Several changes landed together, and identical seeds do not guarantee identical provider outputs. These trials cannot isolate causal effects or measure general creative quality. The inbox instrumentation in trials one and two could miss complete copies returned inside nested tool feedback. Trial three normalized that feedback. Comparisons of complete delivery across those versions are descriptive.

## Reading the evidence

- One message sent to nine peers creates nine delivery opportunities. A receipt means the recorded prompt included the tagged update or a recognized excerpt. Some prompts are assembled before a budget denial. The response counter requires a matching model turn. A citation requires the same recipient and a displayed reference on the shared write. Uncited work may still incorporate feedback.
- Versioned handoffs use a new destination on a name collision. An acceptance requires opening the transferred version and retaining its recorded identity and content hash. The trials here did not exercise a complete file-transfer loop. File mechanics are covered by contract tests.
- Prompt sizes are characters. Input and output tokens come from settled model attempts. The UI separates measured usage from the preflight estimate. The estimate assumes a fixed call pattern that can be far below the actual work. A soft turn target can overshoot by a call. Simultaneous studies still need a provider-wide admission policy.
- Trace numbers and event numbers belong to separate logs. Each finding gives up to three example locations and observed agent or turn identifiers. Warnings can overlap with failures. An unmet output requirement, a tool rejection and a failed run describe different stages. The audit excludes raw prompts, private file contents and provider text.

## Reproduce without model calls

From the repository root, use the local run database. The second command accepts any list of terminal live run IDs. The optional plan checks declared files currently in each run's workspace. Omit it for a traces-only audit.

```sh
engine/.venv/bin/python engine/scripts/trace_evaluation.py --summary
engine/.venv/bin/python engine/scripts/trace_evaluation.py \
  --rules docs/evaluations/trace-rules.json \
  --plan docs/evaluations/newsletter-plan.json \
  1c34a9a54dd9484ca2e3bad343e03ba1 \
    dcd1d13a99d84002b80af94647accb58 \
    d8083aa97df44f8d928dd477256e0d48 \
    3e7aa14c8dde4c60b124f08171157118 \
    bace8f465de74aea8f61ab548ab67fd6
```

The [example thresholds](trace-rules.json) are diagnostic choices for this experiment. Each rule compares a named numeric metric to a value. Missing measurements are unscored. The rules never run arbitrary code or change prior outcomes. For new runs, declare output constraints in the study plan or under **Output size checks** on the configuration page. Units can be words, lines or characters. The host restricts checks to the study's declared review files.

## Next release decisions

1. Allocate time for one targeted appeal or correction after a final objection, followed by a fresh version check. Distinguish unresolved criticism from a reviewer changing their mind.
2. Track dependency-specific reviews so a slow author blocks only the files that depend on their work. Compare against the same team with ordinary synchronized rounds and independent scheduling.
3. Repeat one change at a time across seeds, use a matched solo control and blind readers to the condition. Test recall with a superseded decision, one deliberately contradictory message and an earlier private correction. Measure both task quality and cost per accepted deliverable.
