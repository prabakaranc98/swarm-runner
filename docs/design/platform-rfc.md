# Agent platform design proposal

Status: **proposed target**, not implemented distributed functionality.
The [architecture guide](../architecture.md) describes today's one-service
runtime. [References](references.md) records the primary sources behind this
proposal. Local HTTP smoke tests covered 1,000 teamwork agents with scripted
turns, including a run in which every agent participated.

## Objective

Support independent agents that collaborate through a logical shared board,
exchange addressed messages, use approved capabilities and preserve private
state. A use case supplies goals, tools, skills, context, constraints and
evaluation. Infrastructure supplies execution and coordination guarantees.

“Any number” means configurable logical population with bounded active work,
not infinite capacity. “Any use case” means extensible contracts with capability
checks and validators; tools and instructions alone cannot guarantee success.
The current limits are 1–1,000 agents for teamwork and 3–100 for social experiments.

Keep Python/FastAPI and the standalone turn loop. Start with one service and
make durability explicit before adding distributed workers. A scheduler grants
capacity, not work roles. Centralized, decentralized and hybrid coordination
can be study policies; the platform does not silently appoint a planning agent.

## Target structure

```mermaid
flowchart TB
    Client[UI / API / experiment runner] --> Control[Versioned run definitions and admission]
    Control --> Ready[Durable ready queue and timers]
    Ready --> Workers[Pooled workers activate an agent identity]
    Workers --> Runtime[Agent runtime: load, observe, act, checkpoint]
    Runtime --> Context[Bounded context and private memory]
    Runtime --> Capabilities[Local tools / MCP / skill resources]
    Runtime --> Budget[Provider and tool quotas]
    Runtime --> Board[Scoped board / messages / claims]
    Board --> Ready
    Runtime --> State[Checkpoints and effect receipts]
    Board --> Artifacts[Versioned metadata and artifact blobs]
    State --> Events[Durable events and outbox]
    Events --> Views[Replay / metrics / evaluation projections]
    Views --> Client
```

The control plane manages definitions, identity, capabilities and quotas.
Workers execute turns. The board supplies shared state and communication.
Observers consume evidence. These remain modules in one process initially.

## Decisions and tradeoffs

| ID | Proposed decision | Reason | Cost / acceptance requirement |
| --- | --- | --- | --- |
| D01 | Stable logical agent; activate only for ready work | Dormant population need not consume a process, task or open database per agent | Requires checkpoints and activation ownership; prove restart/restore and bounded dormant resources |
| D02 | One active turn per identity by default | Coherent private state with parallel peers | Use asynchronous peer messages; duplicate owners must not commit concurrently |
| D03 | Event-driven ready/wait lifecycle; round scheduling remains a study adapter | Avoid idle model polling and global barriers | Durable timers/cursors and lost-wakeup tests |
| D04 | Scoped board topics, direct messages and artifact references | Shared access without mandatory all-to-all prompt copying | Visibility becomes a measured study condition; bound fanout and backlog |
| D05 | Versioned agent, use-case and run specifications | Reuse execution across domains and reproduce conditions | Validate/pin contracts; prove two unrelated domains without domain-name dispatch branches |
| D06 | Capability gateway for local tools/MCP; skills remain procedural packages | Common policy, schemas, receipts and diagnostics | Discovery/authentication adapters; local and MCP contract parity tests |
| D07 | Bounded context projected from durable resources | Large histories/catalogs stay outside every prompt | Retrieval/compaction omission controls and logged context manifests |
| D08 | At-least-once work delivery with deduplicated transitions and explicit effect semantics | Crash recovery without assuming delivery happens once | Ambiguous external effects require reconciliation rather than blind retries |
| D09 | PostgreSQL-first coordination for a multi-worker service profile; broker behind a port | Transactions can cover leases, claims, budgets and outbox | Measure contention/fairness; retain SQLite for the local lab |
| D10 | Immutable blobs with versioned artifact metadata | Shared work can outlive a local filesystem | Compare-and-set and ownership fencing; test stale writers and provenance |
| D11 | Fair quotas across tenant/run/provider/tool | Population cannot create unlimited calls or spend | Test starvation, reservation contention and unknown usage |
| D12 | Versioned evidence events plus independent read projections | Change dashboards/instrumentation without changing recorded truth | Full/paged count agreement and side-effect-free historical replay |
| D13 | Separate task validators and behavioral evaluation | Successful execution is not useful collaboration | Single-agent, withheld/perturbed information and matched-policy controls |

