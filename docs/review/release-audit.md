# Swarm runner 0.4.0a4 · engineering audit

**Recommendation — continue the local alpha.** Prioritize giving the right recipient a usable turn before increasing population or prompt size. Keep model behavior free. Test what information and actions a recipient actually had available.

[Inventory](release-evidence.json) · [Historical risks](runtime-risk-register.md) · [Claude studies](claude-studies.md) · [Dashboard](http://127.0.0.1:4317/evaluations)

## Scope and interpretation

Read-only review of 131 distinct finished runs configured with live providers, including attempts that failed before a reply. The main database contributes 115 runs, with 41 passes on 111 scored runs. Two SDK archives contribute 16 more, with eight passes on 15 scored runs. The UI reads the main database only. Across the three archives, 56 runs completed and 49 met their recorded task check. Five have no task score. These are historical counts across changing goals, evaluation rules, transports and budgets. A structural pass cannot establish editorial quality.

Of 50 records with an acceptance gate, 11 passed. Two had all files approved but insufficient distinct reviewers. Of 18,750 addressed deliveries, 2,610 had no later recipient prompt. Legacy records use prefix matching, newer records carry references. Among 396 tagged single-recipient deliveries, 362 reached a prompt in full and 24 had no later prompt. Matching cannot demonstrate comprehension. There were 102 incoming handoffs, 30 verified reads, 15 verified acceptances and five citations in shared writes. These categories can overlap. Some handoffs require no write.

## Checks and next experiments

Paths below refer to engine/swarm_lab unless otherwise indicated. A code path, a test and an observed live use are different evidence.

| Area | Current evidence and limits | Next falsifiable test |
| --- | --- | --- |
| 1. Agent runtime | harness/agent_turn, durable_turn, activation_store, budget. An actor can run with one participant. Durable paths support receipts and interrupted work. Separate social and teamwork paths remain. Local budget estimates can miss unknown provider usage. | Kill the worker at each effect boundary. Require no duplicate committed write, no unaccounted attempt and an explicit blocked state when uncertain. |
| 2. Harness and memory | harness/memory, agent_store, self_management. Working memory compresses on overflow. Synchronized work consolidates periodically. Keyed notes and tool outcomes reconcile some stale values. No idle reflection or arbitrary self-rewrite. No successful context_focus call in this archive. | Place a superseded fact before compaction, then require the latest value and citation. Compare recall, tokens, stale claims and recovered source IDs. |
| 3. Tools, skills and MCP | harness/local_code exposes allowlisted file commands and bounded Python on macOS. This is narrower than an interactive Bash shell or persistent REPL. 40 successful bash, 70 python, 30 Firecrawl searches and 855 skill reads. mcp_tools binds operator-configured read-only tools. | Exercise real MCP timeout, cancellation, oversized output and permission denial. Keep credentials, other agents' files and host writes inaccessible. |
| 4. Swarm runtime | scheduler, durable_scheduler, teamwork and workflow provide rounds, independent scheduling and sequential dependency stages. Peak recorded simultaneous invocations reached ten. No distributed throughput claim. | Inject provider stalls and compare queue time, utilization, settlement and recovery at fixed concurrency. |
| 5. Communication | communication_audit, work_board, changes and participation. Routed messages, direct requests and versioned transfers exist. A late request can still die in the queue. | For required requests only, reserve one bounded recipient opportunity or report a named blocker. Compare response, revision and verified transfer rates against unchanged scheduling. |
| 6. Architectures | workflow, topologies, collective, repair and disputes. Dependency checks, voting, peer review and selection exist. A successor inherited weights without improving. Composition is partly study-specific. | Use the same task and cost cap across independent, board, delegation and debate conditions. Verify the topology and who saw which version. |
| 7. Social dynamics | incentives and scripts/dynamics.py contain scoring and social conditions. Naming and majority have traces. No live public-goods or competing-incentives evidence here. | Randomize speaking order, participant labels and reward rules over repeated seeds. Report score, dissent, contribution concentration and adoption of others' results. Never infer motives from volume. |
| 8. Use cases | See table below. Product files need domain checks in addition to existence and peer votes. | Freeze an output and measure it independently. Require an executable, rendered or cited artifact as appropriate. |
| 9. Evaluation | scripts/audit_runtime, compare_results, release_evidence, harness/output_evaluator. Runtime validity and task success already diverge. | Separate primitive correctness, prompt exposure, delivery, output utility and cost. Blind human review to model and team size. Include failed and unscored attempts. |
| 10. UI | src/components/lab already includes communication graph, timelines, message exposure, outputs, comparison and parallel views. Evaluations now separates scored misses from unscored runs. No unified live dependency and memory history. | Select one failed output and trace the missing input through request, prompt, action, receipt and revision without reading SQLite. |
| 11. Scaling | Tests cover scheduling mechanics at larger populations. Five-agent Claude studies ran live. Request overlap is distinct from useful parallel work. | Compare 1, 5, 6 and 7 agents at equal total cost, then vary context and time separately. Track unique work per dollar, quality, wall time and failure counts. |
| 12. SDK and delivery | sdk.register_document, register_study, workflow and wheel installation work locally. Custom writers require an explicit trusted declaration. No public release or independent onboarding study. | Have a new developer register an unseen task, preview, run, inspect, export and reproduce its score without editing the engine. |

## Use-case coverage

| Study | Runs | Passed / scored | Independent check to retain or add |
| --- | ---: | ---: | --- |
| calendar_studio | 17 | 1 / 16 | Render all months and verify weekday alignment, locale and print layout |
| capstone_roundup | 9 | 1 / 9 | Audit dated sources across quarters, claim support, coverage and rendered legibility |
| curriculum_2027 | 1 | 1 / 1 | Verify prerequisites, assessment alignment and project reproducibility |
| dispatch_search | 23 | 21 / 22 | Compare new held-out cases against exact WSPT and validation-selected grid search |
| event_programme | 1 | 0 / 1 | Check every capacity, room and scheduling constraint independently |
| fuel_economy | 10 | 3 / 10 | Freeze the time split and compare held-out error against naive and regression baselines |
| majority | 2 | 0 / 2 | Recompute outcome and agreement from eligible participants |
| market_order | 15 | 8 / 14 | Recompute totals, constraints and the last correction from the source records |
| mechanism_vote | 5 | 1 / 5 | Check eligibility, exact revision, threshold and treatment of dissent |
| naming_game | 4 | 1 / 4 | Measure convergence, stability and label sensitivity |
| newsletter | 29 | 9 / 28 | Verify source coverage, distinct audiences and editorial revision |
| product_3d | 4 | 1 / 4 | Render multiple views and verify dimensions, geometry and manufacturability |
| startup_studio | 8 | 2 / 7 | Exercise the landing page and prototype, then verify positioning claims |
| storyboard | 3 | 0 / 3 | Check continuity, complete frames, legibility and export |

No separate live study was found for general application development, network interventions, scientific discovery or self-editing harnesses. Each needs its own task definition, verifier and baseline.

## Engineering changes and limits

- A document preview now checks scheduled publication access for work runs. Observation experiments can intentionally withhold access. This checks declared capacity. A custom tool's implementation can still fail.
- The repair scheduler now allocates additional eligible peers when distinct reviewers are missing, including a reserve after silence. It excludes authors, occupied actors and reviewers already counted. It leaves objections intact. On two previously failed fuel-economy records the planner now finds one additional eligible reviewer. This changes the opportunity to review. Neither historic verdict changed.
- The 1,800-character capability section used to cut off late entries. It now reserves tool identities, scopes and skill versions before sharing remaining space across descriptions. If identities alone exceed that target, the overall context limit still applies. Full instructions require a skill read.
- The new dashboard groups results by study. Stop reasons identify where execution ended. A root-cause diagnosis still requires the trace.

Reproduce the inventory from the checkout with the private archives available.

```sh
engine/.venv/bin/python engine/scripts/release_evidence.py engine/data/runs.sqlite .swarm-lab/recordings/2026-12-30/*/runs.sqlite
```

The script opens read-only transactions, deduplicates run IDs and exports aggregate counts. It excludes scripted providers. Engineering regression tests include offline fixtures and saved live records. No new paid trials were used to estimate improvement.

## Verification

The offline engine suite passed 642 tests with 30 skips. A separate overlapping run enabling archived trace cases passed 120 tests with only the paid Mistral probe skipped. Do not add the totals. Test maintenance covered renamed or reordered checks, validation before dispatch, blank writes rejected before persistence, phase markers after delivery headers, registry isolation and offline restoration of historical search grants. Lint and the production web build passed. Headless Chrome verified the 12 main-database study links, totals and page width at 390 and 1280 pixels. A clean installation of the 0.4.0a4 wheel passed offline previews with five, six and seven participants.
