# How to choose a swarm architecture

Research and local observations, 30 December 2026 · [Implementation](architecture.md) · [Live studies](evaluations/sdk-and-contributions.md) · [Next experiments](release-plan.md)

**Keep one runtime. Let the study choose how work is divided, how results meet and who decides.** A shared goal describes success. It does not specify who must change which version of a file, what evidence is sufficient or how dissent reaches that person. In a live study a writer could name the better option and still pass without updating its file. The first engineering priority is to close that gap.

## Lessons from other builders

| Source | Design we studied | What to test here |
| --- | --- | --- |
| [SwarmChat repository](https://github.com/Pranjal2041/swarmchat) and [storage experiments](https://github.com/Pranjal2041/swarmchat/blob/main/bench/RESULTS.md) | Threaded messages, channels, direct chat, files, read receipts and live activity. Its storage study compares logs and SQLite under the same message load. | Give each versioned issue a thread. Distinguish sent, delivered, included in a prompt, acknowledged and acted on. Measure persistence latency separately from collaboration quality. |
| [Letta swarm harnesses](https://www.letta.com/blog/swarm-harness/) and [memory documentation](https://docs.letta.com/configuration/memory) | Fresh worker contexts, a coordinator, shared Git-backed memory, direct communication and heterogeneous teams. Memory consolidation can happen separately from foreground work. | Compare private journals with a small shared decision log. Version each claim and allow contradiction and expiry. Never copy a private journal wholesale into shared context. |
| [Anthropic research system](https://www.anthropic.com/engineering/multi-agent-research-system) | A lead decomposes research, gives workers explicit boundaries and synthesizes their evidence. | For a roundup, partition by period and topic. Ask for evidence, primary source, publication date, event date and gaps. Give the editor a coverage table and require a reason for exclusions. |
| [Cursor scaling agents](https://cursor.com/blog/scaling-agents) | Flat coordination and shared locks had costs. The team separated planning, implementation and judging. | Compare an elected integrator with per-file owners and independent reviewers. Measure overwrite conflicts, wait time and changes accepted by another worker. |
| [OpenAI orchestration guide](https://openai.github.io/openai-agents-python/multi_agent/) and [Microsoft design patterns](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/ai-agent-design-patterns/) | A manager can retain responsibility while invoking specialists. A handoff can transfer control. Sequential, concurrent and group discussion patterns have different dependencies. | Keep a request for advice separate from a transfer of ownership. A transfer needs a recipient, acknowledgement, next action, artifact version and a path back when blocked. |
| [Google scaling study, revision 3](https://arxiv.org/abs/2512.08296v3) | Across 260 configurations and six benchmarks, the benefit of multiple agents depended on task structure. | Pair a single-agent baseline with communication-free parallel search and with collaborating teams. Independent scheduling in our runtime still allows communication. |
| [Kimi K2.5 technical report](https://www.kimi.com/en/blog/kimi-k2-5) | A trained orchestrator with fixed workers and a critical-path measure. | Measure time until the last required dependency clears. Our scheduler does not train an orchestrator. Do not reward simply creating more workers. |
| [Why multi-agent systems fail](https://arxiv.org/abs/2503.13657) | Failure categories separate design, inter-agent alignment and verification. | Label the earliest broken step and record downstream impact. Separate an unseen correction from a correction understood but never saved. |

These papers, product reports and documentation describe different workloads. Their results do not predict the quality of this engine.

## Runtime boundaries

1. **Study definition** supplies a common objective, input material, allowed operations, evaluation and an optional stop test. Put domain rules here. A study may ask for one shared document, many independent proposals or a collective decision.
2. **Individual harness** owns a private workspace, notes, tool grants and the bounded prompt. The model chooses actions. The runner validates, executes and records outcomes. Latest messages can leave context while a decision is still pending. The SDK can now keep a few paired measurements visible to a writer during a turn.
3. **Swarm runtime** schedules turns, meters spend, routes messages and file transfers, and checks the latest shared versions. Round scheduling waits for a cohort. Independent scheduling refills free slots while serializing work for each agent. Concurrency is separate from population, communication topology and authority.
4. **Evaluation** checks authorship, structural completeness, objective scores and where configured independent reviews. Count a valid submission only after inspecting the recorded bytes. A declared tool use or a message is insufficient. Keep evaluation criteria outside the agents' editable memory.
5. **Operator view** exposes run state, traces, work and final outputs. The new submission panel distinguishes recorded outcomes from live progress. A consolidated view of unresolved decisions across versions remains open.

## Patterns to compare without forking the engine

| Work | Start with | Who decides | Failure to watch |
| --- | --- | --- | --- |
| Tightly coupled editing | One writer and a separate check | Writer subject to acceptance | Review arrives after the writer's last turn |
| Research, curriculum, startup | Parallel investigations, named editor, independent verification | Editor accounts for coverage and unresolved dissent | Repeated shallow search, missing months, unsupported claims |
| Discovery and prediction | Independent candidate search, then optional peer critique | Frozen validation rule selects one proposal, held-out evaluator scores once | Premature copying, overfit, false attribution |
| Design and storytelling | Independent concepts, selection, production, blind review | Chosen integrator records tradeoffs | Beautiful fragments that do not work together |
| Incentives, networks and collective behavior | Configurable graph, private objectives, visible decisions | Experimental rule such as vote or negotiated consensus | Prompt-induced dominance, coalition effects, reward gaming |

## Next communication contract

This is a proposal. Keep a durable issue record keyed by run, target file, base write and issue ID. Link the sender, intended actor, evidence references and requested decision. Show outstanding issues only to relevant actors. Record delivery separately from inclusion in the actual fitted prompt. Let the recipient accept, reject with evidence, ask for missing material or transfer responsibility. Acknowledgement alone leaves the issue open. Close after a verified replacement write or a documented resolution, with a fresh review if required. Mark obsolete requests when the base changes. Bound rechecks by deadlines and unreserved budget.

Use this record to display **who is waiting for whom, on what evidence, and what changed**. Compute latency for each transition. A delivery receipt cannot demonstrate comprehension. A cited peer read cannot establish causal influence. Use paired communication ablations to study that question.
