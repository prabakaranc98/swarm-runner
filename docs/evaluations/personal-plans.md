# Private plans, shared evidence and draft ownership

December 30, 2026 · [Run aggregates](live-personal-plans.json) · [Design review](../review/general-purpose.md) · [Memory and handoffs](memory.md)

## What went wrong

The [four-round newsletter](http://127.0.0.1:4317/runs/fba935f3d3c14727a000dd886f251515#work) failed with a missing shop-owner edition. The assigned Luna agent, a002, had write access and returned 11 parseable replies. It claimed the file, announced drafting at events 71 and 284, and passed both times. No draft appeared. At event 509 the scheduler classified every eligible non-author as a reviewer. It closed editing for the missing draft's lead. The fallback writer a000 tried to read the absent file at event 894, inspected other work and passed at 915. The correction prompt had asked for a read before revision even for absent files.

The scheduler now keeps a writable turn for a scheduled, eligible public lead while its draft is missing. The prompt distinguishes creation from revision. A later correction prioritizes a declared lead when available, then balances unassigned work across eligible writers. An existing author's work stays with that author. These rules use the study's declared paths and grants. They never infer ownership from role text or file names. Trace replay checks the original split with the same speakers. The CSV contract tests cover reversed checklist order, an observer, an unavailable lead and a different actual author.

## What the models did

Each run used OpenAI GPT-6 Luna and Mistral 5 Flash, 5 Nano and Large. Model identities come from settled calls. The host supplied tools, briefs and criteria. The models chose their actions.

| Trial | Saved revisions | Linked to files | Shown later | Stale warnings | Refreshed | Outcome |
|---|---:|---:|---:|---:|---:|---|
| [Optional plan, ten agents](http://127.0.0.1:4317/runs/fba935f3d3c14727a000dd886f251515#work) | 1 | 0 | 1 | 0 | 0 | One draft missing |
| [Five reviewers asked to link evidence](http://127.0.0.1:4317/runs/53316bd35058476f84f2ec645b84c897#work) | 18 | 15 | 10 | 3 | 3 | Four files delivered, review limit reached |
| [Independent optimization, four agents](http://127.0.0.1:4317/runs/f651d747acab4bcc9fee8c988481793a#work) | 4 | 3 | 1 | 2 | 1 | Lower held-out cost |
| [Four-round repeat](http://127.0.0.1:4317/runs/af5acc7f9c9449308a1f1e4f7ba55741#work) | 2 | 0 | 2 | 0 | 0 | All drafts present in round one, review limit reached |

These four trials consumed 2,077,512 reported tokens across all agents and calls at an estimated $0.6415. Direct API probes are excluded. No Firecrawl calls were used.

**Repeat.** The student writer submitted 212 and 206 words at traces 1405 and 1454. Both exceeded the 180-word maximum. The runtime retained the earlier 175-word version. The first rejection was present at prompt event 878 and gone after an intervening read at prompt 888. The limit itself was still visible. Review prompts now retain a bounded reminder of an earlier unresolved submission error within the turn. Replay verifies the reminder survives those reads. Its effect on live behavior is untested. The final pitch needed review, the student and owner editions still had objections, and the teacher edition was approved.

**Evidence.** In the five-round newsletter a000 rewrote the pitch at trace 889. Agents a009 and a005 reopened that version at 948 and 986, then replaced plans at 1020 and 1051. The shop-owner revision at 1640 exceeded the 180-word maximum by 22 words and was rejected. Four reviewers still requested changes on the earlier file. The teacher edition needed another review. The team accepted and cited one private handoff. The first trial also accepted a handoff but had no recorded citation. These are distinct measurements.

**Transfer.** On the optimization task, a002 linked a plan to a001's policy at trace 240. Agent a001 rewrote it at 281 and 535. Agent a002 updated the plan at 686. Three agents submitted candidate files. The validation winner was a001 with weights (1, −2). Recomputing on 12 held-out cases for seed 29 gave 1,560.667 versus 2,449.833 with weights (0, 0), a 36.3% reduction in weighted completion cost. The study does not compare against an optimal solver or a solo agent.

**Scheduling.** The independent run completed 12 activations with a peak of four simultaneous model calls and 72.2% slot occupancy. The first two newsletter trials each peaked at ten calls with 29.9% and 32.7% occupancy. Round barriers, staged reviews and different tasks limit comparisons. Some runs overlapped in wall time. There were no same-agent overlaps in these trials.

## What the runtime guarantees

Grant `plan_update` to selected agents in an action-loop study. Each agent gets one replaceable, revision-checked record alongside its journal. The objective, open question and next action each allow up to 160 characters. An agent can link up to four shared paths or retire its plan. No timer, idle model or automatic rewrite is involved.

The host checks linked versions against prior reads that returned content. A read requested in the same reply cannot justify the update. Changed sources cause a warning in place of the plan at the next context build. To update, the agent must reopen changed versions. To discard old links, it must retire the record. Context fitting preserves the rest of the prompt and omits an entire plan if necessary. A file can still change during inference. Ordinary journal notes and unlinked plans have no such invalidation.

In **Who did what → Prompts and memory**, later display and stale warnings each count distinct revisions per agent. A revision can appear in both columns. Refresh means a successful update after evidence changed. The aggregate table exposes no plan text. Local prompts and tool logs can contain it. A recorded read can cover a single page. No metric establishes comprehension or sound judgment.

**Limits.** The optional trial predates the final prompt fitting and review grants. The linked trial also changed goals and round count. The repeat produced the missing draft at trace 86, before the affected scheduling decision. Only replay and contract tests exercise that specific branch. Later standalone grant and routing refinements were checked locally. No result isolates a causal benefit of plans.

## Reproduce from the repository root

The first two commands validate without spending. Append `--live` to a study command only for a new billable run with configured providers. For the optional four-round variant, replace `newsletter-linked-plans.json` with `newsletter-handoff.json`. The remaining commands need the original local database.

```sh
PY=engine/.venv/bin/python
"$PY" engine/scripts/live_study.py docs/evaluations/dispatch-plans.json
"$PY" engine/scripts/live_newsletter.py --focus-work --concurrency 10 --repair-rounds 1 --dispute-panel-size 2 --pace-tokens --file-leads docs/evaluations/newsletter-leads.json --fresh-board --plan docs/evaluations/newsletter-linked-plans.json --personal-plan
"$PY" engine/scripts/live_report.py --since-run fba935f3d3c14727a000dd886f251515 --through-run af5acc7f9c9449308a1f1e4f7ba55741
export SWARM_PLAN_IDS="fba935f3d3c14727a000dd886f251515 53316bd35058476f84f2ec645b84c897 f651d747acab4bcc9fee8c988481793a af5acc7f9c9449308a1f1e4f7ba55741"
export SWARM_MISSING_LEAD_IDS=fba935f3d3c14727a000dd886f251515
export SWARM_REJECTION_IDS=af5acc7f9c9449308a1f1e4f7ba55741
export SWARM_REPLAY_IDS="fba935f3d3c14727a000dd886f251515 53316bd35058476f84f2ec645b84c897 af5acc7f9c9449308a1f1e4f7ba55741"
(cd engine && .venv/bin/python -m pytest -q tests/test_personal_plan.py tests/test_repair.py tests/test_live_study.py tests/test_repair_replay.py)
```
