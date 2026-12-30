# Independent-agent swarm architecture

[First release guide, primitive inventory, experiments and results](release.md)

Target evolution: [agent platform RFC](design/platform-rfc.md) and
[primary design references](design/references.md). This page describes the
implemented one-service system; the RFC describes proposed changes.

For current trials see the [master checklist](master-checklist.md) and the
[trace-to-change procedure](evaluations/feedback-loop.md). Earlier reports in
`lab-docs/` describe the commits and runs they identify.

## Who controls what

| Layer | Responsibility | Evidence to inspect |
| --- | --- | --- |
| Study plugin | Goal, optional roles, tools, criteria, dependencies, submission paths and evaluator | Resolved configuration, study request and recorded policy version |
| Agent harness | Build a private working set, invoke a model, validate its requested actions and route feedback | Fitted prompt, model attempt, read reference and action outcome |
| Shared runtime | Admit concurrent work, apply permissions, deliver messages and files, bind effects to versions | Scheduler events, ledger, receipts, time intervals and budget |
| Coordination policy | Optional repair assignments, peer checks and independent review of disputes | File lead, assignee, actual writer, objection and current verdict |
| Observation and evaluation | Preserve results, show current submissions, score trace rules and compare trials | Outputs, agent participation, per-stage usage, run status and independent acceptance tests |

The scheduler grants execution capacity. Agents can work independently or collaborate
through shared files, claims, addressed messages, public messages, meetings and handoffs.
The operator may set goals and file leads. A study can enable host-planned correction
and recheck rounds. Those assignments constrain which files can change. The model still
chooses the content, tools and verdict, and can abstain. A passing team result can
coexist with missing individual decisions.

The owner acquires a local process lock before a teamwork run becomes active. Other
managers observe the same database and may request a stop. Recoverable independent
runs have checkpoints. An abandoned synchronized round requires usage reconciliation
and a new trial. No timed-out process is assumed dead solely from log age.

The dashboard reads declared shared submissions via `GET /runs/{run_id}/outputs`.
Passing its snapshot identifier in `?archive=` requests a ZIP. A changed snapshot
returns HTTP 409. The file's current ledger identity and recorded dependencies
govern whether an approval is displayed. File and review status are separate from
human acceptance and the release checks supplied to the trace evaluator.

## Private context and communication

Each activation combines the standing goal or temporary assignment with current
workspace state, bounded tool results, private notes and messages addressed to the
participant. The mailbox is a prompt projection. The run log retains full messages.
Optional board filtering retires a complete update from automatic presentation after
a valid response when the recipient has inbox access. The journal prioritizes
explicit decisions by key. A file handoff copies an ordinary file to the recipient
and records the exact version. Acknowledgement and explicit use are separate events.
[Audit evidence and limits](evaluations/memory.md) covers prompt fitting, retry
outcomes, compaction, handoff references and the public drafting map.

### Research and handoffs

Agents see the research tools granted to them. A synchronous private `SingleUse`
handler validates local inputs before reserving its sole attempt in the agent's
SQLite database. A competing worker or a later session with the same workspace
cannot spend it again. An interrupted attempt remains unconfirmed. There is no
automatic retry. With Firecrawl, the resulting links and snippets are saved in a
private, versioned text file for optional reopening or transfer. Ordinary
`web_search` keeps its existing shared-board behavior. Use public terms only.

A host-installed search adapter can declare `research_source` and
`reference_field="hits"` on its tool specification. Return the matching source
label, query and list of hits with URL, title and snippet. Only tools registered
for this purpose contribute to the research gate. Keep a separate label for
offline briefing data. The review policy can require multiple searches whose
results include cited links. URL matching does not verify a claim.

The first page of a file transfer must reach the recipient's fitted input and
receive a model reply before acceptance. A clipped page or a read in the same
reply is insufficient. Acceptance covers receipt, not a complete review of the
document. Only a subsequent version-matched write with displayed URLs can earn
overlap credit in the [research audit](evaluations/research-flow.md).
The audit tracks explicit attribution separately.

