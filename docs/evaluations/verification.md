# Refactor verification — 2026-12-29

Scope: the working tree in `swarm-runner-agency-fa86`, based on `1774182`.
The refactor is uncommitted. Existing comparison-page fixes were preserved.
The verification used the older `swarm-runner` Python environment. The local
dashboard kept its existing run database when the API restarted.

## Finalized dashboard evidence

A local 60-agent scripted lunchbox benchmark recorded 360 messages and
7,194 trace rows. Eight paired measurements alternated between using the
recorded observation and forcing the current workspace projection. The
median time to project and serialize the dashboard was 24.90 ms with
recorded evidence and 388.09 ms when rebuilding it. The two paths returned
identical dashboard data, at 1,980,262 bytes of uncompressed JSON. Using the
recorded observation loaded zero full trace or message rows.

The engine regression separately edited a draft while restoring its prior
modification time, appended a trace row, and appended a message. Each case
reopened the current workspace projection and preserved the recorded result.
The local replay `766d950ea21b4ebfb7455e5b45e08f49` passed Chrome checks at
390 px and 1440 px, including message pages, routes, and run comparison.
All **386 engine tests** and **18 mock smoke conditions** passed.

## Dashboard message history

A fixture with 10,000 recorded messages across 40 rounds dropped from
10,390,586 to 4,690 bytes of uncompressed dashboard JSON. This measures the
dashboard projection before requesting message pages or ranked routes. The
archive continued to serve every message. The API regression covered legacy
recipient lists, counts for messages without recipients, sender and recipient
filters, and stable pages after a later write to the same round.

The scripted 60-agent lunchbox run `1d2f2e465a3e47e6a941bf5827430fbc`
recorded 360 messages and 21,240 deliveries. At 390 px and 1440 px Chrome
matched the 50-message and 10-message pages to the recorded text, retained
keyboard focus on the sender filter, showed 3,540 deliveries for the selected
round, and opened examples for the selected route. The archived capstone
also opened route examples from its smaller communication matrix. Replacing
the 60-agent run in the comparison view reset the previous sender filter.
All **383 engine tests** and **18 mock smoke conditions** passed, along
with ESLint and the Webpack build.

## Dashboard snapshot scale

Seven dashboard projections of a local benchmark with 1,000 agents and
31 saved snapshots produced 21,224,519 bytes of uncompressed JSON before
the change and 1,591,191 bytes after it. This is a 92.5% reduction on the
benchmark. The measurement includes the latest agent state and the same
fixture run data in both responses. Summary and full replay still return the
complete snapshots. The migration test read an old snapshot alongside a newer
snapshot that had been replaced at the same position.

Chrome at 390 px and 1440 px used scripted run
`d2a5a01c672040ff8bb24f64ed58af95`, with 1,000 enrolled agents, 12 round-robin
turns, and 10 saved snapshots. The browser loaded the latest view directly,
fetched historical snapshots for positions 0 and 4, and reused position 0
across the gap through position 2. The agent filter stayed selected. The
focused agent's memory matched the selected history and returned to the
latest value when replay returned to the end.
The capstone phase and trace checks also passed at both widths. All
**382 engine tests** and **18 mock smoke conditions** passed, along with
ESLint and the Webpack build.

## Planner backup and restore

Chrome exported a local JSON backup from the sandboxed planner in scripted
run `51fb0a41501c49ec912e16be5f19cab0`. The downloaded HTML matched the
recorded app. Restoring the backup into that standalone copy preserved a
task's completion and due date, a dated reflection, and a goal's image,
group and next step. Existing tasks were retained. Two identical tasks in
the backup remained two after merging, and a second restore added zero
entries. A backup with an invalid image left the displayed and saved data
untouched. Restored entries were present after reload. In the standalone
app, the backup controls fit without horizontal overflow at 390 px and
1440 px. All **381 engine tests** and **18 mock smoke conditions** passed,
along with ESLint and the Webpack build.

