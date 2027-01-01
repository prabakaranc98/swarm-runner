# Does the swarm multiply useful compute?

**1 January 2027 · Private engineering trial · Sonnet 5.6**

[Figure](collective-gain.png) · [Vector figure](collective-gain.svg) · [All 35 trial records](collective-gain.csv) · [Evaluation code](../../examples/audit_collective_gain.py)

![Completion by schedule, estimated cost per verified answer and the effect of earlier completion](collective-gain.png)

**For these small assignments, give one agent the complete input when allowed.** A swarm combined private evidence effectively, but both solo controls solved their assignments faster and more cheaply. The strongest reason to distribute this work is an access constraint. Larger problems with separable work may have different results.

## What counts as a multiplier?

Compare verified outcomes per dollar with a solo control, using the same input, acceptance test and spending ceiling. Include failed work in the cost. Track latency and peer contributions separately. A value above 1 would mean the swarm delivered more verified answers per estimated dollar. On the original trials the ratio was **0.085×**, calculated as (18 / $9.186830) divided by (2 / $0.086704). The reciprocal is 11.8× the cost per verified answer. Costs include the local reservation estimate for calls without usage. The result remains below 1 if those calls cost nothing.

The comparison measures the whole operating setup, including the cost of reconstructing fragmented information. The two solo controls saw every row in one document. Each swarm saw the same seven rows split across private documents, with one or two rows per agent. No independent control received all rows on every worker. This cannot isolate the causal value of communication or establish a general scaling law. Medians below use recorded elapsed times. Interruptions make the timing of affected cells unreliable.

## Experiment

Each run assigned seven crews to distinct sites. Minimize the slowest travel time, then total time. Supply a strictly worse feasible alternative, both sets of times and a reason. The grader recomputes the two assignments and compares the first against all 5,040 permutations. It checks that the reason is present. It does not grade the prose. A verified outcome requires a completed run, successful task flag, passing bytes and a matching archived version. An independently correct file can survive a failed run.

| Input | Optimal worst / total | Row-order greedy | Solo verified |
|---|---:|---:|---:|
| 941 | 13 / 53 | 13 / 53 | Yes |
| 953 | 11 / 47 | 15 / 50 | Yes |

Both instances were new to this comparison. Every run had a $0.57 estimated cap, 450,000 token budget, four turns per agent, 1,600 maximum output tokens per call and one attempt per request. Each agent had an individual document, private Python and memory, planning, work and inbox tools, shared files and a broadcast board. No assigned publisher, voting sequence or prescribed solution. The model chose its own actions. The configured call limit per turn was three per swarm agent and 18 for solo. The internal turn loop further limits solo work. These are equal dollar ceilings with different call opportunities. The two solo runs used only 11 calls combined. Up to three studies ran concurrently.

| Original policy | Correct files | Verified runs | Median seconds | Estimated cost per verified run |
|---|---:|---:|---:|---:|
| Solo | 2/2 | 2/2 | 14.98 | $0.043 |
| Synchronized rounds | 6/6 | 6/6 | 21.45 | $0.298 |
| Independent, maximum lead of two turns | 6/6 | 5/6 | 26.67 | $0.447 |
| Independent, wait before the last turn | 5/6 | 4/6 | 30.88 | $0.613 |
| Independent, unrestricted | 5/6 | 3/6 | 28.52 | $0.903 |

Each swarm row covers both inputs at 5, 6 and 7 agents once. Across those sizes, verified outcomes were 7/8, 6/8 and 5/8 respectively. The seven-agent synchronized run on 941 passed with seven uncertain calls. The two six-agent failures both lost their leases. Each cell has one observation. Keep scheduler selection configurable.

## What actually happened

