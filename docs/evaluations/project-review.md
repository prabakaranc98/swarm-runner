# Did reviewers see the right draft?

On December 30, 2026, five live Anthropic Sonnet 5.6 agents produced a correct procurement order. The author cited two specific peer corrections. **Both corrections were sent before the runtime assigned a review.** This verifies a working communication path and leaves the benefit of assigning reviews an open question.

The SDK saved run `01cd03d1fcc6459f8f483cbcf7c1db97` separately from the dashboard database. The local report `out/project-trial.html` compares all three teams and shows the drafts and message receipts. No model replies, edits or votes were scripted. All teams received the same private demand and freight inputs and the same roles. Only the author had write access.

| Five agents, three rounds | Ordinary order | Response round | Response, board and draft check |
| --- | ---: | ---: | ---: |
| Model calls | 64 | 53 | 66 |
| Peak calls in flight | 5 | 5 | 5 |
| Formal requests | 1 | 0 | 2 |
| Messages | 16 | 16 | 18 |
| Deliveries without a later recipient prompt | 5/25 | 8/28 | 3/24 |
| Final delivered cost | $192 | $192 | $192 |
| Estimated model spend | $0.333634 | $0.289144 | $0.362784 |
| Local spending limit | $0.40 | $0.40 | $0.38 |

## Evidence from the new trial

1. In round one a000 drafted 5 elm crates for $145 from the preliminary demand of 100 and zero freight. After inspecting that version, a001 and a002 requested corrections to demand and freight.
2. At the next barrier the runtime assigned a001 to review the existing draft. That agent saw the instruction and the matching file version. The writer's first turn of round two cited both requests in the shared revision. The assigned reviewer saw the new version in prompt 2.a001.6. The project summary fit all 66 prompts. Four critique notices and one recheck notice also fit. A displayed page establishes exposure only.
3. The new order buys 16 oak crates at $12, delivering 128 units for demand of 126. The independent alternatives are 11 ash crates at $17 plus $17 freight, and 7 elm crates at $29 plus $8 freight. Those cost $204 and $211. All three trials passed the same decision check.
4. No current requests remained at the last barrier. The runtime scheduled everyone together. The runtime audit confirmed 15 finished turns, no same-agent overlap, settled calls, matched message routes, valid final evidence and reconciled estimated cost. The final five-agent batch with priority authors remains untested live.

The reviewer a001 was also a specialist. Independence here means someone other than the author. The trial was neither blinded nor randomized. It bundled two options, used a lower cap and had one observation per condition. All teams solved this instance, so it cannot measure a quality gain.

## What still failed

In round two a004 alternated between inbox reads and file reads. Five prompts contained the same final order version. Four of those were repeat reads. This happened despite an existing warning about rereading a page. Three deliveries reached recipients with no prompt left. The trial did not establish that any missed delivery affected the answer.

After the live run, the board began marking pages already shown to each reader. A reviewer who already requested a correction sees a waiting notice on that version. The board stops asking for a recheck once the reader has seen a page of the revised version. A page can be partial. These refinements have offline coverage only.

The independent code review also found the following issues.

- Large reads could lose the whole page receipt when the result was shortened for ordinary prompts. The harness now fits an intact serialized page and gives a continuation offset for tracked changes and source-aware memory tools. A later prompt can still run out of room. The receipt requires a complete page in that prompt.
- A retired summary could return through old tool feedback. New focus receipts contain status and counts. Stored legacy feedback is filtered. Changes to explicit notes or a linked shared version restore ordinary journal excerpts. No model rewrites the journal. Uncited evidence and semantic contradictions are outside this check.
- When two authors review each other, both can revise in parallel after their last chance to inspect the other's file. The dashboard flags final revisions without reviewer exposure. There is no automatic extra round or guarantee of reinspection.

## How often did agents repeat a measurement?

Read-only replay of the main database counted successful, non-skipped measurements in trace order. Counts reset each run. The key is the plugin's normalized parameters. For fuel economy, feature order and numerically equivalent radii are interchangeable. No parameters, private notes, scores or holdout results are exported by the audit.

| Study | Runs with measurements / configured | Checks | Distinct within runs, summed | Repeat checks | Previous check by a peer |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dispatch | 22/23 | 1,542 | 209 | 1,333 | 1,170 |
| Fuel economy | 9/10 | 492 | 183 | 309 | 256 |

The cache evicted no entries and omitted no projections. The last column is a subset of repeats. The same parameters may be valuable as a baseline or independent replication. Overlapping calls can begin before the previous measurement is visible. These data do not estimate avoidable cost. Trial sharing was evaluated offline only.

## Reproduce without provider calls

Run these commands from the repository root with the local recordings present.

```sh
engine/.venv/bin/python engine/scripts/trial_audit.py
engine/.venv/bin/python engine/scripts/audit_runtime.py --db .swarm-lab/response-trial/runs.sqlite 01cd03d1fcc6459f8f483cbcf7c1db97
PYTHONPATH=engine engine/.venv/bin/python examples/audit_report.py --directory .swarm-lab/response-trial --output out/project-trial.html
PYTHONPATH=engine engine/.venv/bin/python examples/response_trial.py --critique
```

Next, vary one policy at a time on held-out problems. Balance team sizes of five, six and seven against the same cost limit and single-agent control. On documents, time an update after the draft and count eligible reviewers, complete prompt exposure, cited corrections and final independent reads. On search, count first measurements per dollar and compare final held-out scores against fixed baselines. Separate concurrent duplicates from measurements made after another agent's result was shown. Retain failed, unscored and budget-limited trials.

## Verification boundary

The offline engine suite passed 647 checks with 30 skips. A separate overlapping run on the final harness passed 163 checks with eight skips, including the saved Sonnet run. Skips include optional archive and provider checks. Offline tests validate mechanics. Only provider-backed records support behavioral observations. The local web build and lint passed. A fresh install of the 0.4.0a6 wheel previewed five-, six- and seven-person configurations without calls and regenerated the three-run HTML report byte for byte.
