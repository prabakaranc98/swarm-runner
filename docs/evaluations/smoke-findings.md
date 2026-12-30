# Fresh smoke experiment findings — 2026-12-29

## Outcome

**54 mock conditions completed. Both live Luna conditions failed to produce the
required artifact.** The live runtime accepted actions, delivered messages,
performed searches and exposed shared context. That is working execution and
communication, not a completed collaborative task.

## Mock matrix

- Three seeds: 7, 11 and 19.
- Four starter social studies at eight agents.
- Six teamwork studies at three agents, with synchronized and independent
  scheduling; mentor disabled and one blog round where applicable.
- Extra majority committed-minority and individual-incentive public-goods
  conditions, producing 54 conditions overall.
- All 54 completed; all 36 teamwork conditions produced their required artifact.
  These artifacts, actions and token figures come from scripted mock policies.
  No provider generation occurred in this matrix.

Results: [mock campaign](mock-smoke-campaign.json). These cases verify plumbing
and seeded simulation behavior, not emergent model cooperation.

## Authorized live smoke

The user approved OpenAI `gpt-6-luna`, the project-context payload and a 100,000
aggregate-token ceiling. Account settings were loaded locally. No credential
was intentionally placed in prompts or report files. Existing `.env` files and
the permanent Luna account gate were not changed.

The canary used 28 counted input tokens and reported 28 input + 9 output tokens.
Model identity, Standard tier, count parity, usable usage and a legal pass
action were verified before enabling the route in the isolated test process.

Both conditions used three agents, seed 7, explicit prompts, two main local
ticks/rounds, concurrency two, 2,048 output-token limit, no mentor, one potential
blog round and separate 49,000-token run allocations. Provider transport retry
attempts were one. The whole campaign used **50,189 tokens**, including canary.
Unknown/reserved usage at completion was zero. Rate-card estimate: **$0.0055125**,
not an invoice. No further live run was started after this approved pair.

| Observation | Synchronized rounds | Independent agents |
| --- | ---: | ---: |
| Result | Failed: required artifact missing | Failed: required artifact missing |
| Elapsed time | 14.83 s | 11.83 s |
| Reported tokens | 27,445 | 22,707 |
| Settled model attempts | 21 | 18 |
| Finished scheduler turns | 6 | 6 |
| Turn outcomes | 6 acted | 4 acted, 2 pass |
| Messages | 8 | 4 |
| Successful tool calls | 10 | 9 |
| Successful shared reads | 6 | 4 |
| Tool rejections | 1 claim conflict | 0 |
| Invalid reply parses | 0 | 1 bare claim; correction available |
| Handoffs | 0 | 0 |
| `fs_write` / `publish` actions | 0 / 0 | 0 / 0 |
| Required deck | Missing | Missing |
| Agent-authored blog | Missing | Missing |
| Budget exhausted | No | No |

Rounds run: `5edbf298db8d4ed3ac77cb03e8b73503`.
Independent run: `01ef8ef0dba447f2a25e6c072e90add9`.
Full metadata: [live campaign](live-smoke-campaign.json).

## Diagnosis and limits

All 39 swarm generation responses ended with `finish_reason=stop`, rather than
the length limit. The rounds run had 21 valid action replies; the independent
run had 17 valid action replies and one invalid bare `claim`. There was no
recorded generation timeout, unknown usage or token-bound violation.

The rounds run refused a000's `slides.md` claim because a001 held it. Both runs
read shared search notes and talked, but no model-requested file-write or publish
operation occurred. Automatic search notes and the observer trace recap are not
an agent-authored deck. The artifact gate correctly rejected completion and
prevented a fabricated successful result.

This is one short pair on one seed, not a causal comparison of scheduling
quality or speed. Two main rounds may be insufficient; the evidence does not
establish why no agent committed a draft. `acted` includes successful talk and
tool receipts and therefore cannot stand for useful work. There was no handoff
to evaluate, and no final artifact to judge for factual quality.

## Design implications and next controlled tests

1. Preserve result validators and distinguish activity from completed work.
2. Add durable task/progress state and explicit wait/resume semantics, without
   scripting which agent must write. This follows the proposed [platform RFC](../design/platform-rfc.md).
3. Generate legal-action guidance from the capability registry; measure protocol
   errors separately from behavior. One corrected claim does not explain both
   failures.
4. For a separately authorized next live matrix, compare longer horizons,
   single-agent baseline, simpler dependency tasks, and board visibility under
   matched model/input/compute conditions. Start with a task whose correct output
   depends on shared private facts, then increase open-ended complexity.
5. Evaluate an actual artifact and dependent recipient action before describing
   cooperation, emergence, mentor uplift or a successful capstone.

## Reproduction and retained evidence

From the repository root, with the engine development environment installed:

```sh
PYTHONPATH=engine engine/.venv/bin/python engine/scripts/smoke_campaign.py --mode mock
```

The driver also supports `--mode live --token-cap 100000`. Live mode loads the
local OpenAI credentials, sends the documented project-context categories, and
performs paid generation; invoke it only for a specifically authorized campaign.
It verifies the canary before marking its isolated process account-ready.

Campaign reports record the temporary SQLite/workspace locations and artifact
hashes. Keep those directories if raw event/request joins are needed; temporary
paths are not permanent evidence archival. The checked-in reports preserve
configurations, usage, outcomes and artifact metadata.
