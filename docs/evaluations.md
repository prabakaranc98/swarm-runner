# Testing, evaluation and behavioral evidence

[First release guide, primitive inventory, experiments and results](release.md)

Use separate checks for runtime correctness, information flow, artifact
quality, and observed behavior. Passing one does not imply the others.

Earlier results in [refactor verification](evaluations/verification.md).
Fresh experiments: [mock and authorized live smoke findings](evaluations/smoke-findings.md).

## Three teamwork studies

The capstone, mobile planner, and lunchbox studies ran at populations of one,
two, and three with both schedulers. All 18 eight-tick cases completed. At
three ticks, all six planner cases completed. For the capstone and lunchbox,
one- and two-agent cases did not finish the required artifacts. The three-agent
capstone completed in both modes. Both three-agent lunchbox samples in the
matrix produced a design note and reached the artifact gate without a wireframe.
The matrix ran up to three cases concurrently.

Six isolated repetitions at three agents and three ticks per scheduling mode
used the same seed and alternated mode order. Independent scheduling completed
all six. Each synchronized case produced a design note and ran out of ticks
before publishing the view. In each completed independent case, one agent
published the note and a peer published the wireframe during its third local
tick. The concurrent matrix included an independent failure with the same seed.
These are timing-sensitive results from the scripted fixture.
[Isolated lunchbox repetitions](evaluations/short-lunchbox-repeats.json).

The eight-tick outputs included a Marp deck, a validated planner app, and a
lunchbox design note and graphical view. The capstone's blog tick generated
a trace recap. All scheduled turns settled within the configured concurrency
of two. The matrix records per-case tool receipts, effect states, shared-file
reads, messages, turn timings, and artifact hashes. One scripted sample per condition
checks the runtime and artifacts. Live cooperation and production throughput
require separate measurements. [Case-level evidence](evaluations/teamwork-matrix.json).

One later eight-tick independent lunchbox run (`355bdd1b69b6485195efded77fa51bce`)
shows the shared-file sequence. At tick 2, `a000` published `notes/brief.md`
(event 46). At tick 3, `a001` read the brief and published `design.md` (events
92 and 100), then `a002` read the design and published `lunchbox.html` (events
120 and 126). The required artifact passed the validator. The read results
carry the author, file version, write ID, and read reference.

Run both horizons from the repository root with a configured Python environment.

```sh
PYTHONPATH=engine engine/.venv/bin/python engine/scripts/smoke_campaign.py --mode mock --teamwork-matrix
PYTHONPATH=engine engine/.venv/bin/python engine/scripts/smoke_campaign.py --mode mock --teamwork-matrix --teamwork-rounds 3
```

### Agent-authored work requests

A local provider fixture uses the same policy for both agents. The first
posts a request. The second discovers it in its turn context, reads its
details, claims the current revision and completes it with a versioned
shared artifact. Both schedulers passed this check for the capstone, mobile
planner and lunchbox. The work item's recorded state moves from open to
claimed to done. Each study also passed its required-artifact gate. A
separate planner process-loss check resumes after an acknowledged proposal
and preserves one board item, one file write and one publication.

The SQLite board test with 100 identities and eight concurrent writers
created 1,000 items and committed 2,504 operations in 4.49 seconds on the
local development machine. The workload selected 496 claimed and 504 open
items through pagination, and `PRAGMA integrity_check` passed. It measures
board writes, claim transitions, and bounded context reads. The workload
uses no model generation, network calls, or scheduler turns.

A Chrome production smoke at 390 px inspected the completed planner item
and its shared `planner.json` version under **Observability**. The run
record (`a892a767e6684e61836191c28fd947e6`) contained three work update receipts.
The same-model comparison with and without board tools is still unmeasured.

### Independent work waits

The scripted capstone, planner, and lunchbox each used two agents and one
worker slot. The proposer yielded its first step while waiting on revision 1.
A peer took the released slot and claimed the item. Revision 2 reactivated
the proposer, which read the current board. The peer completed the item and
the study's artifact gate passed. Tests also verified an idle deadline, a stop
while all agents were waiting, and a signal arriving before wait registration.

