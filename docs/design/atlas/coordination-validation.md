# Who still has a turn?

**Keep the runtime independent of the coordination pattern.** Agents choose when to speak, delegate, revise or decline. The swarm harness specifies who may exchange information and how far ahead peers can run. The runtime enforces the configured limits, records what happened and preserves private state across turns. One shared objective can support different audiences and different schedules.

[Architecture](README.md) · [Visibility research](coordination-research.md) · [External workflows](interop-research.md) · [Master checklist](../../master-checklist.md)

## What failed

An addressed invitation reached the right inbox, yet its text reappeared in a later swarm-wide summary. The same route exposed handoff text and private filenames. A separate failure occurred when messages arrived after the recipients had finished working. These require different fixes.

| Question | Responsible module | Evidence |
| --- | --- | --- |
| Who gets the message? | [Collaboration transport](../../../engine/swarm_lab/harness/collaboration.py) | Recipient identities and mailbox entries |
| What may appear in a common summary? | [Recap projection](../../../engine/swarm_lab/harness/recap.py) | Shared file scope and selected activity totals |
| Which turns may start now? | [Independent scheduler](../../../engine/swarm_lab/harness/study_scheduler.py) | Committed positions and the next scheduled tick for each agent |
| Did the message appear in a prompt? | [Communication audit](../../../engine/swarm_lab/harness/communication_audit.py) | Message ID, recipient and fitted prompt receipt |
| Did the recipient use the work? | [Handoff and revision checks](../../../engine/swarm_lab/harness/change_audit.py) | Read, acknowledgement, cited write and current version where available |

A broadcast can reach several agents, so count deliveries per recipient. A model may receive a message without agreeing with it. A completion notice might require no reply. Judge whether work improved from the output and its evidence.

## Twelve archived five-agent runs

All runs used the same library guide exercise. The first two rows are the [paired scheduling study](../../evaluations/releases/2c6bf9f.md). The last two are a [separate comparison](../../evaluations/releases/da496db.md). Each row covers three runs. The replay used existing provider recordings. It made no new model calls.

| Schedule | Deliveries | In prompt | No later prompt after last recorded main turn | No later prompt during an active main turn | Completed and passed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Synchronized rounds | 69 | 69 | 0 | 0 | 3/3 |
| Independent | 97 | 75 | 18 | 4 | 2/3 |
| Independent control | 115 | 95 | 14 | 6 | 2/3 |
| Final barrier, closing guidance and reply cap | 96 | 68 | 22 | 6 | 3/3 |
| **Total** | **377** | **307** | **54** | **16** | **10/12** |

In one independent run, four agents had finished all three turns while the fifth was still in its first. All 13 deliveries missing a later prompt were addressed to agents who had finished. The run passed its output check. A passing grade alone would have hidden this timing problem.

The combined intervention preserved an opportunity for earlier messages but concentrated late traffic in the last turn. It changed several variables together. These runs cannot establish that synchronization improves creative quality, that all late messages mattered, or that one scheduler is universally better.

## What changed

**Visibility.** Common recaps use explicitly shared writer records. They retain per-agent activity summaries and aggregate counts, excluding meeting text, handoff text, private paths and unverified historical disagreement excerpts. Identical display paths in different scopes stay separate. Recovery rebuilds a live follow-up recap inside the protected phase instead of trusting saved text. The [regression tests](../../../engine/tests/test_board_run_fixes.py) check the excluded agent’s full prompts and the shared recap, alongside the intended recipient and a public artifact. Existing stored files and operator logs remain unchanged. Strict locality studies must also control public search results, file publication, activity summaries and work boards.

**Timing.** The SDK now returns three additional counters at run, recipient and message level. For each tagged delivery with no later recipient prompt, `tagged_late_after_main` means the recipient’s last recorded main transition was a finish before the send. `tagged_late_during_main` requires a matching start or resumption and terminal event around the send. `tagged_late_unknown` covers incomplete or ambiguous evidence. These describe the recorded history. Run the audit on a closed run to avoid counting work still in progress.

**Scheduling.** A new optional `max_turn_lead` controls the number of consecutive scheduled tick numbers eligible at once, starting at the earliest pending tick. With a limit of 2, peers may start turns 1 and 2 while another agent is still on turn 1. Turn 3 waits until every scheduled turn 1 has settled. A limit of 1 keeps one tick eligible at a time. Omit the option for the original independent behavior. Empty slots in sparse plans require no activations. The final barrier can additionally hold back the last turn. Neither option adds turns or changes token and spending limits.

~~~python
from swarm_lab import sdk

plan = sdk.preview(
    experiment="dispatch_search", provider="anthropic", model="claude-sonnet-5-6",
    n_agents=5, rounds=5, scheduling="independent", max_turn_lead=2,
    budget_usd=0.50,
)
~~~

This preview makes no provider calls. The scheduler reconstructs eligibility from committed positions after a restart. A waiting agent can slow the swarm if its dependency lies outside the window. Bounded schedules therefore require finite wait deadlines. The built-in work board already supplies one. A stop or budget limit can still end a run before another prompt.

## Next experiment and release gate

1. Compare unrestricted independent scheduling, a two-tick window, a final barrier alone and synchronized rounds. Use at least five turns to distinguish these policies. Hold the reply limit, objective, input, model, tools, grader and spending ceiling fixed. Counterbalance the run order and repeat with five, six and seven agents.
2. Test a knowledge task requiring a revision after new evidence, and a search task with a held-out score. Compare against one agent at equal total allowance. Record late deliveries separately from messages omitted from a later prompt. Verify the revision, output quality, elapsed time, token use, duplicate work and open commitments. Keep failed and budget-stopped runs in the results.
3. Compare directed exchange, shared records and both together under a fixed scheduler. Audit every automatic publication path before calling a condition local. Keep the window experimental until matched live runs show benefit at an acceptable latency and budget.
4. Use one study as the external workflow step. Require durable request identity, cancellation and replay tests before paid retries. Keep framework packages optional.

## Repeat the checks

Run from the repository root. The archive test needs the original private databases for all four groups. Omit the environment variable if they are unavailable. The other tests cover scheduler mechanics and scope independently of model behavior.

~~~sh
cd engine
SWARM_RECHECK_ROOT=../.swarm-lab .venv/bin/python -m pytest -q \
  tests/test_delivery_timing.py tests/test_scheduler.py tests/test_board_run_fixes.py \
  tests/test_sdk.py tests/test_work_board.py tests/test_study_recovery.py
~~~

## Review record

The read-only review against `b10f296` found three edge cases. A resumed follow-up could rebuild its summary before the runtime protected its checkpoint. Rebuilding now happens inside the first remaining follow-up turn batch, after the phase is fenced. A private report and a published report with identical display paths could obscure one another. Writer attribution now includes scope. Finally, a custom wait with no deadline could indefinitely block the peer that produces the wake signal. The bounded scheduler now rejects that wait. Tests cover expiry, invalid waits, stopping, sparse recovery and identical display paths. The existing process-loss tests cover phase recovery. Historical provider prompts and previously published files were left intact.

The [twelve-run replay](../../../engine/tests/test_delivery_timing.py) asserts the counts in each row. The [scheduling tests](../../../engine/tests/test_scheduler.py) exercise admission mechanically with controlled turn handlers. They do not measure model decisions. The [optional framework checks](interop-research.md) exercise preflight and archived tool recovery. No external workflow launched a paid swarm in this evaluation.