When work focus is enabled, an earlier unlinked plan displays its objective as
unverified and retains the full saved entry privately. A linked plan is checked
against the current versions of its declared sources. Neither path can detect
every change in priorities.

## Optional review stages

For synchronized studies with a checklist, the teamwork engine can reserve rounds for
corrections and fresh checks. It selects writers from recorded authors and grants,
then routes the current versions to eligible reviewers. Temporary assignments
replace standing goals only for those activations. A final split can go to
a separate group of idle peers when `dispute_panel_size` is enabled. Unanimous,
read-backed votes can dismiss a specific set of objections. Other acceptance
requirements still apply. [Decision rules, trace evidence and limits](evaluations/panels.md)
cover full runs and isolated re-reviews.

## Components and ownership

```mermaid
flowchart TB
    UI[Lab UI and API] --> RM[RunManager: run lifecycle]
    Study[Study: goals, prompts, tools, artifact policy] --> Assembly[TeamworkEngine: composition and phase boundaries]
    RM --> Assembly
    Assembly --> Scheduler[AgentScheduler: capacity, cancellation, timing]
    Scheduler --> Worker[AgentWorker interface]
    Worker --> Harness[Private AgentHarness]
    Harness --> Turn[run_turn: context, completion, actions, feedback]
    Turn --> Private[Own workspace, journal, tool permissions]
    Turn --> Admission[Run budget and provider admission]
    Turn --> Shared[Collaboration port and versioned shared files]
    Shared --> Peers[Other independent agents]
    Assembly --> Log[SQLite events, traces, artifacts]
    Log --> Observe[Replay, runtime telemetry, local analysis]
    Observe --> UI
```

| Component | Owns | Does not decide |
| --- | --- | --- |
| `agent_turn.py` | Reusable action loop, bounded prompts/results, parse feedback, receipts, visible reference checks | Provider transport, peer state, experiment goals |
| `AgentHarness` | One agent's workspace, journal context, private SQLite index, permissions, last result, serialized action-turn execution | Other agents' private state or work |
| `LocalAgentWorker` / `AgentWorker` | Identity and a serial stream of turn envelopes; worker status | What action the agent should take |
| `AgentScheduler` | Concurrent capacity, local tick progression, stop checks, cancellation/join, lifecycle timing | Task planning, role allocation, tool selection |
| `CollaborationPort` / `LocalMessageBoard` | Addressed delivery, bounded recent inboxes, persist-before-deliver | Shared file contents or agent understanding |
| `WorkBoard` | Durable work proposals, optional teammate suggestions, versioned claims, completion receipts | Task planning and artifact quality |
| `SwarmSpace` and tool adapters | Shared/private routing, file provenance, claims, read-before-overwrite checks, handoff copies | Which file an agent should work on |
| `TeamworkEngine` | Composes these pieces; binds provider, storage and interaction ports; coordinates phase boundaries | Live agent choices |
| Study plugin and registration | Goal, prompts, tools, corpus, artifact requirements, observation settings, fixture behavior | Scheduler implementation |

`TurnAssignment` means permission to take a turn, not an assigned work role.
The application remains a custom runtime with the existing provider adapters.

## Two scheduling conditions

`scheduling="rounds"` remains the compatibility default. Teammates work
concurrently within a round; the next round waits for the current one to settle.
The social experiments retain their existing synchronized update semantics.

`scheduling="independent"` uses the SQLite activation pool for the main phase.
An agent can begin its next local tick while a slower peer is still working.
Each activation holds one worker slot. There is at most one active turn for a
given agent. Total active turns remain bounded by `concurrency`. Speak policy
and cooperative stop checks still apply.