D01–D02 use ideas from [Orleans](https://learn.microsoft.com/en-us/dotnet/orleans/overview).
The [scheduling documentation](https://learn.microsoft.com/en-us/dotnet/orleans/grains/request-scheduling)
also motivates avoiding circular synchronous peer waits. We are borrowing a
programming model, not adopting a different language/runtime.

## Proposed contracts

These names are design contracts, not additional supported API fields today.

| Contract | Contains |
| --- | --- |
| `AgentSpec` | Template/version, model profile, capability/skill refs, context and memory policies, execution limits; optional experimental goals/roles |
| `UseCaseSpec` | Goal/input schema, output contracts, environment requirements, optional phase/completion rules, success validators and behavior measures |
| `RunSpec` | Resolved use case, population composition, seed, topology, coordination/scheduling policy, budgets and corpus/spec versions |
| `Activation` | Tenant/run/agent identity, cause event, checkpoint version, ownership fence, deadline and trace context |
| `ContextSnapshot` | Selected memory/messages/resources and their versions, content presented, size, omission/compaction metadata |
| `Action` / `ActionReceipt` | Typed request, stable operation ID, resource versions; outcome, effect identity, result refs, usage, latency, uncertainty and retryability |
| `Checkpoint` | Private state version, consumed cursors, pending waits/effects and resumable continuation |
| `BoardEvent` | Event/schema ID, producer, scope, subject, causal parent, payload/artifact refs and scoped sequence |

Agent identity is separate from its local storage path and worker. The study
runner registers logical identities up front and provisions private execution
state when an agent takes a turn.
Population minima belong to each use case: a general runtime should permit a
single-agent baseline even when a particular social study requires three peers.

## Tools, MCP, skills and context

| Surface | Meaning | Host responsibility |
| --- | --- | --- |
| Local tool | Executable operation | Typed arguments/results, resource scope, permissions, effect classification |
| MCP connection | Adapter to external tools/resources/prompts | Version negotiation, discovery, namespacing, credentials, deadlines and normalized receipts |
| Skill | Versioned instructions and optional scripts/resources/assets | Metadata discovery; instructions/resources loaded when selected; scripts need normal execution permission |
| Context resource | Data the agent can retrieve | Scoped reference, version, provenance, freshness and size budget |
| Model adapter | Completion/tool-request transport | Reserve before dispatch; correlate each physical attempt and usage |
| A2A adapter | Interface to independently operated agents | Optional external discovery/task/artifact mapping |

[MCP](https://modelcontextprotocol.io/docs/2026-07-28/learn/architecture) provides
integration primitives while the host controls context/execution policy.
[Agent Skills](https://agentskills.io/specification) packages progressively loaded
procedures. A package's tool list must not automatically grant permissions.
[A2A](https://a2a-protocol.org/latest/specification/) is an optional external
interoperability boundary rather than the internal scheduler.

Generate available-action guidance and tool schemas from the same registry used
for dispatch. Pin schemas, connections and skills in the run. A use-case plugin
should not maintain a separate hand-written authoritative tool list. Preflight
must reject missing capabilities; execution checks remain necessary afterward.

## Lifecycle, delivery and recovery

Durable agent states are `ready`, `running`, `waiting`, `finished`, `failed`
and `paused`. A wait can depend on a message/topic/artifact, timer, external task,
tool result or user input.

1. Claim ready work with a lease/fence. Load the checkpoint and pinned manifests.
2. Build bounded context, admit model/tool calls and execute requested actions
   through ports. Record their receipts and uncertainty.
3. Commit checkpoint, consumed cursors, waits and outgoing event records together.
4. Release capacity. Matching committed events/timers make the identity ready.

Subscription registration must recheck events after the observed cursor in the
same transaction as the wait state. An event racing with registration must not
strand an agent. Coalesce repeated wakeups and rate-limit message storms.
Waiting should not require repeated model calls asking whether anything changed.

Use per-agent/scoped ordering and causal IDs. Avoid a global total order for all
runs. A serial agent publishes a request and waits for a correlated reply
instead of holding a turn while synchronously invoking a peer.

The board is a logical workspace with scoped messages, proposals/claims and
artifact metadata. Large bodies stay in artifact storage. If N agents each
publish r events reaching d readers, delivery work scales with N×r×d. Full
broadcast uses d=N−1. Bounded subscriptions and retrieval avoid making that
quadratic pattern the default; broadcast remains an explicit study condition.

Persist claims and read/version state. Reject checkpoint/artifact writes from
old ownership fences. A resumed stale worker cannot replace current state.
Commit outgoing event records with state via an outbox, then publish them
asynchronously; [AWS's outbox guide](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)
explains the database/broker write gap. Deduplicate repeated events by stable ID.

Database fencing cannot undo an external effect. Classify operations as
read-only, idempotent, externally deduplicated or non-idempotent. If a side effect
may have happened but its receipt was lost, record `unknown` and reconcile it.
Do not blindly replay it. [Temporal's activity guidance](https://docs.temporal.io/activity-definition)
provides a useful reference for retry/idempotency boundaries.

## Context and capacity

Separate durable private state, agent-authored notes, event history and prompt
working context. Shared knowledge is a separately scoped resource. A context
builder selects current constraints, relevant memory, unread events and
tool/skill metadata within an enforced budget, then retrieves needed bodies.
Record the versions/content actually presented and any omissions. Summaries
point to original evidence rather than silently replacing it. This follows the
retrieval/compaction approach in [Anthropic's context guide](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents).
Start with indexed metadata/direct reads; add retrieval indexes when measured
tasks justify them.

Track logical population, ready work, active turns and in-flight calls as
separate capacities. Fair admission combines worker slots, tenant/run quotas,
provider request/token rates, tool limits and known/unknown budget allocations.
As a steady-state planning approximation, target rate λ and occupied-slot
latency L require roughly λ×L slots; real sizing needs tail/burst measurements.
Backpressure must replace unbounded futures, prompts and queues.

| Stage | Choice | Exit gate |
| --- | --- | --- |
| Local lab now | Existing runtime, SQLite and files | Current correctness/API tests and explicit limits |
| Durable single service next | Store ports, ready/wait state, timers and checkpoints | Process-kill/restart, lost-wakeup and uncertain-effect tests |
| Multi-worker service | PostgreSQL coordination, pooled workers and blob artifacts | Competing-owner, partition, fairness, outbox and load tests |
| Broker when justified | Durable broker adapter such as JetStream | Deployment-specific loss/redelivery, ordering and backpressure tests |
| Long-lived workflows if needed | Evaluate a Temporal adapter | Replay cannot re-run accepted model/tool effects |

[PostgreSQL documents queue-like `SKIP LOCKED` use](https://www.postgresql.org/docs/current/sql-select.html),
not a throughput guarantee. A later [JetStream adapter](https://docs.nats.io/concepts/jetstream)
can supply durable consumption without owning authoritative agent state.
Choose additional infrastructure after profiling the actual workload.

## Observability and behavioral acceptance

Keep application evidence events versioned and map them through a separate
[OpenTelemetry GenAI adapter](https://github.com/open-telemetry/semantic-conventions-genai).
Correlate run/agent, activation, attempt, effect, message, resource version and
causal parent. Put unbounded identity dimensions in traces, not metric labels.
Measure queue/wakeup latency, capacity, usage/unknown reservations, tool outcomes,
redelivery, conflicts, fanout, context size and independently checked results.
Record observable decisions/actions; hidden model reasoning is not required.

Use separate projections for dashboards, exports and paged replay. Diagnostic
sampling must not discard required effect/accounting evidence. Scope content
capture and filter credentials. Capability advertising and a successful action
receipt are not measures of competence or useful collaboration.

[The scaling paper, v3](https://arxiv.org/abs/2512.08296v3) motivates evaluating
task/architecture fit rather than assuming more agents help. Its Independent
condition has no peer communication; our independent scheduling permits shared
board collaboration. Keep infrastructure capacity, useful speedup and behavior
quality as separate measurements. Use [matched controls](../evaluations.md).

| Fault | Acceptance test |
| --- | --- |
| Crash after state commit/before publication | Outbox resumes; transition and event IDs are not duplicated semantically |
| Old worker resumes after lease loss | Stale fence cannot commit |
| Tool succeeds but response is lost | Known ambiguous effect; no blind non-idempotent duplicate |
| Publish races with wait registration | Agent remains ready or wakes from its durable cursor |
| Missing provider usage | Reservation remains accounted under existing stop/retry rules |
| One run floods work | Other runs receive their configured fair share |
| Compaction omits needed information | Perturbed/withheld facts expose the failure and context manifest |
| Mid-run capability/spec update | Pinned version or explicit recorded migration |
| Historical replay | No provider/tool execution or source-artifact mutation |

Next proposed scale cells: 100/1,000/10,000 logical identities at fixed active
capacity, sparse topics and different ready/dormant ratios. These are tests to
perform, not results already obtained. Real-model cells require separate budgets.

## Migration order

1. Preserve the standalone turn loop, normalized receipts, strict admission and
   historical replay compatibility.
2. Add versioned specifications and capability/context/checkpoint ports. Generate
   tool guidance from the resolved registry; implement local/MCP/skill adapters.
3. Move runtime assembly behind activation; stop eagerly creating every private
   harness/database. Add durable ready/wait state and resumable cursors locally.
4. Prove process recovery, stale-owner rejection, lost-wakeup handling and effect
   reconciliation before remote workers.
5. Implement PostgreSQL/blob adapters with atomic leases, claims, reservations
   and outbox. Profile before choosing broker/workflow infrastructure.
6. Add A2A only for an external-agent use case. Migrate legacy/social paths with
   equivalence tests and domain-specific observers, retaining old API adapters.

The standalone path has SQLite-backed activations, inbox cursors, waits,
bounded worker slots, and explicit reconciliation. The scheduler's
`ActivationQueue` interface keeps lease and inbox transactions in the
host adapter. Two local pools can discover each other's commits through
notifications or bounded queue rechecks. Independent lab studies
use the same activation pool. They can resume from a sealed main-phase
checkpoint and reclaim a reserved slot that never began. The effect journal
records provider reservations, action intents and returned receipts. A sole
begun provider-backed action turn can resume from a saved reply or acknowledged
action. The cursor carries the remaining actions and budget accounting across
the restart. Checkpoints also let independent studies continue after settled
main work, between blog rounds, between completed critique cycles, and before
finalization. Concurrent begun turns, uncertain operations, legacy active turns,
and interruptions within synchronized phase work still require review. The lab supports up
to 1,000 teamwork agents per run. A private write such as a delivered handoff can create
the recipient's files before its first turn. Each running turn opens its
private store on first use and releases the connection when it settles.

The per-run work board implements agent-authored requests, optional suggestions,
explicit claim and release, and completion tied to a shared file version. A
single transaction records a work item's update and stable operation receipt.
Independent agents can yield their slot until a work item advances past a
specified revision or a deadline elapses. The activation store checks for a
newer revision while registering the wait and persists the wake reason across
reservations and restarts. The board update and activation notification are
separate local transactions. A surviving action cursor can replay the board
operation by ID through the notification boundary. The activation store treats
replayed topic revisions as duplicates. Once recording begins in the agent
journal or visible tool trace, the runner needs a new acknowledged cursor to
resume. A transactional outbox remains part of the multi-worker design.
