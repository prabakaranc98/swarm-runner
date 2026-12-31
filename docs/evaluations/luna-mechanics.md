# What the runner guarantees and what the agents discover

30 December 2026 · [Machine-readable checks](runtime-contracts.json) · [All scores, configurations and tested inputs](luna-benchmarks.json) · [Release plan](../release-plan.md)

**Ten recorded runs passed the checks implemented here. Six passed their task criteria.** The scheduler can be correct while the team wastes most of its calls repeating itself. Treat the runtime audit as a release gate. Record experimental outcomes separately.

## Release gate for the harness

| Boundary | What can be asserted | What still needs testing |
| --- | --- | --- |
| Study and roster | Population matches the recorded roster. The board requires a supported study. Independent tasks keep their own context. | Replay changed capabilities across releases |
| Turn scheduling | One active turn per agent, queue before start, terminal stage, peak work and model calls within slots | Process death during an external side effect, multi-host fencing and recovery |
| Routing | Unique message and recipient IDs, allowed topology, agreement between event and trace, a prior addressed route for each tagged prompt input | Acknowledgement deadlines for required transfers. A recipient may have no later turn |
| Tools and files | Project only valid current submissions from their actual authors. Match recorded final versions and hashes against the latest shared write. Reject stale recorded approvals on accepted gates | Verify persisted bytes after an interrupted write. Gate reviewers against the latest version before closing admission |
| Metering | Pair dispatches, transport events and settlements. Reconcile reported usage with the local budget and metrics. Surface outstanding reservations, cap crossings and unreported usage | Reconcile with invoices. Local estimates cannot enforce an external billing guarantee |
| Completion | Exactly one matching terminal event. A reported task success must satisfy the recorded delivery, decision, review, contribution and objective gates when present | Replay with partial evidence or an incompatible schema. A missing record must never be interpreted as proof of success |

The replay covered 156 turns, 690 settled model attempts, 48 messages and 36 declared artifact versions. It checks the consistency of persisted records. It cannot establish that a model understood a message. Five negative tests damaged separate in-memory copies of a real recording. Each triggered the expected violation. The software checks also exercise round and independent scheduling at 1, 5, 6, 7, 10 and 100 work items, five network topologies, odd populations, contention and release. These are local scheduler and data structure tests. No claim of 100 live agents.

## What changed when agents could see each other's results?

All new trials used GPT-6 Luna. Dispatch teams had two independent activations per agent and as many available slots as agents. Each submitted a pair of integer weights. The host ranks by validation score and tests the winner on the same 12 previously hidden job sets for seed 69. Lower cost wins. Each row is one run.

| Team | Successful tests / unique pairs | Messages | Writers who read a peer before submitting / cited that read | Held-out cost | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5 | 42 / 3 | 0 | 2 / 0 | 1,820.583 | 19.1 |
| 6 | 43 / 5 | 1 | 3 / 0 | 1,820.583 | 23.2 |
| 7 | 49 / 3 | 0 | 2 / 0 | 1,820.583 | 20.3 |
| 5 with exploration guidance | 44 / 6 | 4 | 0 / 0 | 1,655.333 | 19.3 |
| 5 with board | 38 / 5 | 3 | 1 / 0 | 1,820.583 | 22.3 |
| 5 with both | 43 / 9 | 9 | 4 / 2 | 1,655.333 | 42.6 |

Each agent had a private evaluation tool, the same starting policy and a shared directory. The skill suggested changing one parameter at a time. Nothing required a distinct hypothesis, challenge or reconciliation. The first three teams tried only five different pairs combined in 134 tests. None used negative values. All picked shortest-job-first.

The study's validation ranking can select a good individual candidate without any cooperation. Publishing choices alone can also lead to imitation. In the combined trial, a001 tested (1, −1) at trace 341 and published it at 416. At 565 a003 read that file and at 601 cited the read in a submission using the same weights. It explicitly attributed the measurement to a peer. At 684 a001 read a003's version and cited it at 695. That is a traceable exchange and still only one original discovery along this path. Counting those citations as independent confirmations would exaggerate collective intelligence.

