# Where the research went

December 30, 2026 · Two private follow-ups to the [calendar study](calendar-recall.json)

**Both follow-ups failed delivery.** The first saved all five files but changed
the product name in one title during repair. The second left the strategy
unwritten. In both, one researcher delivered a file and its recipient opened
and accepted it. Neither latest draft explicitly credited a private transfer.

| Measure | [Baseline](http://127.0.0.1:4317/runs/f69c9373d14f4731a71415fa91bb60d3#work) | [Private snapshots](http://127.0.0.1:4317/runs/f88284acc5dc4127b0a7a5c501af23c4#work) | [Revised handoff instructions](http://127.0.0.1:4317/runs/8e072b129135448bb29682a3d0a0d7ab#work) |
| --- | ---: | ---: | ---: |
| Search attempts / errors | 46 / 18 | 25 / 2 | 24 / 1 |
| Successful Firecrawl calls / rejected repeats | 2 / 13 | 2 / 0 | 2 / 0 |
| Private snapshots reopened | Unavailable | 2 of 2 | 1 of 2 |
| Transfers with a retrieved link visible to a recipient | 0 | 1 | 1 |
| Accepted transfers / recorded acknowledgments | 0 / 0 | 1 / 2 | 1 / 1 |
| Link also in recipient's latest shared work | 0 | 1 | 0 |
| Transfers with that link and explicit credit | 0 | 0 | 0 |
| Repeat page reads in the same round | 23 | 50 | 34 |
| Saved / approved files | 4 / 2 | 5 / 4 | 4 / 3 |

The [aggregate records](research-results.json) cover live model calls. The
operator held the configuration constant, including ten agents, six rounds,
seed 7, a mixed Luna and Mistral roster, and estimated ceilings of $1.45 and
1.75 million tokens per run. The two follow-ups used 2,167,576 tokens, an
estimated $0.61212 in model calls and eight Firecrawl credits. Each metered
attempt settled. Paired prompt probes are separate. Model outputs, search
results and concurrent ordering vary. No causal estimate follows from three
runs. Reopening a snapshot is a diagnostic here. Using the initial results
directly can be sufficient.

## Reconstruct the failures

1. The baseline let a private search disappear from working context. Both
   paid calls returned five hits. The agent later reported that no results
   were available. Successful searches now save a private snapshot, and a
   new turn can recover its verified path without repeating the paid call.
2. In the first follow-up a005 transferred the willingness-to-pay note at
   action `3.a005.6.1`. At prompt 727 a003 was told to read and respond again
   despite an earlier acceptance. It responded twice. The final memo cited
   shared-board reads. A repeated URL alone cannot show where a writer
   learned a fact. The same run exposed a Markdown parser bug. Two genuine
   URLs surrounded by bold delimiters scored zero in an earlier draft.
   A read-only replay of reply 383 now matches both original hosts.
3. In that run, action `6.a002.6.1` replaced a correct product title with
   another name. An optional study check now compares a proposed correction
   with its current declared sources before saving. The Studio plugin checks
   the product heading. It cannot judge visual quality or interaction correctness.
4. In the second follow-up the initial lead wrote the plan. The writer saw
   the research transfer and acknowledged it once. At event 722 it still saw
   a round-one private plan asking for two files already available. The live
   writer spent the next repair turn reading and exhausted its steps. The
   substitute in round six read six files or pages and passed. No write
   followed. The run used 994,709 tokens of its 1,750,000 allowance.

## Evaluation procedure

The [rules](research-gates.json) are deliberately specific to an experiment
with two researchers. Use different requirements when a writer can work
independently. Both comparisons exit 1. Missing evidence never earns a pass.

```sh
base=f69c9373d14f4731a71415fa91bb60d3
saved=f88284acc5dc4127b0a7a5c501af23c4
followup=8e072b129135448bb29682a3d0a0d7ab
engine/.venv/bin/python engine/scripts/trace_evaluation.py "$base" "$saved" \
  --rules docs/evaluations/research-gates.json --compare --summary --enforce
engine/.venv/bin/python engine/scripts/trace_evaluation.py "$saved" "$followup" \
  --rules docs/evaluations/research-gates.json --compare --summary --enforce
engine/.venv/bin/python engine/scripts/plan_probe.py "$followup" 722
engine/.venv/bin/python engine/scripts/plan_probe.py "$followup" 722 --synthesis
cd engine
SWARM_SEARCH_CASE="$base" SWARM_RESEARCH_CASE="$saved" .venv/bin/python -m pytest -q \
  tests/test_single_use.py tests/test_research_audit.py
```

The commands use local records. A probe with `--live` incurs cost and sends
the private input to the original provider. It executes no agent action.
The CLI alternates order within each pair. The [plan comparison](paired-plan.json)
measured zero proposed shared writes in both groups of four. Suppressing a prior
unlinked next step did not make this writer finish.

The [separate drafting comparison](paired-synthesis.json) left the recorded
plan in place and appended one decision cue at the end of the prompt. All four
original responses proposed reads. All four changed inputs produced a proposed
shared write. The probes cost an estimated $0.03307 together. This is one
Mistral Flash decision under repeated sampling. The scorer checked for a
nonempty shared write action. It did not validate the destination, execute the
write, evaluate the content, or measure reader preference.

In the runtime this cue requires work focus, an authorized writer, a single
declared missing assignment, two or more repeated reads and at most two
remaining tool actions. The prompt must have room for the whole cue. Check
`drafting_focus` on prompt events and `drafting_focus_prompts` in the diagnostic
report. Verify the effect on saved versions, source attribution and final
acceptance before adopting it more broadly.

## Limits

The transfer audit follows a directly saved snapshot or a sender's verified
text write, a matching versioned transfer, a private read and a displayed link.
It checks exact URL overlap in a recipient's later shared write or published
draft. It cannot establish understanding, detect uncited paraphrases, or infer
adoption from a board message. A missing link may reflect a justified rejection.
Assess source relevance and claim accuracy separately. Private prompts, notes,
workspaces and ZIPs are excluded from version control.

The second live trial included the new status instructions, private snapshots
and Studio title guard. It did not exercise a rejected title correction. The
stricter first-page acknowledgment rule, source-first correction batches,
registered search adapters, earlier-plan treatment and revised citation progress
message came afterward, as did the drafting cue. Those need fresh end-to-end
verification, including tests where a writer should decline to make a claim.
