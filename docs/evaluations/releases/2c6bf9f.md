# 31 December 2026 · Coordination and SDK recheck

**Keep the private alpha.** The original market crash is fixed. Keep synchronized rounds as the baseline for joint delivery when agents need a last opportunity to react. Keep independent scheduling available for experiments. One of three independent starts stopped on cost, and all three had late deliveries. Three pairs give a diagnosis, not a general ranking.

[Interactive timelines and checklist](2c6bf9f.html) · [Software and study checks](2c6bf9f-checklist.md) · [Trace summaries](2c6bf9f-live.json) · [Original failure and LangGraph comparison](3830b33.html)

## What changed

- Both execution loops record the first over-limit request as a skipped action. An action that never ran has no tool effect. The previous collective path sent an unsupported event type to the trace validator and cancelled the run.
- The collective prompt receives instructions for granted tools from the harness. The same market grants now work without attempting denied claim and inspection tools. Concurrent stale writes remain visible and are still refused.
- The SDK accepts a public projection for a document's private measurement tool. The study controls disclosure. Shared deliverables can use measurements without requiring an individual submission from every agent.
- The SDK preview and launcher declare output paths. The operator selects a campaign explicitly. The dashboard checks saved file identities and replays measurement counters without importing the original study. Dynamic submission paths outside the declared set still need an explicit allowlist.
- A generality reviewer tested a different tool and a museum message. We reproduced missing legacy inbox receipts, discarded references, invalid tool-name types and missing counters after restart. The fixes check fitted prompt text, restrict citations to displayed references, reject malformed action batches and use stored counters for unregistered studies. Earlier runs without tagged messages cannot establish full delivery.

## Live evidence

Nine additional private Sonnet 5.6 runs used 520 calls with an estimated cost of $3.462088. Eight passed their configured checks. One stopped on the budget. Across the $15 allocation including the prior visibility study, recorded estimates total $8.917430 plus $0.201530 reserved for eight earlier calls without confirmed usage. These figures are local estimates. The previously interrupted scheduling start remains in the earlier timeline. It has no finish timestamp and is excluded from finished history.

Tests were run incrementally. The first two market retries used the original permission set after the crash and instruction fixes. The third added message IDs to the legacy path. Later receipt and malformed-input fixes were checked offline. A matched pair from the earlier study supplies seed 72. The fresh SDK pair had the same evidence tool, output and budget on both sides. No new LangGraph run is included in these nine.

### Library guide

Each run used five agents, five slots, three turns per agent and a $0.64 cap. The task board was available to both schedules. Both reached five concurrent model invocations. There were no overlapping turns for the same agent. Times span the recorded scheduler activity.

| Seed | Independent | Late / addressed | Synchronized | Late / addressed |
|---|---|---:|---|---:|
| 72 | Passed in 45.3 s | 8 / 34 | Passed in 61.5 s | 0 / 15 |
| 73 | Budget stop at 55.5 s | 1 / 32 | Passed in 54.6 s | 0 / 19 |
| 74 | Passed in 133.2 s | 13 / 31 | Passed in 78.0 s | 0 / 35 |

Late means the addressed recipient received no later model prompt. For seed 74 four agents finished within 36 seconds while one agent took 25 calls and stayed active through second 133. The longest individual model call was 18 seconds. Check for unfinished peer work before changing parallelism. A saved file in the budget-stopped run does not count as completion.

### Market exchange

The two initial retries encountered the original overflow path once and twice respectively. No skipped action produced a tool call or effect. The third run showed 50 of 60 addressed deliveries in full. The remaining ten had no later prompt. Two message IDs in the ledger matched a real offer and acceptance from the stated authors. The ledger still described an unfinished obligation. The other runs respectively recorded a pending confirmation and no completed trade. All three passed the structure check. None established a completed bilateral exchange.

### Session selection

Both teams chose B, C and E for 27 points. Enumeration of all 35 triples confirms the optimum. Each team made 11 measurements of two distinct settings. With self visibility, five measured rows appeared across prompts and none came from peers. With team visibility, 25 rows appeared, including 20 from peers. Both teams could also exchange messages and read shared output. This verifies the measurement channel. It cannot attribute the winning choice to sharing.

## Verification and next gates

Engine tests passed 757 with 40 skips. The overlapping archive suite passed 130 with one paid Mistral probe skipped. ESLint on the campaigns components and the TypeScript check passed. Both the local application and standalone report were checked in Chrome at 375 and 1180 pixels. The offline wheel installed in a clean macOS Python 3.13 environment. No package was published.

The checklist covers 24 studies and 157 finished live runs across revisions. Fourteen studies have at least one configured pass. Six ran without a pass. Four are untried. The checklist distinguishes saved files and version-specific acceptance from task flags.

Next test a bounded response opportunity against the current scheduling baseline. Track marginal calls, late deliveries, confirmed revisions and budget stops. Separately add a market-specific settlement grader that verifies both sides against trace evidence. Keep domain judgments out of the scheduler. Repeat with unfamiliar tasks and an independent installation before promoting the build.

## Reproduction

The [SDK example guide](../../../examples/README.md#register-measurements-and-display-a-campaign) describes output selection. With the same indexed private archives, run the following from the repository root. The commands make no model calls.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/audit_coordination.py scheduler-pair coordination-recheck programme-pair market-receipts
SWARM_RECHECK_ROOT=../.swarm-lab sh docs/evaluations/releases/archive-checks.sh -rs
python3 docs/evaluations/releases/render_checklist.py docs/evaluations/releases/2c6bf9f-checklist.json docs/evaluations/releases/2c6bf9f-artifacts.json .swarm-lab/coordination-copy.html docs/evaluations/releases/2c6bf9f-live.json
```

For the engine suite use the [standard environment](README.md#check-the-engine) plus SWARM_RECHECK_ROOT=../.swarm-lab. The scripts [coordination_recheck.py](../../../examples/coordination_recheck.py) and [programme_pair.py](../../../examples/programme_pair.py) preview by default. Live mode uses fresh directories and paid calls. The independent study order alternates between seeds. Repeating a seed does not reproduce model outputs.
