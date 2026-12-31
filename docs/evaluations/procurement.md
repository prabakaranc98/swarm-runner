# When evidence reaches a writer but the decision stays wrong

30 December 2026 · [Try the SDK](../../examples/README.md) · [Release gates](../release-plan.md) · [Architecture patterns](../swarm-architecture-patterns.md)

**The subsequent Luna-only team validated all six orders.** The earlier mixed-model trials below produced two validated orders, six misses and one provider interruption. Changes to the harness and sampling prevent a causal comparison across models.

## Luna-only trials

Three trials per schedule, two rounds available, same documents and grader. The six trials used 143 Luna calls, 203,833 tokens and an estimated $0.02494. Fifteen shared orders were saved. One additional private note was excluded. Five of the six final writes cited messages from both specialists.

| Run | Schedule | Rounds completed | Shared writes | Seconds |
| --- | --- | ---: | ---: | ---: |
| ca2b3ad8 | Final writer | 1 | 2 | 10.34 |
| c0e2fa1b | Parallel | 2 | 2 | 20.42 |
| c7f540cf | Parallel | 2 | 2 | 27.18 |
| 8be1669e | Final writer | 1 | 2 | 15.01 |
| f8ab4d72 | Final writer | 2 | 4 | 24.87 |
| 4bee3c44 | Parallel | 1 | 3 | 12.63 |

Only f8ab4d72 reached the final-writer barrier. Both specialists finished at events 141 and 151 before the writer started at 153. It replaced ash at $204 with oak at $192 and cited both inputs. This does not exercise every step-limit fallback.

A second SDK task exposed a different failure. The Luna team in bf0275f7 called the session scorer 18 times on seven distinct triples. It saved B,C,F for 23 points despite discussing A,D,F for 26. An independent occupied-hour check over all 35 triples found eight feasible triples and a unique optimum of B,C,E for 27. The missing four points reflect both incomplete exploration and a missed revision.

## Earlier mixed-model trials

## The study

One writer (a000, GPT-6 Luna) can edit the shared order. Two specialists have separate documents available via context_read. The attendance specialist (a001, Mistral 5 Flash) has the final demand of 126, replacing a preliminary 100. The freight specialist (a002, Mistral 5 Nano) has flat fees. All see the quotes and common goal. The engine contains no procurement logic. The SDK example defines permissions, the documents and the grader.

The minimum is 16 oak crates at $12 with no fee, or $192. Ash costs 11 × $17 + $17 = $204. Elm costs 7 × $29 + $8 = $211. The grader checks the saved vendor, crate count, demand, fee and cost and requires a 40-character reason. It cannot certify that an explanation is sound.

Across nine runs we recorded 452 model replies (145 Luna, 152 Flash, 155 Nano), 697,341 tokens, 70 messages and 17 shared writes. Local metering estimated $0.12385. The rejected provider call supplied no usage. Actual billing may differ.

| Run ID | Condition | Replies / messages / writes | Outcome |
| --- | --- | --- | --- |
| bd7b8e8d3caa47f28a8a6962605256eb | 3 rounds, tracked requests | 76 / 19 / 0 | No shared order |
| d80eaca341e64218bc393663bf75d22c | 3, direct recall and file cue | 68 / 7 / 1 | Elm, 100 units, $145. Both requests remained open |
| 9fbe79f033904169894b9dc2eab05b93 | 3, ordinary messages | 71 / 4 / 2 | Ash, $187. Missing freight |
| 6e5c87254a1d47328b6404cf70067a90 | 3, writer scheduled last in round 3 | 43 / 11 / 3 | Validated in round 2 after two cited revisions |
| ef75d90d366c428aae07b7703d49e432 | 2, writer last | 49 / 4 / 1 | Ash, 100 units, $153. Neither specialist sent evidence |
| 02d6639fbe184646897c8feb647d3f0e | 2, parallel | 25 / 9 / 1 | Validated in round 1. Cited both specialists |
| 0a8aa112b5434b6fbf65bb179fffcc74 | 2, writer last, evidence excerpts | 51 / 5 / 5 | Elm, 100 units, $153. Only freight sent |
| d89003e9b46f4c93ba2b6851c25b0872 | 2, final peer message opportunity | 33 / 6 / 3 | Saved ash at $204 while recommending oak at $192. Writer ran out of steps |
| 6858fc547d2a4b4c877a8ef55943782d | 2, installed 0.4.0a2, reserved writer steps | 36 / 5 / 1 | Mistral HTTP 402 before the final writer turn. Provisional draft only |

## What the traces establish

- **Timing matters.** In d80eaca3 the writer received the correction from event 257 and passed at 327. The request at 394 had no later writer prompt. These require different fixes.
- **Parallelism can preserve dependencies.** In ef75d90d peers finished at 230 and 237 before the writer began at 239. Yet 11 and 12 context reads produced no specialist messages. Scheduling alone cannot ensure delivery. Both successful studies finished before a final scheduling barrier could help.
- **A version is observable.** In 6e5c8725 the freight specialist challenged v1 at 115 and v2 at 179. Writes at 134 and 210 changed the bytes and cited the respective requests. A citation establishes a link. The independent grader establishes the numeric outcome. Neither establishes causation.
- **A last chance to communicate can be used.** In 6858fc54 the attendance specialist received a metered final prompt at 183 and sent a versioned correction at 195 after using its last tool opportunity. The writer's reserved submission opportunity still needs live verification.

## Next comparison

Freeze the example and wheel. Run repeated matched cases with a single agent given all evidence, parallel specialists with ordinary messages, parallel specialists with tracked requests, and tracked requests with a final writer. Vary quote order, demand and fees, including cases where the first draft is already right. Allocate the same per-case budget, cap retries and record stop reasons and provider interruptions separately.

Measure each necessary fact from private read through sent message, prompt exposure, response, saved fields and independent recheck. Track time to a valid order, unnecessary reads, revisions after a valid draft, contradictions between fields and prose, total cost and abandoned runs. Test a second domain before promoting any policy to a default. Preserve the original artifacts and keep raw logs private.