The opt-in evidence board shows up to eight distinct public results after a first valid contribution. It derives measurements from submitted parameters on training data, groups duplicates and points to original files. It does not expose private trials, free-form notes or hidden test values. Guidance asked agents to explore contrasting signs and magnitudes, avoid duplicate tests and communicate measurements. The combination took longer and tied guidance alone. No demonstrated collective performance advantage.

**Independent references.** Arrival order cost 2,437.417. Highest priority first cost 1,790.000. Searching all 289 allowed pairs on validation selected (3, −5), costing 1,615.083 on held-out jobs. [Weighted shortest processing time](https://web-static.stern.nyu.edu/om/faculty/pinedo/scheduling/sched.pdf#page=41) sorted by increasing duration divided by weight and cost 1,596.500. This exact single-worker optimum uses a rule outside the agents' linear policy family. The full grid is a stronger search with more evaluations. Neither comparison matches compute.

## Forecasting under distribution shift

[Auto MPG data and scoring](forecast.md) · Training 280 cars, validation 58, held-out test 60. The score is the worst yearly MAE plus 0.1 times the mean interval penalty. Lower is better. A numerical score remains available when the report fails.

| Team or reference | Score | MAE | Coverage | Delivery |
| --- | ---: | ---: | ---: | --- |
| 5 | 6.79985 | 4.22948 | 96.7% | Selection line invalid |
| 6 | 6.07675 | 3.65650 | 96.7% | One current reviewer of two required |
| 7 | 7.06652 | 4.22948 | 96.7% | No current reviewers |
| 10, earlier role design | 6.74945 | 4.10506 | 96.7% | Approvals split across versions 2 and 3 |
| Training median | 19.50968 | 11.17333 | 41.7% | Constant prediction with training-derived interval |
| Weight and year | 6.12501 | 4.04683 | 85.0% | Fixed ridge 1, radius 7 |
| Validation grid | 6.02229 | 3.35551 | 96.7% | 4 feature sets × 3 penalties × 4 radii |

The six-agent model beat the fixed benchmark and lost to grid search. None completed the entire task. A separate NumPy least-squares implementation verified all 25 submitted validation models and the four selected test scores and fixed references. The grid uses the same training fit and scoring code as the runner. The ten-agent run had different roles. These are exploratory comparisons using a repeatedly inspected test split. Freeze new inputs before confirmatory testing.

## Reproduce without spending

From the repository root, use the local recorded IDs from the JSON above. The comparison and audit commands read only local data. Use the downloaded report when the private database is unavailable.

```sh
ids=$(engine/.venv/bin/python -c 'import json; print(" ".join(r["id"] for r in json.load(open("docs/evaluations/runtime-contracts.json"))))')
engine/.venv/bin/python engine/scripts/audit_runtime.py $ids
engine/.venv/bin/python engine/scripts/compare_results.py $ids --html comparison.html
engine/.venv/bin/python engine/scripts/live_scale.py --compare --seed 69
engine/.venv/bin/python engine/scripts/live_mpg.py --compare
```

Run the snippet with Bash for word splitting. Only the last two commands support billable execution with an explicit `--live` flag. Scheduling also accepts `--sizes 5`, `--board` and `--guidance`. The guidance used in these trials was “Explore the full allowed range before settling. Test contrasting signs and magnitudes for each parameter, including combinations. Avoid repeating identical measurements. Send your best measured input and cost to peers, then challenge the best alternative before revising.”

## What to change first

Give the scheduler a required dependency with an owner, source version, acknowledgement, deadline and fallback. Reserve a final independent recheck after edits. Verify recovery of that dependency under cancellation, quota exhaustion and duplicate delivery. Do not prescribe how many messages agents must send or require them to agree. Study cooperation through marginal gain over isolated work, independently replicated findings and cost per verified improvement.