- **Parallelism worked.** All 24 original swarms reached as many simultaneous provider transports as agents. No trace showed two overlapping turns for the same identity. This measures client-side concurrency.
- **The common goal reached agents.** For the 21 swarms with fully reported usage, the first answered system prompt contained the exact goal for 125 of 125 agents. Goal visibility was unmeasurable or incomplete on the three affected runs. No agent saved a formal plan through the plan tool. Other planning may have happened in messages or privately.
- **A message has several stages.** The original swarms sent 352 messages to 1,500 recipient slots. 1,210 slots had a prompt reference, 289 had no later prompt and one had neither finding. Of the 289, 164 arrived after the recipient's last main turn and 125 during an active turn. Only 70 deliveries were explicitly cited. The latest write in 21 of 24 trials linked to at least one peer via a cited message or shared read. A citation is evidence of attribution. It cannot establish that a message changed the decision.
- **Revision was weak.** All 23 saved original outputs had just one recorded version. In 941-5-free the file omitted expected total fields and its assignment scored 13 / 54 versus 13 / 53. Peers read the file, but the runtime rejected two writes against an unread version. Keep the version check. Test whether a writer can reopen, reconcile and retry before budget closure.
- **Communication can exhaust the budget.** In 941-7-barrier the swarm called inbox_read 38 times and never attempted a write. In 953-7-free and 953-7-barrier correct files survived budget exhaustion. The first launched eight additional calls after saving. The other saved at the limit with zero later calls. Earlier stopping cannot recover time spent before the first write.
- **Host interruptions remain a blocker.** The traces show two large wall-clock gaps. Independent execution uses renewable 30-second ownership leases. Five runs lost ownership across the original and repeat cohorts. Three of these retained correct files. The traces cannot establish the cause of the gaps. The engine now reports activation_ownership_lost separately, and the launcher stops new admissions on technical failure. Keep stale workers fenced. No automatic replay of uncertain provider calls was attempted.

## Change and matched repeats

The old runtime checked a document at a common progress boundary. With an explicit stop_when_valid contract, a successful tool action that can change a document or board now triggers a fresh check. It closes new admissions when the current output and any contribution requirement pass. Already admitted replies can finish. Another write triggers revalidation. A configured final writer, review or response protocol keeps its own decision point. The default stays off.

We repeated the nine independent cells of input 953. All nine originals produced correct files and seven completed successfully. Seven repeats produced correct files and six completed successfully. Three repeats lost their lease. **The full cohort does not demonstrate improved reliability.**

| Six pairs without interrupted repeats | Original | After change |
|---|---:|---:|
| Correct output | 6 | 6 |
| Verified completion | 4 | 6 |
| Calls dispatched after the last output write | 37 | 0 |
| Total provider calls | 292 | 259 |
| Estimated spend | $2.631 | $2.339 |
| Median elapsed seconds | 30.71 | 23.43 |
| Outputs with a recorded peer read of the final version | 5 | 0 |

The uninterrupted subset comprises 5-window, 6-window, 6-free and all three 7-agent independent schedules. This is a conditional diagnostic. Model sampling, execution order and host conditions changed between trials. A lower post-write call count is useful only when the grader is sufficient. Require substantive review for a deck, report or design. Early completion cannot validate a weak rubric.

## Visibility and recovery contracts

The network graph limits addressed delivery. A study can still offer global channels. A claim is a public reservation. An explicit private claim now fails. A work board tracks revisions and ownership for agents with access. Shared file metadata is globally visible. Disabling the project summary leaves those channels available. Set share_search_results to false to suppress automatic query listings and hit files. The search service still receives the query, the operator retains traces and agents can explicitly share findings. This is not a guarantee of local-only interaction.

Private journal lookup now requires an exact case-insensitive key. A passing mention cannot create a false decision receipt. Public recaps count shared paths and swarm-wide messages only. Blog metrics leave factual accuracy unverified. Operator traces retain private activity. Legacy checkpoints default to automatic search publication, but recovery still refuses a changed capability fingerprint, including an older claim or search contract. Resume with the matching installed version.

## Reproduce privately

Run from the repository root with the engine environment. The first command previews the original plan. The second rechecks existing private recordings and prints only aggregate fields. The tracked CSV is sufficient for comparing outcomes without the private directories.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/collective_gain.py
PYTHONPATH=engine engine/.venv/bin/python examples/audit_collective_gain.py
```

The initial plan split between v1 and v2 after the first interruption. completion and completion-rest contain the repeats. Only previously unstarted cells moved to the next directory. The audit checks stored evidence and audiences, run settings, reported model, receipt, file hashes and archived versions. It uses the original directory layout. Running new trials needs the explicit live flag and fresh directories. Comparing two revisions requires recording each on its corresponding code version.

**Accounting.** The 35 trials recorded $11.996294 plus $0.709602 reserved for 29 calls without usage. Charging the full $0.57 allocation for every affected run gives $13.682802 against the new $15 allowance. These are local estimates, without invoice reconciliation. The earlier, separate five-agent assignment cost $0.336300 against the prior $1.04 allocation. It passed the 120-permutation check, cited all four peers and had four peer readers of the final file. It used a different problem and is excluded from the multiplier.

## Next decision

Test a problem where distributed work can add information beyond one context window. Compare solo, independent parallel attempts with fixed selection, and a communicating swarm at matched total cost. Cross full versus partitioned evidence. Score a held-out result and replay a deliberately conflicting revision. Require a measurable improvement in quality, time or successful work per dollar before increasing the default width. Keep external connectors secondary.