Process-loss tests resumed both an acknowledged wait request and a settled
wait. Each resumed run reported one wait, one board wake, and a validated
artifact. In the planner's action protocol, killing the process either before
or after the wake notification also resumed successfully. The operation
recorded two dispatches with one ID, one board claim, one visible tool result,
and one provider call for the shared reply. An interruption after writing the
tool result and before acknowledgement still required review.

## Automated correctness

From the repository root, with a configured development environment:

```sh
OPENAI_API_KEY='' MISTRAL_API_KEY='' engine/.venv/bin/python -m pytest engine/tests
npm run lint
npx tsc --noEmit
npm run build
```

The regression suite retains provider accounting, action parsing, claims,
stale writes, handoff/read/write references, canonical artifacts and read-only
replay checks. New tests cover independent progress, per-agent ordering,
concurrency at 100 agents, stop checks after queueing, active/queued cancellation,
failed persistence, addressed message isolation, bounded inboxes, reopening
private journal context, startup registration and missing historical telemetry.

The board dependency fixture uses the same context-driven policy for all
agents. Each begins with a private input; file listings cue publication and
reads. Only tool-read results expose values. The final result must change when
one input changes; withholding that input must prevent completion. Both
scheduling modes must pass. This proves the information-flow contract against
a deterministic fixture, not that a model independently learned to cooperate.

### Peer inputs in shared artifacts

Under **Analysis**, a file evidence path shows the peer's shared write or
handoff, the later read of that exact version, and the shared write that
cites the read receipt. The report also follows an unchanged private draft
through publication. Each shared write counts once, with a separate count
for writes matching the finalized artifacts. The trace records declared use.
Use perturbation and withholding tests to establish that a result actually
depends on a given input.

The eight-step campaign records this evidence and available draft checks
with each teamwork run. Older runs can be reanalyzed using their stored
receipts. Finalized artifact attribution requires a saved version identity.

## Private storage for enrolled agents

The normal planner runner also exercised 100 enrolled agents for two local
steps with a four-turn concurrency cap. With round-robin participation, two
agents started in each scheduling mode. The completed runs had two private
SQLite stores and two journals. With every agent participating in independent
mode, the runner finished 200 turns and opened at most four private SQLite
connections at once. The tests observed connections across dispatches,
including release before the next turn and reopen with the existing state.
These runs used scripted replies.

The original localhost sparse run reports two finished turns, one peak
concurrent turn, and 198 skipped assignments. With the current participation
plan, the same run reserved two durable activations instead of 200. Its
planner JSON was byte-for-byte identical. The dashboard shows two started
agents, two finished turns and 198 unassigned slots.

The subsequent local HTTP smoke used 1,000 planner agents. A two-step
round-robin broadcast run started two agents and made two private stores.
A one-step ring run started every agent and finished 1,000 turns with eight
concurrent slots. Both published valid planner JSON. The dashboard response
was 2.2 MB and 3.6 MB respectively, compared with 14.4 MB and 24.0 MB from
the existing summary endpoint. These are short runs using scripted replies.

## Repeatable synthetic runtime evaluation

From `engine/`:

```sh
OPENAI_API_KEY='' MISTRAL_API_KEY='' python -m swarm_lab.evaluate_runtime \
  --agents 10 20 100 --concurrency 8 --ticks 4 --repeats 3 \
  --output ../docs/evaluations/runtime-baseline.json
```

This runs both scheduling modes with the same ring-message workload, alternating
condition order between repetitions. Every case asserts full turn/message
counts, per-agent completion, concurrency bounds, bounded retained inboxes and
settled workers. Reports include raw samples, timings, peak traced allocations,
environment and source hashes. Allocation tracing includes worker setup and
execution, but is not process RSS; timing includes its overhead.

This benchmark excludes providers, filesystem tools, SQLite, replay generation
and browsers. Its throughput must not be presented as end-to-end swarm
performance. Run API smoke tests across all registered studies separately.

## Durable activation and recovery

