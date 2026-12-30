# Design references

Primary sources checked on 2026-12-29. The proposed decisions in
[platform-rfc.md](platform-rfc.md) are this project's synthesis, not guarantees
made by these sources.

| ID | Primary source | Useful principle | Limit |
| --- | --- | --- | --- |
| R1 | [Orleans overview](https://learn.microsoft.com/en-us/dotnet/orleans/overview), [request scheduling](https://learn.microsoft.com/en-us/dotnet/orleans/grains/request-scheduling) | Stable actor identities, activation on demand and serial state ownership | A programming-model reference, not a proposed .NET rewrite; synchronous peer cycles can deadlock |
| R2 | [MCP architecture, 2026-07-28](https://modelcontextprotocol.io/docs/2026-07-28/learn/architecture) | Host/client/server boundary for tools, resources, prompts and discovery | Does not define our context policy or swarm lifecycle |
| R3 | [Agent Skills specification](https://agentskills.io/specification) | Portable procedural packages; progressively load metadata, instructions and resources | Skills do not grant execution authority; inspected `allowed-tools` is experimental |
| R4 | [Anthropic context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) | Bounded context, compact state and retrieval through references | Retrieval/compaction can omit needed information and must be evaluated |
| R5 | [Building effective agents](https://www.anthropic.com/research/building-effective-agents) | Composable primitives and explicit workflow/agent distinctions | Engineering guidance, not a universal architecture benchmark |
| R6 | [Anthropic multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system) | Separate contexts, parallel research, evaluations and cost tradeoffs | Its lead/subagent architecture is a task-specific choice, not our required topology |
| R7 | [Towards a Science of Scaling Agent Systems, v3](https://arxiv.org/abs/2512.08296v3) | Evaluate task/architecture fit and single-agent baselines | v3 reports 260 configurations/six benchmarks; older summaries describe 180/four. Its Independent condition has no peer communication, unlike our independent scheduling |
| R8 | [PostgreSQL SELECT locking](https://www.postgresql.org/docs/current/sql-select.html) | Row-level coordination and queue-like use of `SKIP LOCKED` | Not a generally consistent snapshot or a throughput/fairness guarantee |
| R9 | [AWS transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) | Commit state and outgoing events together | Duplicate delivery still requires idempotent consumers; no AWS service requirement |
| R10 | [JetStream concepts](https://docs.nats.io/concepts/jetstream), [pull consumers](https://docs.nats.io/learn/jetstream/pull-consumers) | Durable positions, acknowledgments and bounded consumption | Candidate broker adapter; broker guarantees do not make arbitrary external effects exactly once |
| R11 | [Temporal durable execution](https://docs.temporal.io/durable-execution), [activity definitions](https://docs.temporal.io/activity-definition) | Durable progress and explicit side-effect/retry boundaries | Consider only for a justified long-lived workflow; external idempotency is still necessary |
| R12 | [A2A specification](https://a2a-protocol.org/latest/specification/) | External agent discovery, messages, tasks and artifacts | Optional interoperability; advertised capability does not demonstrate competence |
| R13 | [OpenTelemetry GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai) | Conventions for model, tool/MCP and agent instrumentation | Old OTel GenAI pages now point to this repository; keep instrumentation mapping versioned |

R1 and R8–R11 concern execution mechanisms. R2, R3 and R12 concern
interoperability. R4–R7 concern agent engineering and behavior. None substitutes
for a deployment failure test or task-specific behavioral evaluation.
