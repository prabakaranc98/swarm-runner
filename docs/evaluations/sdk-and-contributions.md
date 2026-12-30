# Can a new experiment finish a task?

30 December 2026 · [Quickstart](../../examples/README.md) · [Design research](../swarm-architecture-patterns.md) · [Release gates](../release-plan.md)

**A real correction reached a saved file in the third trial.** In the first trial the team reached the same conclusion in conversation and failed the objective. Counting messages or agreement would have missed this failure.

## Installed SDK trial

The earlier wheel omitted the three Auto MPG splits and initially pointed run data into the installation tree. The private 0.4.0a1 wheel includes the three datasets, attribution, planner JS and CSS. Installed in a separate Python 3.13.7 virtual environment outside the checkout. Dependency check and isolated `python -I` offline checks passed. The custom programme study uses only public SDK imports. No edits to the built-in study catalogue were needed.

The team selected three non-overlapping sessions from seven options. The custom scoring tool was granted privately to all three agents. Only Luna could write the output. Flash and Nano could read, score and message. The grader independently enumerated all 35 triples. A separate check for repeated occupied hours found eight feasible triples, with a unique optimum B, C, E at 27 and runner-up A, D, F at 26. The agents chose their own actions and text.

| Trial | Shared scores in order | Model replies, Luna / Flash / Nano | Successful score calls | Messages | Tokens | Estimated USD | End |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Original | 23 | 16 / 17 / 10 | 30 | 8 | 67,675 | 0.016855 | Invalid file |
| Revised instructions and measurement recall | 23 → 27 | 12 / 17 / 18 | 38 | 12 | 75,176 | 0.017080 | Rounds complete |
| Added opt-in validation at round boundaries | 26 → 26 → 27 | 12 / 17 / 17 | 34 | 7 | 74,321 | 0.016743 | Artifact validated |

**Original** `02d18240b78a42ebb1e31d2b9ddadee4`. Both reviewers sent the optimum. At turn `2.a000.7` the writer scored and announced the correct alternative. It passed on the next call. The final prompt included the failing check, two remaining tool actions and a score of 27 without the input that produced it. The common goal was visible. The gap was between recognizing a defect and replacing the draft.

**Revised** `fb617234c9b54a72a68829935d4297cb`. Pending writers saw compact input/result pairs, role-appropriate guidance and a reminder to save. The second write passed in round one. Another 31 generation dispatches started after that write. The writer did not cite a peer in either write. The source of the improvement cannot be inferred.

**Validation enabled** `eab9b45eb0554e3a83e7839db419370d`. Nano identified the exact version and supplied a higher-scoring feasible alternative. Message `2e4b01a897e74d4a8f605d3f54e22486` appeared in the writer's fitted prompts `2.a000.1` and `2.a000.2`. The third saved version, written on the second of these calls, cited that same message. The final grader passed. This documents a handoff and an attributed revision. The check passed only in the last scheduled round, so this trial demonstrates no saved round.

**Limitations.** These are sequential debugging trials on a small task. Prompt and memory changes were bundled. They do not establish generalization or causal impact. The explanation check enforces length, not the correctness of the prose. Actual model replies ranged from 43 to 47 versus 18 previewed. The planning estimate of $0.015419 per run understated actual local costs. Each run had a separate $0.15 cap. Repeated scores remain a measurable problem. The raw SDK database is separate from the dashboard. Keep it private.

## Ten-agent scheduling trials

Each team ran two independent activations per agent with ten slots. Roster of four Luna, three Flash, two Nano and one Mistral Large. Controls had no contributor minimum. Treatments required valid submissions from all ten scheduled writers. The runner checked author, current ledger identity and study format. All four completed. Each reached ten simultaneous model invocations and zero overlapping turns for the same agent.

| Seed and result | Valid | Distinct weight pairs | Tested before final write | Read peer before write | Cited peer read | Messages | Held-out cost ↓ | Seconds | USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [67 control](http://127.0.0.1:4317/runs/f20298320c314c83b6c1b749b59ad336#artifacts) | 10 | 4 | 10 | 5 | 1 | 3 | 1494.500 | 77.3 | 0.06881 |
| [67 minimum 10](http://127.0.0.1:4317/runs/05822236a8cb443ea82a15850853123d#artifacts) | 10 | 6 | 10 | 3 | 0 | 3 | 1494.500 | 66.0 | 0.06100 |
| [68 control](http://127.0.0.1:4317/runs/ca136d9eacd94415a456b7ca417a721d#artifacts) | 10 | 5 | 9 | 7 | 1 | 2 | 1311.917 | 78.7 | 0.06999 |
| [68 minimum 10](http://127.0.0.1:4317/runs/7a689d29a0624541992db79b3ff8c344#artifacts) | 10 | 4 | 10 | 2 | 1 | 1 | 1305.750 | 62.5 | 0.06616 |

39 of 40 writers had scored their exact final pair before publishing it. 17 read another author's shared file before their final write and had a corresponding prompt reference somewhere in the run. Three cited such a read in the final write. These counts exclude message-only collaboration. Distinct pairs can implement the same order. The unchanged training and validation sets make these related comparisons. Only the held-out jobs changed by seed. Reference costs were 2442.333 and 2194.333 respectively. Controls already reached full participation. Keep the threshold optional. It cannot prove contribution quality or a benefit from collaboration.

The independent code review found that a permission count overestimated eligible writers under sparse scheduling and that older recovery records lacked the new optional setting. Both cases were reproduced, fixed and covered with regression checks. Large independent worker pools and provider-wide fairness remain open.

Recompute from the local dashboard database without a model call from the repository root.

```sh
PYTHONPATH=engine engine/.venv/bin/python engine/scripts/dispatch_audit.py \
  f20298320c314c83b6c1b749b59ad336 05822236a8cb443ea82a15850853123d \
  ca136d9eacd94415a456b7ca417a721d 7a689d29a0624541992db79b3ff8c344
```

Total local estimate for these seven live trials was $0.31664. No cost estimate here is a provider invoice.
