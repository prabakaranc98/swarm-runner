# Where the team stopped

Local Sonnet 5.6 campaign, December 30, 2026. Real provider runs. No scripted agents or replacement files. [Operator replay](http://127.0.0.1:4317/campaigns) · [Team design](../meta-harness.md)

## Reconstruct the library run

Five agents chose their own roles. The scheduler reached five simultaneous calls with 66.1% turn slot occupancy. Every one of 29 recipient deliveries appeared in full in a prompt. This is evidence of visibility only.

| Trace sequence | What happened |
| --- | --- |
| 24–59 | Five distinct tickets for guide.md were posted before the first claim. |
| 66, 73 | a000 claimed #3 and a004 claimed #2. Both were valid under per-ticket revision checks. |
| 106, 142 | a004 inspected the board, released #2 and acknowledged a000 as writer. |
| 231 | With no file available, a002 claimed #5 as a fallback. #3 was still held. |
| 295–319 | a000 failed to read the missing guide. Others inspected the workspace and board. The budget ended with three open, two claimed and zero completed items. |

The agents did negotiate. Five of a000's attempts to submit a write were cut off. Across the team, 14 of 40 replies reached the 1,100-token output cap with incomplete actions containing fs_write. Zero writes executed. An incomplete provider reply cannot safely authorize a partial write. The original tool grants also excluded private assembly. More messages alone would not repair this failure.

After this trace, the board gained optional target_path conflict handling. Prompts now expose the reply limit and give a smaller recovery target. The delegation example grants private assembly and publication. These changes passed mechanical checks. Their impact on live completion remains unmeasured. Preserve the original plan.json when reproducing the old condition.

## Outcomes and controls

| Condition | Observation | Interpretation |
| --- | --- | --- |
| Procurement, 12 matched cells | Two input sets × 5, 6, 7 agents × project view off/on. All reached the requested peak. Zero overlapping turns for the same agent. Zero completed runs. | Six saved orders, five numerically optimal, one $1 above optimum. A saved answer and a successful workflow are different measures. |
| Repaired five-agent procurement pair | Both completed with 147 units at $210 and independent approval. Retention off/on gave 57/49 calls, 20/0 inbox reads, 46/62 and 57/61 full deliveries. | No work-board calls in either. The writer saw all four specialist senders together in both. One pair cannot estimate causality. |
| Scheduling | Both scored 1325.75 against 2212.583 in arrival order and 1298.25 with the exact ratio rule. Repeated trials were 66/86 and 46/63. | Both matched the validation grid. Trial disclosure reduced total searches in this pair without improving held-out quality. |
| Auto MPG | Held-out scores of 5.36602 and 5.63634, below the 6.12501 baseline and the 6.02229 validation-selected reference. | Lower is better. Disclosure coincided with a worse score. Repeats rose from 3/20 to 6/23. |
| Newsletter | Seven agents produced four drafts. A pitch revision invalidated dependent checks. The token budget expired before acceptance. A separate five-agent run earned peer acceptance on four files. | Team size, draft schedule, token allowance and briefing all changed. No causal claim about size or audience satisfaction. |

The original procurement setup omitted work_list and work_update from the grants. The project view toggle tested shared progress under those restrictions. It did not test task-board adoption. The first 12 runs had 112 truncated action replies. Four runs failed on missing outputs, four exhausted budgets and four hit a final-check observer bug before review. We fixed the observer and retained the failure records. Four separate rechecks yielded one uncertain and three invalid responses. They do not count as completed runs. The later pair increased reply and input headroom, expanded permissions and revised the brief. Only retention differed within that pair.

The enumerator separately verifies quantities, capacity, fees, totals and tie-breaking. Its minimum explanation length cannot validate reasoning. Final review is a diagnostic, may return uncertainty and can see the goal, brief and submitted file, without private supplier documents. The SDK carry-forward helper requires task success and, where configured, an approved final check. An older budget-exhausted run recorded a true task metric. New runs suppress that false positive and the dashboard preserves its real status.

## Accounting and reproduction

The index includes 21 non-interrupted runs and three interrupted attempts. Of 1,467 recipient deliveries, 1,230 were presented in full and 217 had no later recipient prompt. A total of 38 deliveries were cited in writes. Broadcasts count once per recipient. No explicit file handoffs were recorded. Direct shared reads and writes are another coordination route.

| Allocation | Estimate including outstanding reservations |
| --- | ---: |
| Procurement, interrupted attempts, separate checks, two board trials and library | $8.853784 / $9 |
| Scheduling, prediction and two newsletter trials | $5.545420 / $6 |
| Total | $14.399204 / $15 |

Settled local estimate $14.267590 includes the four separate checks. Eight calls from interrupted processes have $0.131614 reserved with unknown actual billing. These figures exclude historical spending before this campaign.

Run the offline audit from the repository root with the operator's local records.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/campaign_audit.py
PYTHONPATH=engine engine/.venv/bin/python engine/scripts/audit_runtime.py --db .swarm-lab/delegation/library/runs.sqlite e5fc1796c6934fe4a7a805b4a50c298c
```

For the next comparison, change one mechanism per pair. First compare matched output limits and assembly grants on the same short document. Then compare targeted versus untargeted claims. Measure time to first verified write, duplicate active owners, invalid replies, completion and review before spending. Reserve finishing capacity explicitly. Compare dynamic and fixed teams only after the delivery path is reliable. Use multiple seeds and a blinded evaluator.
