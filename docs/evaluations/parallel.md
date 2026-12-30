# Do all ten agents run together?

**Yes, when the study allows ten concurrent turns and all ten have work ready.** In one live trial all ten had a model call in flight together for 3.76 seconds. The same team with four slots reached four calls together for 28.83 seconds. The number of agents and the concurrency limit are separate controls.

## Same task, two limits

The trials ran sequentially on the local runtime. Both used ten agents, one independent step per agent, seed 7, identical starting weights, prompts and tool grants, and a $0.20 estimated ceiling each. Each step allows several model calls. Agents a000, a002, a004 and a006 ran OpenAI Luna. Agent a001 ran Mistral Large, a003, a005 and a007 ran Flash, and a008 and a009 ran Nano. Both trials recorded replies on all ten identities, no transport failures and no overlapping turns within an identity.

| Observed | [Four slots](http://127.0.0.1:4317/runs/dd6d1f5aa2144f2c84347cd5cef9cb8f#work) | [Ten slots](http://127.0.0.1:4317/runs/93ca79e34522486ba0a25cbf2ba917c4#work) |
|---|---:|---:|
| Peak active turns / model calls | 4 / 4 | 10 / 10 |
| Median admission wait | 7.96 s | 0.47 ms |
| Longest admission wait | 20.11 s | 0.47 ms |
| Occupied slot time | 90.69% | 37.87% |
| Run elapsed | 38.69 s | 36.38 s |
| Replies / invalid replies | 48 / 12 | 40 / 11 |
| Missing file reads / rejected writes | 3 / 7 | 11 / 2 |
| Agent authors of shared files | 8 | 7 |
| Tokens / estimated USD | 65,189 / $0.01789 | 58,892 / $0.01896 |
| Held-out cost across 12 instances, lower wins | 1,811.667 | 1,811.667 |

The ten-slot trial saved 2.31 seconds (6%). Its last agent, a005, finished 12.47 seconds after the previous one. Both teams chose weights [1, 0] against a starting cost of 2,307. Neither sent a message. These trials measure concurrent search and file use. They do not demonstrate consensus or a general speedup. The two runs generated different amounts of work. Repeat with multiple seeds and alternating trial order before choosing a default.

## How parallelism is maintained

1. [SwarmHarness](../../engine/swarm_lab/harness/swarm_harness.py) binds identities to private memory, tool permissions, goals and files. Models are routed per agent. Shared files and board messages expose particular work to peers.
2. In [round mode](../../engine/swarm_lab/harness/scheduler.py) the runtime queues eligible agents together. An asyncio semaphore limits simultaneous turns per run. A lock serializes each agent. The next waiting agent enters as soon as a slot is free. All eligible turns must finish before a new round. One slot covers a whole turn, including multiple calls, tool work and retry waits.
3. In [independent mode](../../engine/swarm_lab/harness/study_scheduler.py) each agent has a local step counter. The [durable scheduler](../../engine/swarm_lab/harness/durable_scheduler.py) leases ready activations up to available capacity. A waiting agent can release its slot and wake on a board revision or deadline. No main-step barrier forces faster agents to wait for slower peers. Final evaluation still depends on the last outstanding work.
4. [Budget admission](../../engine/swarm_lab/harness/policy.py) reserves capacity before generation and accounts for reported usage afterwards. The model awaits can overlap. Local synchronous work and storage can still serialize. These are asynchronous workers in one process. The limit applies to a run, so multiple runs can overload the same provider.
5. The separate [social speaker loop](../../engine/swarm_lab/harness/engine.py) uses a per-round semaphore. Two historical 36-agent trials lacked start and end traces for model calls. Timing has been added for future live social runs and awaits a new live social validation.

## Where time goes

The [mixed storyboard](http://127.0.0.1:4317/runs/5b663cee21eb4c488239f5837b65008f#work) recorded 30 turns with four slots. The first nine finished by 78.99 seconds. The cast artist a001 finished at 125.03 seconds. The next round started at 125.05 seconds. Three slots were idle for about 46 seconds while the team waited. The full run recorded 121.27 seconds with four calls in flight and 86.03 seconds with just one. Overall slot occupancy was 69.49%. The independent dispatch trial above also had a slow final turn despite having no intermediate barrier.

Across the [initial 46](live-release.json), [three board attempts](live-boards.json) and [two slot trials](live-slots.json), 45 of 51 attempts showed overlapping calls. The other six were two solo trials, two failures before generation, and the two historical social trials without timing. No measured trial exceeded its configured slots. No agent was observed in two turns at once.

**Priorities**. Have readers wait for the file version they need. Reserve time for independent review of the latest draft. Separate independent work from explicit decision points. Track slow turns by model, tool, retry and phase before setting deadlines. Add provider-wide request and token limits across runs.

## Inspect or repeat

Open **Who did what → Parallel execution** on a team run. Select a bar for the agent's activity and hover for timing. The timeline updates every five seconds while expanded on a live run. It ends at the last recorded event. Queue time measures scheduler admission. Occupancy divides total active turn seconds by slots times the measured trace interval. End-to-end elapsed time includes setup and finalization.

[Raw summaries and per-agent intervals](parallel.json) use client invocation start and return or failure, including each retry. The verified single-request route uses dispatch and settlement, excluding input counting. Calls in flight do not establish simultaneous provider GPU execution. Incomplete traces and interrupted runs need manual inspection.

```sh
engine/.venv/bin/python engine/scripts/parallel_audit.py dd6d1f5aa2144f2c84347cd5cef9cb8f 93ca79e34522486ba0a25cbf2ba917c4
engine/.venv/bin/python engine/scripts/live_scale.py
```

The first command reads local traces. The second previews the mixed comparison. Adding `--live` to the second command spends provider credits. The older single-provider six-condition design is available via `--baseline`.