In independent mode `rounds` is the main-phase local tick limit per agent.
`round` on an event identifies the producing agent's local tick. It does not
mean all agents were synchronized. Checkpoints record the slowest completed
local tick and include each agent's progress; faster agents can already be
ahead. The final checkpoint can include partial progress when stopped.
Use event sequence and timestamps for actual ordering.

During main work, action-based agents see the study's submission status in
their workspace context. The same check distinguishes a missing draft, a
draft that failed validation, and a draft that passed. Studies declare every
path the validator reads in `ObservationSpec.artifact_names`. A new shared
write to a declared path refreshes the status on the agent's next prompt.
This allows studies to accept alternative filenames or require several
files. The dashboard shows the current result during execution and the
recorded result after finalization. Draft review checks remain available for
assessing content separately from submission.

The main phase must settle before final artifact validation, blog, and mentor phases.
Those later phases currently retain their synchronized rounds. A failed action
or handled generation timeout can end a turn without terminating peers;
an unhandled runtime exception cancels and joins active/queued siblings before
the run is marked terminal. No new turns are dispatched after that failure.

The dashboard projects main work, follow-up, and critique cycles from stored
lifecycle events. Main progress uses the committed local-step frontier in
independent mode. Follow-up progress uses recorded round completions. A
missing required draft can mark the planned downstream phases as skipped.
Selecting a phase moves replay to the latest recorded position in that phase.
The Trace panel requests the selected round and operation kind from
`GET /runs/{id}/trace?round=...` and pages through those records. The replay
queries use SQLite JSON functions for indexed event and trace fields.