The local backup covers transfer out of the sandboxed preview and between
copies of the downloaded app. The browser controls whether a local HTML file
can retain entries through Web Storage.
[MDN on localStorage](https://developer.mozilla.org/en-US/docs/Web/API/Window/localStorage#description)

## Lunchbox packout

A new scripted independent run `627c48f671bb4b52b36f25150e94b871`
passed the 2 mm clearance target for three declared items. The usable
tray target was 172 × 112 × 58 mm. The `check_packout` trace cited the
same design-note digest as the recorded submission.

| Item | Orientation | Spare width × depth × height |
| --- | --- | --- |
| Sandwich | As entered | 8 × 12 × 20 mm |
| Fruit bundle | Turned 90° in the tray plane | 4 × 4 × 17 mm |
| Snack packet | As entered | 11 × 10 × 28 mm |

The checker rejected an oversized sandwich, an exact fit below the declared
clearance target, a mismatch with the stated outer envelope, overlapping
bays, and a bay that extended outside the tray. Chrome at 390 px and 1440 px
displayed the scale drawing and fit margins without horizontal overflow.
All **381 engine tests** and **18 mock smoke conditions** passed, along
with ESLint and the Webpack build.
The dimensions are modeled assumptions. Prototype work still needs to
observe how children pack and open it and how adults clean the tray and
seal. The study uses task observation as a reference method.
[GOV.UK guide to moderated usability testing](https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing)

## Deliverable status during a run

An offline capstone fixture exercised both scheduling modes. A valid
private deck left the submission missing. A shared Markdown file without
a Marp directive produced the validator's rejection in the next prompt.
Publishing the valid private deck as `deck.md` passed the shared check and
cleared the missing-file notice for the unused aliases. A separate test
replaced a rejected file after finalization. The current workspace view
showed the replacement passing while the dashboard kept the rejected
submission recorded at the end of the run.

Chrome at 390 px and 1440 px displayed the missing draft and its reason
for archived live run `5edbf298db8d4ed3ac77cb03e8b73503`. It showed the
saved 10-slide presentation in scripted run `260450df200b451ab5b6739937d3a4c6`.
All **376 engine tests** and **18 mock smoke conditions** passed. ESLint
and the Webpack build passed. Whether the feedback improves live model
decisions or artifact quality remains open.

## Presentation replay and export

The dashboard opened the ten saved capstone slides as separate pages. At
390 px and 1440 px, Chrome advanced to slide two, selected slide six from
the outline, and showed its diagram without horizontal overflow. The
download contained all ten slides, an index, and a print layout. Reading
and exporting the presentation preserved the archived HTML and artifact
digest. The run is a scripted mock, with open content review checks.
All **374 engine tests** and **18 mock smoke conditions** passed, along
with ESLint and the Webpack build.

## Study phases in replay

The dashboard projects the lifecycle log without sending full event bodies.
The resumed capstone `260450df200b451ab5b6739937d3a4c6` showed eight
main local steps, two blog rounds, and both critique cycles as complete.
The archived live capstone `5edbf298db8d4ed3ac77cb03e8b73503` showed its
blog skipped because the required draft was missing. A completed legacy
record without lifecycle events omitted the phase rail.

Chrome at 390 px and 1440 px selected the second blog round and matched all
12 of its tool-call sequence numbers to the exact-round API. It displayed
the same selected phase in the slider, message stream, and communication
range. In the 1,000-agent planner run `24b7720d48454727a42555c6fbb5a6fe`,
Chrome opened the second trace page and matched all 100 visible sequence
numbers against the API. All **372 engine tests** and **18 mock smoke
conditions** passed, along with ESLint and the Webpack build.

## Activation queues and worker pools

Two local pools using separate SQLite connections completed an addressed
handoff after the receiver parked. The receiver woke with a host
notification and with periodic queue rechecks. A subprocess also wrote the
same addressed message twice under one event ID. The sleeping pool handled
it in one activation.

An isolated smoke ran two OS worker processes against 1,000 enrolled
identities. The 32 active identities all received the correct ring message.
The processes finished 16 identities each, and all 64 begun activation
fences were unique.

The pool benchmark used 32 active identities, eight total slots, and a
scripted 2 ms turn. Five repetitions alternated the one-pool and two-pool
conditions. Times are dispatch medians on this machine.

| Enrolled identities | One pool | Two pools |
| ---: | ---: | ---: |
| 100 | 36.64 ms | 38.36 ms |
| 1,000 | 37.62 ms | 39.34 ms |
| 10,000 | 37.13 ms | 39.62 ms |

With all 10,000 identities active, two local pools completed 20,000
activations in 11.39 seconds with a peak of eight in flight. These
measurements cover the local durable queue with scripted work. The engine
suite passed **371 tests** and all **18** mock smoke cases completed.

## Scoped run documents

Both schedulers passed all three conditions of a planner input test.
A scripted provider read a journal requirement as `a000` and shared
a derived note. Agent `a001` was denied direct access to the document.
It read the shared note and used the value in the planner. Changing the
document changed the planner's journal prompt. Withholding the document
prevented completion. The read receipt and draft write shared the
expected reference. A Unicode pagination test recovered the full text
with a consistent digest.

An interrupted independent planner refused resume when its stored
document content changed or could not be parsed. Restoring the original
content resumed the same run. Chrome rejected an out-of-range audience,
then submitted a document for `a000` and rendered its title, audience and
digest at 390 px and 1440 px. The UI example is mock run
`8c09bd9d0b714e88ab59894c8144f24b`. The engine suite passed **368
tests** and all **18** mock smoke cases completed. ESLint and the
Webpack build passed.

## Recovery between study phases

Six process-loss tests resumed the independent capstone after the main
turns, before the blog, between blog rounds, before the first critique,
between critique cycles, and before finalization. Each kept the original
run ID and event history, produced the same slide and blog file bytes as
the uninterrupted control, and matched its budget, memory summaries,
and critique reports. All 36 finished assignments were unique. A separate
provider fixture verified exactly two settled critique attempts with
matching token accounting across the restart.

Two process-loss cases inside synchronized follow-up work returned HTTP
409. The production dashboard at 390 px resumed mock capstone
`260450df200b451ab5b6739937d3a4c6` after blog round one. It finished blog
round two and ran both critiques on the same run ID.

A sparse 1,000-agent planner run resumed from a 493,981-byte phase
checkpoint. Only its two planned agents started. The resumed run
preserved the planner digest and finished with two recorded turns.
The engine suite passed **359 tests** and all **18** mock smoke cases
completed with provider keys blank.

## Peer file evidence

The ordinary study runner recorded the finalized file versions. The trace
analysis linked a versioned write or handoff to a subsequent read by
another agent and to a shared write carrying that read reference. For a
byte-identical private draft publication, the path includes the original
private write. Tests rejected same-agent reads, another agent's receipt,
mismatched versions, reads made after the output, and uncited reads.

The three-agent dependency fixture preserved the original, changed-input
and withheld-input outcomes in both scheduling modes. Each completed
condition recorded a peer input link on the finalized result. The
withheld conditions produced neither the result nor the link.

An isolated laptop run used a scripted provider to pass a packout note
from one lunchbox agent to another. The resulting design note and view
carried the same read receipt to two finalized artifacts. Chrome showed
both paths at 390 px and 1440 px. The main localhost dashboard also
reanalyzed the completed history for the failed live capstone and found
zero linked writes.

The engine suite passed **350 tests** with provider keys blank. All **18**
eight-step mock cases completed. None of those cases wrote an artifact
with a declared peer file link. Their reports record read and write
activity separately from file evidence and draft review. ESLint and the
Webpack build passed.

## Draft feedback during agent turns

The lunchbox and capstone review tools feed the shared draft's open checks
back into the next prompt for agents with review permission. The feedback
refreshes when a relevant file is written. Agents choose whether to review
and revise the file within their existing turn and budget limits.

In both scheduling modes, a scripted provider first published a lunchbox
view with no dimensions, saw the missing-dimensions check in its next
prompt, and revised the shared view. The next prompt still contained the
outstanding mechanism and test criteria checks. The finalized review
confirmed matching dimensions while preserving the source receipt for
the separate design note. A capstone regression confirms that a list of
links on the references slide alone earns no evidence credit.

The engine suite passed **344 tests** with provider keys blank. The
**18** eight-step mock smoke cases completed across all three studies.
ESLint and the Webpack build passed. Chrome at 390 px and 1440 px displayed
the tray plan and latch schematic without WebGL or overflow in run
`387bb81582ee4c9cb89e62057e4c1b60`. The comparison showed draft review
results alongside capstone run `aa3b163bd8bd472dac148686b4a11e19`, whose
deck still lacks claim-level links. The scripted runs exercise submission
and revision mechanics. Assessment of design usability and factual quality
requires a separate evaluation with provider-generated artifacts.

## Planner workflow and standalone app

The new planner renders distinct task, journal and vision-board workflows.
The optional design fields control the opening section, task order, journal
cues and vision groups. The original JSON shape still renders with defaults.

In localhost run `4326c15d728146c78cb75bc798d7b340`, Chrome accepted a task in
the sandboxed preview and downloaded the standalone app. At 390 px and
1440 px the app fit horizontally. The browser check restored older saved
entries, sorted tasks by deadline, reopened and filtered tasks, edited a dated
reflection, uploaded a local PNG, and added a goal's next step to the plan.
Reloading preserved the edited reflection and image and kept a deleted goal
out of the board. A separate phone-width check used native Tab and Enter to
switch to the journal. An offline wheel build verified that both planner
assets are packaged.

The engine suite passed **342 tests**. All **18** eight-step mock smoke cases
completed. The rendered example came from the scripted study.

## Per-agent capability verification

The capability test granted one planner agent a host-bound MCP operation and
the study skill. A peer with an empty tool grant received explicit denials
for MCP lookup, skill read and a duplicate shared write. One request reached
the MCP client. The two successful read receipts carried references.

The dependency fixture produced two different planner prompts when its
catalog input changed. Withholding the lookup grant left the required
planner absent. A separate process-loss check refused recovery after a
change to the installed skill's content and resumed the same run after the
original content was restored.

Chrome at 390 px started localhost mock run `6893877974624b77a9371d3694d55cb6`
with zero tools and zero skills for `a001`. Its peers kept the default grants.
The engine suite passed **340 tests** with provider keys blank. All **18**
eight-tick smoke cases completed. ESLint, TypeScript and the Webpack build
passed.

## 1,000-agent local HTTP runs

Both planner runs used independent scheduling and the mock provider. The
broadcast case selected one agent per local step. The ring case scheduled
all agents for one step. Both published the validated planner artifact.

| Run | Steps | Turns finished | Peak active | Private stores | Legacy summary | Dashboard response |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sparse broadcast `209e3f05c448428888cfcac70b1b0d6c` | 2 | 2 | 2 | 2 | 14.4 MB | 2.2 MB |
| All-agent ring `24b7720d48454727a42555c6fbb5a6fe` | 1 | 1,000 | 8 | 1,000 | 24.0 MB | 3.6 MB |

Chrome at 390 px and 1440 px loaded the 1,000-agent run, limited the grid to
100 visible agents at a time, and opened agent `a999` through the ID filter.
Configuration accepted a population of 1,000 and a round-robin participation
setting. ESLint, TypeScript and the Webpack build passed. The full engine
suite passed **335 tests**, and all **18** eight-step mock cases completed.

## Independent participation planning

The matching 100-agent, two-step round-robin planner runs enrolled the same
population with four worker slots. The reservation count comes from the
activation database, and the planner artifact digest matched across runs.

| Run | Worker reservations | Main turns finished | Peak active turns |
| --- | ---: | ---: | ---: |
| Original `b01ed4a67f104c6e98de2013daff4264` | 200 | 2 | 1 |
| Planned `cf9bf519d66e4fe98b068113f69b7423` | 2 | 2 | 2 |

Independent local steps can overlap. The run shows the 198 unassigned slots
separately from executed work. The all-agent condition reserved every turn.
The rotating subset condition reserved 66 turns across its two steps.
Recovery kept a saved round-robin run's original ID, completed its eight
unique assigned turns, and emitted each completed step once. A board wait
crossed an unassigned local step and woke the agent at its next assigned step.
The test for earlier checkpoints exercised their original skip behavior.

Chrome at 390 px and 1440 px showed the planned run's two finished turns and
198 unassigned slots. ESLint, TypeScript and the Webpack build passed.
The full engine suite passed **328 tests** with provider keys blank. All
**18** eight-tick mock smoke cases completed across the three studies.

## Private storage provisioning

Before this change, registering 100 agents created 100 private directories
and 100 SQLite stores before any turn. The new runner started with zero
private stores. The 100-agent round-robin planner produced its shared app
and created two journals and two stores in either scheduling mode. In the
independent all-agent condition, 100 agents finished 200 turns with at most
four private connections open during execution. Every connection was returned
after use.

The localhost example `b01ed4a67f104c6e98de2013daff4264` recorded two
finished turns, 198 skipped assignments, and one peak concurrent turn.
Chrome at 390 px and 1440 px displayed the new started-agent count and the
produced planner. ESLint, TypeScript and the Webpack build passed.

The engine suite passed **321 tests** with provider keys blank. The refreshed
mock matrix completed **18/18** eight-tick cases across the three studies.

## Lunchbox action and reference verification

The lunchbox study now uses the provider-backed action harness. Both
schedulers carried a hand-fit reference from its tool receipt into the
published design note. The replay kept the original source check when the
note was edited outside the run and showed the changed workspace separately.

A killed process resumed on the same run after a saved reply and after an
acknowledged private write. Both runs published the note and view with four
unique tool action IDs and two provider attempts. The resumed process reused
the earlier attempt and any acknowledged action. The tests used scripted
providers.

The full engine suite passed **318 tests** with provider keys blank. All
**18** eight-tick mock smoke cases completed. Chrome at 390 px and 1440 px
displayed the tray's three compartments and the missing reference evidence
in the scripted localhost run `6c35ef15bcb9434c9f0ff2829d07650d`.

## Capstone source pack verification

The initial edition, `ai-capstone-2026-12-29.v1`, covers eight dated sources.
The provider fixtures checked the source list, exposed a record in the next
prompt, and attached its read reference to the deck write. Synchronized
rounds wrote directly to the board. Independent scheduling published a
private draft. Both matched one of two slide URLs. The second URL was fetched
after publication and received no credit. Editing the workspace later
preserved the finalized check and left the new version without a matching
write. The analysis also counted the index and two reference receipts.

| Check | Result |
| --- | --- |
| Engine suite | **314 passed** with provider keys blank |
| Eight-tick mock matrix | **18/18** completed across three use cases, two schedulers and populations of one, two and three |
| Chrome at 390 px and 1440 px | The published deck and its missing source evidence appeared in Draft review checks without page overflow |

The localhost mock run `d297edd6c70e4dfa96e080db1d90de49` shows the missing
source evidence. The matrix and provider fixtures used scripted replies.

## Draft review and preview verification

The archived capstone fixture passed its Marp structure gate and has zero
distinct web links. Its draft review flags missing citation evidence. The
lunchbox fixture retained a file-based completion gate. Its new prototype
includes a tray plan, mechanism assumptions, and planned checks for use,
cleaning, and carrying. The review checks look for concrete evidence in the
files. Expert review is still needed to assess accuracy and usability.

Regression checks cover preserving authored lunchbox HTML and safely rendering
HTTP citation links in decks. The local scripted lunchbox run
`d645450198a84404a90cbe8510a8ee16` shows the revised preview. The old runs keep
their saved artifacts. Chrome at 390 px displayed all three compartments with
WebGL disabled and showed the archived deck's zero-link finding. The engine
regression suite passed **312 tests** with provider keys blank.

## Board notification recovery verification

Process-loss injection before notification and after notification both passed.
The resumed planner run reused the operation ID and recorded one claim at
revision 2, one provider call for the claim reply, one visible tool result,
and one wakeup. The effects endpoint records both dispatches. An interruption
after the visible tool result still requires review. These checks used a
local scripted provider fixture.

## Independent wait verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **308 passed in 104.79 s** with provider keys blank |
| Single-slot teamwork | All three scripted studies yielded their only slot, woke on a peer update, and passed their artifact gate. |
| Concurrent and durable signals | Revision races passed across separate SQLite connections. Signals woke a matching subscriber with a peer still active. Duplicate and older revisions left scheduling state unchanged. |
| Deadline and stop | A deadline woke an idle run. A stop during idle waiting ended the run without starting another turn. |
| Process loss | Resume reused both a saved wait request and a settled wait with one resulting wake. A crash between the board write and wake notification retained the claim and required review. |
| Production dashboard | Chrome at 390 px verified one request, one wakeup, and the work-item revision in Trace. ESLint, TypeScript and the Webpack production build passed. |

The local planner replay `c153bca3ec484b42b3fefd5911f4c28b` contains the
revision-2 wake. The provider replies in these checks were scripted.

## Run dashboard verification

The Webpack serve had rendered base CSS without Tailwind utilities. The
shared PostCSS configuration generates the utilities for either bundler.
The production build and ESLint passed. The default Turbopack build logged
an internal worker warning and finished with exit code zero.

Chrome verified the dashboard at 390 px and 1440 px with no horizontal page
overflow. The lunchbox run showed 48 message deliveries for the whole run
and six at local step 3. Selecting a directional route exposed the recorded
messages. The 12-agent ring run exercised the sender filter. The planner
showed the produced artifact and completed work item. The failed capstone
showed the missing artifact. The live scripted planner smoke moved from
0% through 21% to 100% while the same page followed the run.

## Shared work board verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **296 passed in 134.26 s** with provider keys blank |
| Three teamwork studies | **6/6** local provider-fixture runs passed across synchronized and independent scheduling. A peer read, claimed and completed each proposal with a versioned artifact. |
| Persistence and contention | Competing SQLite connections produced one claim winner. Reopening preserved the final state and original operation receipts. |
| Process-loss recovery | A planner resumed from an acknowledged work proposal with a single board item and the expected artifact. |
| Board-only load | 1,000 tasks, 2,504 updates, 100 agent identities, eight writers, 4.49 seconds. SQLite integrity check passed. |
| Production frontend | ESLint, TypeScript and the Webpack build passed. Chrome at 390 px showed the completed work, owner and exact file version and verified three board receipts through the API. |

The API fixture and Chrome used local scripted replies. The SQLite workload
exercised storage with multiple writers. It did not measure live model
coordination or total run throughput.

## Saved action recovery verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **288 passed in 121.35 s** with provider keys blank |
| Eight-tick mock matrix | **18/18** completed across the three studies, both schedulers, and populations of one, two and three |
| Capstone process loss | A restart after a saved reply and a restart after an acknowledged private write each produced the expected deck with one `fs_write` and one `publish` |
| Planner process loss | A restart after an acknowledged write in estimated accounting mode preserved attempt IDs, token totals, and artifact bytes |
| Recovery fencing | A cursor survived a second process loss during reservation. A begun peer made the cursor stale, and a crash inside a write remained unresolved |
| Chrome production UI | **Resume run** continued on the original run `7b1e87980a004c2c92cf070d2e52fe27` and made `slides.md` available. The trace recorded one write, one publish, and three scripted attempts totaling 288 tokens |

The Chrome trace records the first reply at event 6, the acknowledged private
write at events 7–9, resume at event 10, publish at events 12–13, then the next
reply at event 16. The run finished at event 34. At that point the lunchbox
used the legacy turn protocol and recovered between ticks. The tests used
local fixture providers and temporary services.

## Operation receipt and dispatch recovery verification

| Check | Result |
| --- | --- |
| Engine regression suite | **282 passed in 142.97 s** with provider keys blank |
| Provider and tool crash injection | Open effects retained the verified provider reservation and the pending workspace path. Resume returned HTTP 409. |
| Reservation recovery | A process killed after claiming but before dispatch resumed all 24 planner turns with no duplicate turn IDs in the existing recovery tests. |
| Atomic workspace replacement | Killing the writer before replacement retained the previous bytes and provenance. A separate check preserved the file mode when replacement succeeded. |
| Retry and MCP diagnostics | An estimated provider retry recorded both transport invocations and charged the reported successful reply. A timed-out MCP fixture remained unresolved after the run completed. |
| Chrome production UI | The receipt link opened the pending publish and the saved run resumed through the page. |
| Mock matrix | **18/18** completed at eight ticks and **8/18** completed at three. All operation intents in ordinary matrix runs had returned receipts. [Current matrix](teamwork-matrix.json) |
| Isolated short lunchbox condition | **6/6** completed under independent scheduling and **0/6** under synchronized rounds. [Repetitions](short-lunchbox-repeats.json) |
| 100-agent mock planner | **200** finished turns, peak **8** concurrent turns, **203** returned action receipts |

## Study recovery verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **276 passed in 82.01 s** with provider keys blank |
| Process-loss recovery across the three studies | The capstone, planner, and lunchbox resumed on the original run IDs. Each matched an uninterrupted control's primary artifact bytes and budget report. All main assignment IDs were unique. |
| Recovery refusal | An execution owner blocked concurrent resume. A crash after a workspace effect and before settlement returned HTTP 409 and retained the artifact. |
| Chrome production UI | Interrupted planner showed recovery availability, Resume completed the same run, and the resulting app preview loaded. The uncertain run had no Resume control. |
| Three-study smoke matrix | **18/18** completed at eight ticks. At three ticks **9/18** completed and the remaining cases failed their artifact gates in that earlier pass. |
| 100-agent API smoke | Two planner ticks yielded 200 finished turns, peak concurrency 8, and zero active turns at exit. One local scripted run took 2.75 seconds from API start to terminal observation. |
| Frontend | ESLint, TypeScript, and the Webpack production build passed |

Recovery tests and browser smoke used scripted providers. Main-phase recovery
is verified at a sealed checkpoint on one POSIX host. Active effects and later
phases still need reconciliation support.

## Durable activation verification

The full engine suite passed **272 tests in 72.26 s** with provider keys blank.
The seven durable activation tests cover process loss, fenced reconciliation,
topic and timer waits, transactional rollback, message deduplication, and
resumption through the private harness and its skill tool. The separate sparse
workload ran at populations of 100, 1,000 and 10,000 with eight active identities
and four concurrent slots in every case. [Durable activation evaluation](../evaluations.md#durable-activation-and-recovery).

## Follow-up verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **265 passed in 80.37 s**, provider keys blank |
| Three teamwork studies | **18/18** completed at eight ticks. At three ticks, **9/18** completed and the other cases failed their artifact gate in that earlier pass. |
| Chrome standalone planner | Added all three entry types, marked and reopened a task, checked persisted entries after reload, deleted entries, and checked for horizontal overflow at a phone-sized viewport |
| Chrome production UI and API | Created a two-agent independent run through the frontend proxy, added a task in the sandboxed preview, and downloaded the standalone planner |
| Frontend build | ESLint and a Webpack production build with TypeScript checks passed. Turbopack's local CSS worker could not bind its port in this environment |

The follow-up MCP invocation used a stub client. No new provider generation
was dispatched for these checks. Reopening a private workspace restores
agent working context. Whole-run recovery and remote workers remain unverified.

## Earlier refactor verification

| Check | Result |
| --- | --- |
| Full engine regression suite | **255 passed in 89.65 s**, source snapshot unchanged throughout the final run |
| Focused scheduling, collaboration, registration, telemetry and strict-provider regressions | **66 passed** |
| Synthetic runtime matrix | **18 passed**: populations 10/20/100 × rounds/independent × three repetitions |
| Real local HTTP API, mock providers | **16 passed**: four social studies in rounds mode, six teamwork studies in both scheduling modes |
| HTTP failure/control checks | Stop, unknown study, incompatible scheduling, missing runtime endpoint and cross-site rejection passed |
| Frontend checks | ESLint, TypeScript and production build passed |
| Frontend HTTP smoke | Home, comparison and run pages; API status/runtime proxy; independent-run creation; missing page passed |
| Whitespace/diff check | `git diff --check` passed |

The full engine suite was run with both provider keys blank, using the existing
Python environment from `../swarm-runner/engine/.venv`. HTTP acceptance used
temporary database/workspace storage under `/private/tmp` and separate API/UI
ports. Temporary services were stopped after verification. No live provider
generation or account-gate change was performed.

That statement applies to this earlier verification pass. A subsequent,
explicitly authorized live smoke is recorded separately in
[smoke-findings.md](smoke-findings.md); both live conditions failed their
required-artifact gate. Do not count that later experiment as a passing task.

## Evidence and reproduction

- [Synthetic benchmark samples and source hashes](runtime-baseline.json)
- [HTTP study condition results and measured lifecycle summaries](http-acceptance.json)
- [Test/evaluation commands and behavioral study protocol](../evaluations.md)
- [Implemented architecture and ownership boundaries](../architecture.md)

The runtime benchmark uses four synthetic ring-message ticks, concurrency 8,
and three repetitions per condition. All samples observed at most eight active
turns, complete turn/message accounting, settled workers, and bounded retained
inboxes. These are scheduler/transport measurements, not end-to-end agent speed.

The dependency fixture passed in both scheduling modes with original, perturbed
and withheld private input. A perturbation changes the computed artifact;
withholding input prevents a completed result. Policies are deterministic and
react to listings/read results rather than assigned agent roles. This proves
the tested information-flow contract, not emergent model behavior.

## Explicit limits

- Browser automation was unavailable. Frontend interaction, visual layout and
  accessibility behavior were not evaluated through clicks.
- No live model cooperation, emergence, factual artifact quality or mentor
  uplift is established by these results.
- Synthetic performance excludes model latency, tools, SQLite and replay.
  The HTTP matrix is a functional smoke, not a performance benchmark.
- Execution remains one service. Remote workers, restart recovery, durable
  coordination leases and distributed budget admission remain future adapters.
- Independent progression currently applies to the main teamwork phase. Blog
  and mentor/revision phases keep explicit synchronized boundaries.