The capstone, planner, and lunchbox crash tests start the normal study runner
in subprocesses, kill them after a sealed independent checkpoint, and resume
through the API. They compare artifact bytes and final budgets against
uninterrupted controls and verify the original run IDs and unique turn IDs.
An interruption during an unacknowledged effect retains the available evidence
and returns HTTP 409 on resume. [Study recovery verification](evaluations/verification.md#study-recovery-verification).

The capstone, planner and lunchbox also resume inside a sole begun action-protocol turn
after a saved provider reply or acknowledged write. The crash tests retain the
original run ID, artifact, and accounted usage without reissuing the settled
call or write. Chrome exercised the same resume path through the production
run page. A peer beginning work makes the saved cursor stale. A crash inside a
file effect requires reconciliation. [Saved action verification](evaluations/verification.md#saved-action-recovery-verification).

The independent capstone also resumes from a completed main phase,
between blog rounds, before and between critique cycles, and before
finalization. Subprocess tests compare the resulting slide and blog files,
budget, mentor reports, and memory summaries with uninterrupted runs. A
hosted-provider adapter fixture verifies that an already settled critique
keeps its original attempt and token charge. A crash inside a synchronized
blog round or critique cycle returns HTTP 409.

The effect-journal tests kill one process inside a fixture provider invocation
and another after a planner publish but before its receipt. The effects API
retains the verified provider reservation and the open publish intent. Both
runs require review. A separate crash before dispatch resumes and runs each
assignment once. A crash before atomic file replacement preserves the old
artifact bytes and write ID. An MCP timeout uses a local stub and remains
visible as an unknown outcome even after the planner finishes.

Chrome covered the production run page's receipt link and Resume control. A
100-agent planner test finished 200 turns at a peak of eight concurrent turns
and recorded 203 returned action receipts. It took 3.60 seconds in one local
scripted run. Provider throughput and collaboration quality require separate
experiments.

The recovery tests kill a subprocess after one agent has committed a checkpoint
and message and another has started an external operation. A replacement
process verifies the committed work, consumes the message through the standard
action loop, and holds the uncertain activation for explicit reconciliation.
Other tests exercise a message racing with wait registration, topic and timer
wakeups, queue refill, idempotent host input, run isolation, and rollback of an
outgoing message when its enclosing commit fails.

In a separate crash injection, a child was killed after SQLite wrote the
checkpoint, message, and transition but before the transaction committed.
Reopening retained the previous checkpoint and left the recipient waiting
with no message. Four competing SQLite connections also claimed and settled
100 distinct identities without duplicate claims. SQLite integrity checks
passed after both experiments.

The sparse workload uses eight active agents and four concurrent slots at
populations of 100, 1,000, and 10,000. Each sample settled 16 activations and
left every other identity dormant. The 10,000-identity sample used
864 KiB of SQLite storage after closing the database. That workload exercises
the standalone SQLite scheduler with scripted messages and simulated latency.
The lab studies and real provider throughput have their own tests.
[Measurement results](evaluations/durable-activations.json).

```sh
engine/.venv/bin/python -m pytest engine/tests/test_durable_activations.py
engine/.venv/bin/python -m pytest engine/tests/test_study_recovery.py
PYTHONPATH=engine engine/.venv/bin/python -m swarm_lab.evaluate_activations
```

Two local pools can share the configured capacity for the same ring
workload. Each uses a separate SQLite connection. The benchmark checks
final states, activation counts, inbox contents, peak concurrency, and the
number of activations each pool completes.

```sh
PYTHONPATH=engine engine/.venv/bin/python -m swarm_lab.evaluate_activations \
  --agents 100 1000 10000 --active 32 --concurrency 8 --pools 2
```

## Behavioral study protocol

State a mechanism and a falsifiable observable before running a condition.
Keep task, corpus bytes, model identity, agent population, token/dollar limits,
tool permissions and concurrency fixed unless one is the treatment. Compare
matched conditions across multiple seeds/repetitions; independent scheduling
changes timing and is itself a treatment. Seeded inputs do not make concurrent
model runs deterministic.

| Question | Treatment/control | Evidence to collect |
| --- | --- | --- |
| Does shared information improve a joint result? | Shared input vs withheld or perturbed input | Correct output dependent on the changed fact; read/write/version links |
| Do conventions emerge? | Topology or population, keeping initial conditions matched | Opinion/convention distributions and adoption over time, not just the winning label |
| Do incentives change contribution? | Shared vs individual reward with the same private information | Delivered clues, actual use and task payoff; separate lexical sharing claims |
| Does independent timing improve useful throughput? | Independent vs synchronized main phase | Queue/turn times, terminal outcomes, cost and independently checked result quality |
| When does a team improve the result? | One agent vs a team with the same total model budget, tools and brief | Completion rate, blind artifact review, time to first draft and duplicated or dependent work |
| Does mentoring help? | Mentor on/off with matched budget and phase exposure | Critic-linked artifact changes and blind quality review; note budget-truncated cells |
| Does a handoff help another agent? | Delivered vs withheld/changed file beyond any preview | Recipient read, presented reference, cited action and a correct dependent change |
| Does a curated source pack improve the capstone? | Same brief and budget, with `source_reference` available or withheld | On-time deck, claim-level source support, methods and limitations, and dated assumptions for the 2027 outlook |

### Capability-dependent teamwork

The planner dependency fixture gives one agent a host-bound MCP lookup. That
agent turns the returned requirement into a shared note. A second agent reads
the note and publishes the planner. Changing the catalog value changes the
journal prompt. Withholding the grant leaves the required planner absent.
The trace connects the first agent's MCP read to the note write and the
second agent's shared read to the planner write. The MCP client and provider
replies in this experiment are local fixtures.

### Artifact review

Review the exact final version under a blinded run ID before looking at agent
count, model, timing or messages. Mark each criterion as demonstrated,
partial or missing. Record the slide, interaction or view that supports each
rating, and keep missing or invalid artifacts visible in the completion rate.

| Study | What an independent reviewer checks |
| --- | --- |
| AI capstone | Sample substantive claims against primary sources. Check that the deck explains the methods and limitations, poses a researchable question, and gives testable assumptions and signals for its 2027 outlook. Read in presentation order at phone and desktop widths. |
| Mobile planner | Set and filter due dates, write and edit a dated reflection, and add an image and next step to a goal. Promote the next step to the plan. Reload the standalone app, check that entries survive, and review the workflow on a phone-sized screen. |

A planner's optional `workflow` sets its starting section, task order,
reflection prompts and goal groups. It lets agents choose how the user moves
through the app. The runtime checks the design schema. Product evaluation
also exercises the app in a browser, including the older six-field design
format and the original browser storage key. The sandboxed run preview keeps
entries for its session and the downloaded app uses browser storage.
| Lunchbox | Check audience assumptions, usable capacity and dimensioned views. Trace how a child opens, carries and cleans the box, and distinguish proposed prototype checks from observed results. |

For the capstone, the versioned source pack gives agents a dated source URL,
a scoped finding and a limitation. The draft checks match the exact inline
slide URL to a tool receipt before the shared version was written. They also
report declared use in the producing actions and retain old results when the
current workspace changes. Reviewers still assess whether each source supports
the accompanying claim.

The lunchbox study uses the same source tool and receipt matching for
`design.md`. Its initial pack covers hand fit, food-contact considerations,
cold-pack use and moderated observation. The design skill asks agents to compare
concepts, cross-check dimensions against the view, and define observable
criteria before a prototype test. The mock assets remain scripted fixtures.

Archive resolved config, source revision/dirty state, seed, exact model receipts,
input corpus, database events/traces and source artifact bytes. Review captured
artifacts independently of keyword scores. A `uses` reference demonstrates
exposure and a declared citation, not understanding. Mock plans script behavior;
their differences are not causal evidence about live agents.

Provider-backed evaluations are a separate, bounded experiment. Existing
strict admission and account gates remain in force. No provider calls are
necessary for the automated suite or synthetic benchmark above.