The Artifacts panel presents the recorded Markdown one slide at a time and
offers a standalone, printable HTML download. The read-only dashboard
projection compiles both views from the same source. It keeps archived
Markdown and workspace renders available in the full replay. The preview
renders headings, lists, tables, citations, and study diagrams with raw HTML
disabled. Image syntax shows its description. The agent can call
`inspect_artifact` with a one-based `slide` number for the visible text of
that slide. [Markdown-it-py web rendering settings](https://markdown-it-py.readthedocs.io/en/latest/security.html).

## Collaboration and private context

The shared board has several surfaces, rather than one ever-growing prompt:

- Shared files carry durable work. Listings show names, authors and versions;
  bodies require a read. Existing claim and stale-write checks remain in force.
- `work_update` lets agents post a request with an optional suggested teammate.
  A suggestion leaves the item open. A peer claims, releases, or completes it
  against its current revision. To complete a claim, the owner supplies the
  path to a shared file version they published. The receipt pins the file path,
  version, write ID and digest. Each study still validates its own required outputs.
- `work_list` returns a bounded page or an item by ID. Agents with that permission
  also see up to four open or claimed items in turn context, with their own
  claims and suggestions prioritized. The work board uses one SQLite database
  per run. It commits each update and its stable operation receipt in one
  transaction. Replaying the same operation returns its saved result.
- The collaboration port carries public, addressed, meeting and handoff text.
  A named recipient stays private to that recipient even on board topology.
  Only registered peers can receive agent messages.
- Each recent inbox retains at most `history_limit` lines. The full message
  record remains in the run database. A busy inbox can evict older unread talk;
  use shared files for durable information rather than assuming every message
  will fit into a later prompt.
- A private journal belongs to its agent. Action turns receive up to four recent
  journal entries plus two active notes. Explicit memory reads/writes still
  provide detailed content and provenance references. Automatic journal context
  is a resume aid, not evidence of a cited read or semantic reuse.

Tool permissions are checked by the harness. An explicitly empty permission
set stays empty; it is not silently replaced with all tools. The existing
configuration convention that an empty permission **list** selects the default
kit remains unchanged.

No scheduler rule forces collaboration. The fixture path remains scripted and
clearly labeled. Live choices still come from provider-backed turns.

The run page shows acknowledged work items under **Observability**. Operation
receipts identify proposals, claims and completion versions. A valid run can
finish with open items when the study's artifact gate passes.

During the independent main phase, `work_wait` ends the current turn and
releases its slot. The agent supplies an item ID and its observed revision,
with a timeout from 1 to 30 seconds. The scheduler claims that agent again on
a newer item revision or at the deadline. The wake reason goes into the next
turn's context and the trace. Each wait consumes the current local step, so
a wait requires another main step in the run budget.

The work board publishes committed revisions to the activation store before
acknowledging the tool operation. The activation store compares the revision
and saves the subscription in one transaction. An update arriving before
registration makes the next activation ready immediately. A later update wakes
the matching subscribers. In a cursor-enabled turn, the saved cursor stays
valid through the board transaction and the revision notification. Resume
uses the same operation ID. The board returns its saved receipt for a committed
update, and the scheduler ignores a revision it already delivered. The cursor
is invalidated before writing tool results into the agent journal and replay
trace. Open effects beyond that point still require review. A saved wait or
an acknowledged request can also be resumed through the normal API.

## Capabilities and checkpoints

Studies register tools with `extra_tools()` and procedural instructions as a
tuple of `Skill(name, version, description, instructions)` objects. An agent
receives bounded descriptions of its tools and selected skills in the prompt.
The permissioned `skill_read` action fetches the instructions by name. The
run description records selected skill versions. The configuration form
lists the study's installed tools and skills and lets each agent use the
study grants or an explicit selection. With a `mobile_planner` request,
`"agent_skills": {"a001": []}` assigns no skills to that agent. A missing
tool grant uses the study defaults. `"tool_permissions": {"a001": []}`
grants no tools. The agent can still use the collaboration actions.
[Agent Skills specification](https://agentskills.io/specification).

The host can bind an explicitly approved read-only MCP operation with
`bind_read_only_tool(connected_client, server="catalog", tool="lookup", description=..., version="1")`
and return the resulting `ToolSpec` from its study. The host manages the client
session and credentials. The run grants the registered name explicitly, for
example `"tool_permissions": {"a000": ["mcp.catalog.lookup", "fs_write"]}`.
The harness dispatches that operation, enforces its deadline, and bounds the
result excerpt. Add argument expectations to the description and validate
inputs on the server. Use a new version when the host changes the tool's
contract. [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

Each settled turn saves its outcome, working notes, and last tool summary in
the agent's private SQLite store under its phase and local tick. A caller can
reopen the workspace and restore the latest checkpoint.

New independent checkpoints record a fingerprint of the effective tool
contracts, permissions, assigned skill content and run documents. The resume endpoint
requires the same installed capability snapshot. Successful MCP responses and
skill reads carry a read reference, so later actions can cite the tool result
when it appears in their context.

### Run context documents

A teamwork run can attach a dated source excerpt, product brief, or
experimental private input through **Configure → Run documents**, or with
this `POST /runs` request:

```json
{
  "experiment": "mobile_planner",
  "provider": "mock",
  "context_documents": [
    {
      "id": "journal-brief",
      "title": "Journal brief",
      "agents": ["a000"],
      "content": "Ask the user to name one decision they would revisit tomorrow."
    }
  ]
}
```

Omit `agents` to share with the team. Use `[]` to withhold a document from
all agents for a control condition. An explicit tool grant must include
`context_read` for the recipient to use it. The tool lists the caller's
documents and reads a page by ID. In either case, pass the returned
`next_offset` to retrieve the next page. Document pages carry a SHA-256
digest for the original content and an action reference for the read.

The run accepts up to 24 documents of 4,000 characters each. The store
commits the documents alongside the run record. The artifact panel shows
the titles, audience and recorded digests. The body enters an agent's
context when it calls the tool. A read excerpt can appear in operator
traces and subsequent hosted-provider prompts. Resume checks the original
document contents and audience as part of the saved capability snapshot.

## Durable event-driven execution

The standalone action loop can run with `ActivationStore` and `DurableScheduler`.
Enroll stable agent IDs with private initial checkpoints. Agents start ready or
wait for addressed input. The scheduler claims only enough ready rows to fill
worker slots. `drain` runs available work to a limit. `serve` also suspends until
host input arrives through `scheduler.post()` or the next deadline expires.
Sleeping identities consume SQLite rows and inbox entries. They have no live
task, open per-agent database, or model polling loop in this execution path.

An activation brings one owner's fence, the last committed private checkpoint,
and a bounded unread inbox. The host supplies its normal `TurnPorts` and uses
`AgentHarness.run_activation` to invoke the existing action interpreter with
the agent's private turn lock and capability guidance. Addressed `say`
actions are staged for SQLite publication. The host chooses the resulting
checkpoint, the inbox prefix it consumed, and whether the agent continues,
waits on a topic or deadline, or finishes. The transaction commits those
decisions and outgoing messages together. Wait registration rechecks the
unread inbox inside that transaction, including messages that arrived while
the agent was running.

The same startup code can open a new or existing store. Enrolling an existing
identity preserves its state and checkpoint. The handler receives the claim
and supplies the study's prompt, completion, tool, and observation ports.
The scheduler depends on the `ActivationQueue` contract. The SQLite adapter
owns leases, fenced commits, and durable publication. The asynchronous
worker handler receives an `Activation` and returns a `TurnCommit`.

```python
store = ActivationStore("data/activations.sqlite")
store.enroll("review", {"a000": {}, "a001": {}}, ready=False)
scheduler = DurableScheduler(store, handle_activation, concurrency=2)
scheduler.post("review", "initial-request", MessageDraft("a000", "start", "Review the draft"))
await scheduler.drain("review", max_activations=20)
```

Reusing the input ID with the original message starts no new work. For a
long-lived host, call `scheduler.notify(run_id)` on the serving event loop
after another producer commits work. Notifications prompt a queue recheck.
A host with external producers can set `external_work_interval` to recheck
the durable queue within that interval while a slot is free. Each pool
enforces its own capacity. The SQLite adapter uses `RETURNING` and requires
SQLite 3.35 or later.

The scheduler renews leases while workers run. The store rejects commits from
expired owners. After process loss, a later claim cycle places expired activations in
`interrupted` state. The host calls `reconcile` after verifying the prior
owner's external work and recording the evidence. Previously committed
checkpoints, messages, and waits remain available. The lifecycle history,
agent cursor and public status counts are available through host-side store
inspection. Keep `agent_status` behind the host boundary because it contains
the private checkpoint.

### Recover an interrupted lab run

Independent teamwork runs use the same activation pool. The study runner
saves each agent's tick. When every running activation has settled, it can
seal a checkpoint with agent state, model assignments, the accounted budget,
recent message delivery, workspace claims and seen versions. A seal is valid
at the matching activation log position. Workspace files and provenance still
live in the run workspace. The run keeps its original ID, assignments, and
artifacts across recovery.

The run page shows **Resume run** when the old process has released its lock
and a valid checkpoint is available. The API accepts `POST /runs/{id}/resume`.
The scheduler records a worker reservation separately from the durable
begin marker. After the old process releases its lock, recovery can requeue a
reservation that never began. The new claim uses a fresh ownership fence.

For provider-backed action-protocol turns, the scheduler can also save a
cursor after receiving and normalizing a reply or acknowledging a known
action result. The saved snapshot includes the current budget, supplied
context, and action receipts. When the same fenced activation is the only
begun turn, recovery restores it first and continues at the next action.
Earlier settled provider calls and acknowledged tool actions are reused.
The scheduler invalidates the cursor before another provider call or tool
effect. A peer beginning execution also invalidates the saved frontier.

Independent runs also seal checkpoints when their main turns finish,
after each completed blog round, and after each completed mentor critique
and revision cycle. These checkpoints preserve budgets, participant context,
the original follow-up recap, and completed critique reports. Resume uses
the recorded phase and round to continue the same run. The replay and
runtime responses expose the next phase.

The runner invalidates the checkpoint before the next phase segment makes
local writes or provider calls. An interruption within a synchronized blog
round, critique cycle, or artifact finalization still requires review. The
API returns HTTP 409 if a checkpoint is unavailable, stale, or still owned.
The effect journal carries the available operation receipts.
[Recovery evaluation](evaluations.md#durable-activation-and-recovery).

### Review operation receipts

The teamwork runner writes an action's intent before calling a tool or making
an interaction. Returned receipts can link a workspace version, read, or
message to its turn and action. The tool registry classifies the execution
surface. The journal retains an open intent if the process dies before the
receipt and records an unknown outcome for transport uncertainty. A returned
error may still follow a partial effect.

Provider entries retain reservation size, whether the reservation was based on
a verified bound or an estimate, and any reported usage or request ID. Legacy
provider adapter invocations retain individual retry states. An open verified
reservation is pending exposure. Reported and unknown accounted usage still
follow the existing budget rules.

Workspace writes stage complete bytes in the target directory and atomically
replace the destination. The ledger appends the version identity afterward.
An interrupted replacement may leave a hidden staging file or a complete new
file with an open intent and no ledger entry. Those cases still require review.

`GET /runs/{id}/effects?unresolved=true` lists open and unknown operations.
The run page links to that view when recovery requires review, and
`GET /runs/{id}/runtime` includes effect counts. The effect query projects the
stored trace. It carries operation metadata and receipts without loading raw
prompts, tool arguments, or message bodies into the response.

## Extending the lab

`register_study(plugin, name=..., summary=..., defaults=..., watch=...)` registers
a trusted teamwork plugin at application startup. One registration drives API
request resolution, the experiment catalog, scale presets and runtime dispatch.
The UI consumes catalog entries without a new TypeScript identifier union.
IDs are validated; duplicate registrations and unknown configuration fields
are rejected. New defaults do not overwrite built-in studies.

Example registration module:

```python
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.experiments.registry import register_study
from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin

plugin = SwarmStudyPlugin(StudySpec(
    id="collective_decision",
    kind="mechanism_design",
    name="Collective decision",
    common_goal="Agree on a decision rule and document its tradeoffs.",
    artifact="decision.md",
    default_n_agents=8,
    voices=(),
    observation=ObservationSpec(
        subgoals=(), subgoal_patterns={}, file_hints={},
        artifact_names=("decision.md",), artifact_kind="document",
    ),
    mock_artifact="# Fixture decision\n\nScripted smoke-test output.\n",
))
register_study(
    plugin, name="Collective decision",
    summary="Observe how teammates choose and apply a decision rule.",
    defaults={"rounds": 6, "mentor_enabled": False},
    watch=("proposal diversity", "rule changes", "who adopts the rule"),
)
```

Import that module during application startup, before accepting runs. Use a
purpose-built plugin when the study needs additional actions, prompts or
observations. The example's mock artifact tests plumbing; it cannot establish
that a group agreed on a rule. Social scoring mechanisms still use the older
social experiment extension points; this registration API is for teamwork.

## Observability contract

Each scheduled turn has an `assignment_id`, agent, phase and local tick.
`agent_turn` event/trace rows record queued, started, finished, skipped, failed
and cancelled lifecycle stages, with queue and execution durations. Action
turns report the actual `TurnResult` status. Legacy and mock loops are labeled
`legacy` and `scripted` rather than assigned an invented productivity outcome.

`GET /runs/{id}/runtime` summarizes lifecycle rows without rendering artifacts.
It includes stage/outcome counts, peak active turns and median queue/turn time.
The same view appears in teamwork observation and the UI. Historical runs with
no lifecycle rows say `recorded=false`; missing telemetry is not measured zero.
Trace queries can filter and paginate `kind=agent_turn`.

Assignment IDs identify scheduler turns. `turn_id` and `action_id` identify
the model calls and actions inside them. Existing attempt, read, handoff and
write identities remain the detailed provenance contract. `acted` means at
least one successful action receipt; it is not a claim of useful work,
coordination, understanding, or emergence.

## Scope and the distributed boundary

This implementation is one service with event-loop tasks. Teamwork population
is 1–1,000 agents and social population is 3–100. The `AgentWorker`,
`ActivationQueue`, and `CollaborationPort` contracts provide seams for later
distributed adapters. Standalone tests exercise pools using separate SQLite
connections and a host producer on another process.

Teamwork routing resolves the current agent's eligible recipients. Broadcast
addresses each recipient once. The dashboard uses `view=dashboard` on the
replay endpoint, which sends only displayed fields and changes in the current
view. The existing summary and full responses retain archived details.

The dashboard includes the latest agent state and a round number and
distinct-stance count for each saved snapshot. Earlier agent states load from
`GET /runs/{id}/snapshot?round=...`, which returns the last snapshot at or
before the requested position. Metrics use the compact series, and the agent
grid keeps its filter as historical states load. Newly saved snapshots store
their distinct-stance count with the snapshot. The replay query derives the
count for legacy rows with SQLite's `json_each`. [SQLite JSON functions](https://www.sqlite.org/json1.html#jeach)

The dashboard sends message and delivery counts per position. The message
stream requests 50 recorded messages at a time from `GET /runs/{id}/messages`.
Pages use insertion order within the selected position, so later writes
can append to a live stream without moving earlier entries between pages.
Communication views request ranked routes from `GET /runs/{id}/message-routes`
for the run or selected position, optionally filtered by sender. That query
groups identical sender and recipient lists before it counts individual
deliveries. A selected route requests its two latest recorded messages.
Legacy rows derive their recipient count from the stored list.

Finished teamwork dashboards can use the archived observation directly.
A study opts in with `ObservationSpec.dashboard_archive_inputs`, declaring
any files its dashboard checks read in addition to `artifact_names`. The
runner records the local file stamps, shared ledger stamp, next trace
sequence and message count with a stable finalized observation. A terminal
dashboard with matching inputs reads the archived evidence without loading
full trace or message rows. Live runs, older observations without those
stamps, and changed inputs use the current workspace projection. Full and
summary replay can still show evidence from the current workspace alongside
the recorded run.

The teamwork runner registers agent identities, permissions and skills without
opening their private databases. It creates the private harness at dispatch.
An addressed file handoff can write to a recipient's workspace before that
agent runs. A turn releases its local SQLite connection on return, failure or
yield, and the next turn reopens the same store. Recovery preserves working
state for agents with saved harness state.

Independent studies plan the eligible local steps from the participation
policy before enrollment. The activation queue contains eligible turns.
Agents with no eligible turns remain registered for the study and emit zero
worker reservations. A board wait resumes at the agent's next eligible step.
The progress frontier tracks the earliest outstanding eligible step, and
checkpoint recovery retains the original tick rules for older runs.
Observability reports the planned main turns and unassigned slots.

Workers on multiple machines would need shared ownership and budget
admission, a cross-host notification mechanism, and atomic artifact
operations. The current study host holds workspace claims and seen versions
in process memory and persists them at checkpoints. Tool execution still
depends on local `SwarmSpace`, and a cancelled
thread-backed tool can outlive its awaiting coroutine. SQLite writes and full
replay/observation remain single-service scaling limits.

The social loop, legacy prose turns and scripted mocks still exist. They are
preserved study semantics, not evidence that all studies share the action-only
runtime. Migrate them through separate equivalence tests when required.

See [evaluations.md](evaluations.md) for the distinction between runtime tests,
controlled information-flow fixtures, synthetic performance and live behavior.
