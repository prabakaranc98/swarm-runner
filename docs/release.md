# Live swarm lab · release assessment

[Forward release and experiment plan](release-plan.md) · [SDK and scheduling trials](evaluations/sdk-and-contributions.md) · [Architecture patterns](swarm-architecture-patterns.md)

**December 30, 2026. Local research preview.** The lab supports real independent agents, shared work and experiments. The teams still lose evidence between research, drafting and revision. Treat the artifacts as drafts until a person checks them.

Use [Configure](http://127.0.0.1:4317/configure), [Primitives](http://127.0.0.1:4317/primitives) and [Live evaluations](http://127.0.0.1:4317/evaluations) with the local services running. Open **Who did what**, select an agent and expand a row to inspect the action, result, recipient and recorded excerpt. Switch to the shared board to see the order of writes, reviews and messages. Private workspace visibility here belongs to the local operator. Peers have separate permissions.

The [campaign data](evaluations/live-release.json) covers the live-provider run interval, including failed starts. It excludes legacy scripted demonstrations, direct API probes and raw content. Local IDs below link to the machine holding the evidence. The git checkout alone cannot reproduce private workspaces. Earlier historical assessments are in [review](review/swarm-evaluation.md).

### Follow-up studies

[Parallel execution](evaluations/parallel.md) compares four and ten slots with the same ten-agent OpenAI and Mistral team. [Pixel storyboards](evaluations/storyboards.md) shows two six-panel drafts and their review gaps. The original 46 attempts remain frozen below. The five follow-up attempts bring the total estimated runner spend to $6.56 across 51 attempts, excluding direct probes and Firecrawl credits. [Master checklist](master-checklist.md) tracks outstanding tests.

Four subsequent [Auto MPG forecasting trials](evaluations/forecast.md) tested the action format, publication and shared evidence. Across all 55 attempts the runner estimated $6.84 in model charges, excluding direct probes and Firecrawl. The final selection agreed with the report, but its overall test score missed the reference.

## Why the work fell short

| Study and local replay | Observed outcome | Failure to catch |
|---|---|---|
| [AI 2026](http://127.0.0.1:4317/runs/01eac189e3564297bbd60c2faf5cc75f#work) | Ten Mistral Small agents, 694 settled calls, one direct message, 536 file read attempts. One agent wrote all 12 slide versions. 60 of 62 source tool calls failed. None of 27 distinct Markdown links matched earlier retrievals. | The brief told the author to write immediately. Research was optional in practice, the generic prompt conflicted with assigned responsibilities and structure alone unlocked the blog. Ten slide writes occurred during the blog phase. |
| [Curriculum](http://127.0.0.1:4317/runs/eff1acd28e0e4df6a7fa800b9e3355f3#artifacts) | Ten modules, 168 messages, 192 peer reads, a single shared author, zero explicitly linked writes. Of 856 recipient deliveries, 406 matched a later prompt and 103 had no later prompt. | A course outline can pass without evidence of ten people integrating work. Check dependencies, learner projects, assessment and examples. |
| [Startup](http://127.0.0.1:4317/runs/d1cd089a69864bfb803fbe3cb0d56095#artifacts) and [calendar](http://127.0.0.1:4317/runs/7c2ced2f460f442e8ed19e9ffedaa00e#artifacts) | One team made a ReturnReady page and FixLog prototype, another used three product names. Both passed old structure checks. | Shared product identity, working paths, market evidence and critique must agree across every output. |
| [Startup review](http://127.0.0.1:4317/runs/cd0ea7b3511a429191e1015f3039e702#work) and [calendar review](http://127.0.0.1:4317/runs/a924e36b594947ad85f7dd7ac4b99fcb#work) | The teams delivered files and ran out of rounds before peer acceptance. [Another calendar trial](http://127.0.0.1:4317/runs/8a1372210c2f4151989fd6163f88a768#work) recorded 15 successful peer checks but missed the strategy memo. | File completeness, grounded research, revisions and validation on the latest version are separate outcomes. No commercial validation. |
| [3D attempt](http://127.0.0.1:4317/runs/17b4885849a3499bb9ed751c61a9ae75#work) and [later concepts](http://127.0.0.1:4317/runs/fec7cbf07731468287730cd214fed934#artifacts) | First team sent five file handoffs with no recorded opens. Later, a001 authored hinge, lift and slide geometry, a000 wrote rationale and a002 wrote HTML. The viewer renders geometry from agent data. | Geometry checks establish renderable concepts. Fabrication, tolerance, collision and usability tests remain open. |

### Roundup audit

The May date is not an observed system cutoff. The deck put Llama 3.1 405B among 2026 milestones despite [Meta’s July 2024 release](https://about.fb.com/news/2024/07/open-source-ai-is-the-path-forward/). It attributed a precise percentage to an unverified citation for a [method published in 2024](https://aclanthology.org/2024.findings-acl.212/). [METR’s November evaluation](https://metr.org/blog/2026-11-20-q4-2026-capability-update/) was already available in the source pack. [Anthropic’s December release](https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6) is now there too. A source index is a starting point. It does not cover the entire field.

The [first retry](http://127.0.0.1:4317/runs/83f880b4875d40999e7b75e2b319e2b6#work) resolved reference lookup errors but repeatedly fetched the same records. Three notes and a deck were zero bytes because the model omitted content. The tool now rejects such writes. Recent evidence stays visible within review turns, repeated identical reads yield, and shared research excerpts are available to the editor. The blog phase cannot replace the selected deck via ordinary writes.

New live roundup launches from the UI enable `require_roundup_evidence`. API callers can opt in explicitly. The gate compares the chosen version with prior retrieval receipts. It checks all Markdown links, dated pinned publications from all four quarters including December on at least four slides, method and limitation, forecast signal, slide density, and peer approval after reading that version. It skips the blog and mentor on a failed initial gate and rechecks after revisions. This is an editorial policy for the 2026 study. A dated publication may discuss an older event. URL matching cannot establish accuracy, importance or completeness. An expert must read the underlying material.

## Bottom-up evaluation procedure

| Layer | What to test | What to retain |
|---|---|---|
| Primitive | Exercise an allowed call, a denied call, bad arguments and an actual failure. Check private path boundaries, no side effects on rejection, timeouts and exit status. | Arguments, scope, return type, tool receipt, elapsed time and file hash. |
| Agent harness | Check that an agent sees its own goal, assigned skills, grants, budget, tool error and latest evidence after truncation. Reject forged references. Resume a saved turn without replaying a committed effect. | Fitted prompt inputs, normalized action, read IDs, version, result, attempt accounting. |
| Solo agent | Run the real model alone against a measurable task. Compare one step with four, then vary budget at fixed model and steps. | Baseline, training attempts, selected policy, unseen score, elapsed time, cost and stop condition. |
| Pair | Send facts to one recipient and withhold them from the other. Transfer a file, inspect receipt, then require evidence of use or an explicit objection. Invalidate approvals on revision. | Addressed, exposed in later prompt, opened, acknowledged and cited are five distinct observations. |
| Swarm | Hold task and seed fixed. Vary one of team size, topology, activation schedule, explicit roles or incentives. Track who authored, objected, integrated and decided. | Unique authors, contribution concentration, duplicate tool use, stale writes, unmet requests, decision margin, time to stable result. |
| Human outcome | Work backwards from the promised user experience. Operate the prototype, verify citations and dates, assess a learner, inspect geometry or replay a ballot. Have two independent reviewers record the strongest omission. | Revisions tied to current versions, unresolved failures and a release decision. |

A historical prompt match uses sender plus the first 72 characters. Repeated text can create false positives and clipping can hide a real delivery. A citation links actions explicitly. An uncited idea may still influence work. Preserve these distinctions when reporting cooperation or power. A private incentive is a treatment. It does not prove intent.

## Vertical and horizontal scale

[Reproduce the six-cell design](../engine/scripts/live_scale.py) with the same provider, seed 7 and baseline weights. Each candidate was evaluated on validation jobs before the winner faced 12 held-out job sets. Lower is better. Baseline cost was 2,307.

| Agents | Steps | Schedule | Calls | Tokens | Seconds | Held-out cost |
|---:|---:|---|---:|---:|---:|---:|
| 1 | 1 | Independent | 4 | 3,933 | 5.10 | 3,000.667 |
| 1 | 4 | Independent | 20 | 20,605 | 28.02 | 3,000.667 |
| 4 | 1 | Independent | 21 | 20,582 | 10.23 | 1,811.667 |
| 4 | 4 | Independent | 65 | 75,145 | 31.85 | 1,824.333 |
| 10 | 4 | Independent | 193 | 231,936 | 76.32 | 1,604.417 |
| 10 | 4 | Rounds | 184 | 221,211 | 79.55 | 1,604.417 |

The closest token comparison is four agents for one step versus one for four. The four-agent team did better. All six conditions sent zero messages. Selection among parallel attempts can explain the benefit. These data establish neither collaboration nor a universal advantage. A submitted policy can score worse than baseline.

36 live Mistral Small agents each took three turns with four concurrent workers. The [ring](http://127.0.0.1:4317/runs/cd15187fb9be4bcfad6c9bd07eba8e57) used 47,014 tokens with 47.22% outside the largest group. [Broadcast](http://127.0.0.1:4317/runs/d80230062e2043a1a100e339a27bad8f) used 87,702 tokens with 30.56% outside it. Neither reached consensus. The single-process configuration ceiling of 1,000 agents is unvalidated at live scale.

Four-agent rule elections required three votes. [Neutral](http://127.0.0.1:4317/runs/180de3eedfd14ec28ce44425800db6b6#work) recorded six handoffs, six opens, six responses and zero citations. [Promotion](http://127.0.0.1:4317/runs/5dd4fecde51043709634789b00b834fd#work) recorded seven handoffs, four opens and four responses. First ballots counted once. After adding vote receipts and rejecting duplicate votes, ignored attempts dropped from 35 and 29 to two each in [neutral](http://127.0.0.1:4317/runs/b49e987ee2c7414db0792e04c696d3fe#work) and [promotion](http://127.0.0.1:4317/runs/8457209a77774f0abe5e968c03d3f9ea#work) reruns. All four elections were undecided. No reliable effect of promotion follows from these samples.

## Runtime and extension points

* `run_turn` receives goal, context, memory, completion, tool and observation ports. Each agent has private files, journal, database and a turn lock. The swarm adds the scheduling policy, shared workspace, attribution, routing, permission checks and a common budget.
* Use `fs_list`, `fs_read`, `fs_write`, `publish`, `claim`, `memory_read`, `memory_write`, `context_read`, `skill_read` and `propose_skill`. Trial skills require explicit configuration on a future run. Agents cannot replace the host harness.
* Communication includes `say`, `meet`, `handoff`, `inbox_read`, `handoff_ack`, `pass`, `work_list`, `work_update` and independent `work_wait`. Reviews and decisions use `peer_check`, `cast_vote`, `review_artifact` and `inspect_artifact`. Study plugins add renderers, geometry checks and `audit_strategy`.
* `web_search` labels local fallback briefings. `source_reference` retrieves a curated source. `firecrawl_search` requires a configured key and explicit grant, with one attempt per agent per kit session. External credits are separate from model charges. Search snippets are leads.
* The Bash tool allows a single read-only command. Python runs a private script in a fresh isolated standard-library process on supported macOS hosts. There is no persistent REPL or general shell. These are local checks with restricted host access. Use a separate sandboxed worker service before running untrusted tenants.
* Trusted extensions register a ToolSpec or a study plugin. The optional MCP bridge uses a host-selected read-only tool. A real stdio check read the completed neutral election and denied an ungranted caller. This was a protocol check by the operator. Model-directed MCP selection remains untested.
* The three requested Mistral IDs all returned live replies. In the successful 3D trial Nano handled 54 calls, Flash 32 and Large 15. The lab observed native tool-call replies with no action text in earlier trials. The Mistral adapter now requests JSON actions and suppresses native tool calls in that mode. A model catalog entry or concurrency setting does not establish sustained throughput.
* Capstone defaults to two million tokens and allows up to eight million. Provider context reservations can stop admission early. Larger budgets can amplify repeated reads. Use a dollar cap as well. [Mistral pricing](https://docs.mistral.ai/inference/pricing?currency=usd) informs local estimates. External credits and actual billing remain separate.

## Repeat and extend

From the repository root with the engine environment installed, generate a plan without charges or export the existing local ledger.

```sh
engine/.venv/bin/python engine/scripts/live_scale.py --baseline
engine/.venv/bin/python engine/scripts/live_report.py --since-run eff1acd28e0e4df6a7fa800b9e3355f3 --through-run 748da07c642541b1a14dde650fc4c0df
uv run --no-project --with 'mcp==1.30.0' python engine/scripts/mcp_run_check.py 180de3eedfd14ec28ce44425800db6b6
```

Adding `--live` to the first command starts six billable studies under a combined estimated ceiling of $1.20. Compare repeated paired seeds with fixed total spend, stable tool access and blinded outcome review before increasing population. Prioritize a claim-level evidence ledger, correction requests that identify an owner and an exact revision, then a reserved review window. Evaluate budget effects separately from group size. Horizontal deployment still needs distributed admission, isolated workers, an indexed delivery ledger and recovery tests under concurrent failures.

## Message stream audit and interventions

The first 45 campaign entries include 43 runs with recorded model activity and two local failures. Of 922 teamwork messages, 98 had at least one review flag. The 46 messages containing no words include 42 ellipses in the original curriculum. For other flags, matching a phrase that suggests completed work with a missing public write is a reason to inspect the trace. It can reflect a private note, a planned action, a path alias or a false claim. Repetition is checked over the last six messages on the same route, with at least ten distinct words and a 0.65 word-set similarity threshold for near matches.

Three trace examples explain the gaps.

* In the original roundup, a003 sent a000 to `notes/2.md` at event 130. The agent wrote that file privately. There was no preceding shared write or handoff. The message stream now flags this discrepancy.
* The original Luna newsletter had a005 send a placeholder at event 313. The model put the text and recipient in nested arguments. Other agents used `message` in place of `text`. A separate group invoked `say` as a tool. Re-parsing complete recorded replies recovered 46 missing text fields and 96 tool-shaped messages. This was a parse check, with no historical messages resent or logs changed.
* Mistral’s a006 sent the same unsupported December usage statistics to the editor at events 302 and 316 in [the revised roundup](http://127.0.0.1:4317/runs/b7bfa550f83a491895da7010c5123c84#work). They appeared in the deck. Only one of ten links matched retrieval. Automatic research excerpts now withhold note bodies with missing or unmatched links. Agents can still open the original public notes to challenge them. A claim can spread through ordinary messages even when the evidence gate later blocks the draft.

The parser now keeps the sender’s intended text and target for supported message forms, rejects ambiguous routing and skips empty speech. The explicit team target broadcasts on the broadcast board. In the UI, open **Message stream** at a replay step for flags and recipients. **Who did what** covers the entire run and gives a separate communication audit. A prompt match uses the recipient's subsequent input. It is possible to acknowledge a handoff without acting on it.

## Newsletter experiment

[The experimental plan](evaluations/newsletter-plan.json) fixes the assignment, model mix and tool grants. Each team had four rounds and ten agents with the same editorial mission. They chose the newsletter premise, examples, wording and revisions. The three different reader constraints, ownership and reviewer perspectives were assigned by the operator. Nobody received mail.

| Team | Drafts | Review evidence |
|---|---|---|
| [Luna](http://127.0.0.1:4317/runs/647a212389e841e09472583a134c91ca#artifacts) | *The No-Budget AI Field Test* covered recall questions, shop signs and classroom participation. | Four files. 23 approvals and 47 change requests across versions. Only the last student edition was approved without outstanding changes. |
| [Mistral Nano, Flash and Large](http://127.0.0.1:4317/runs/215a7c68647343d694e6a2723e0cac74#artifacts) | *The Ten-Minute AI Desk* covered self-testing, custom quotes and differentiated exit tickets. | Four files. Nine approvals and 23 change requests across versions. Only the last owner edition was approved without outstanding changes. |

Both teams passed the file checks and revised after criticism. A teacher reviewer challenged the no-login promise, and a shop reviewer questioned whether the example fitted a busy counter. A high number of reviews did not establish convergence. A subject line, distinct text and a reply prompt are measurable. Value to a real subscriber requires a separate reader assessment.

Run `engine/.venv/bin/python engine/scripts/live_newsletter.py` to validate the mixed plan without model calls. The default is one team with Luna, Flash, Nano and Large. Use `--provider both` to reproduce the two historical teams separately. Use `--common-goal-only` to remove individual assignments. Adding `--live` is billable. Repeat under matched conditions and compare peer acceptance, novel suggestions incorporated, readability, reader-specific examples and time per revision. The common-goal-only plan was validated locally and has no live result in this campaign.

## Operator performance

[Measured HTTP results](evaluations/operator-latency.json) use the same 694-call roundup with three sequential samples and twelve samples at four readers per endpoint, before and after caching participation summaries by event and trace sequence. Reads run on a separate SQLite reader. The projection holds at most twelve cached entries. The prompt audit avoids decoding prompts with no pending deliveries.

| Endpoint | One reader median, before → after | Four readers median, before → after |
|---|---:|---:|
| Participation | 170.4 → 34.3 ms | 298.7 → 62.1 ms |
| Dashboard replay | 45.6 → 31.1 ms | 121.8 → 302.1 ms |
| Activity | 0.6 → 3.3 ms | 1.0 → 6.3 ms |

These small local samples include warm reads and different concurrent background workloads. Replay worsened under four readers. Separate cold and warm caches, repeat under fixed load, and profile replay serialization and query time before claiming overall gains. Active runs invalidate cached counters on new events. The next scaling step is incremental per-agent delivery and revision projections. Do not infer distributed capacity from these UI timings.

Use `engine/.venv/bin/python engine/scripts/probe_ui.py 01eac189e3564297bbd60c2faf5cc75f --repeats 3` against the running API. It makes only local GET requests.

### What happened after the message fix

The [matched Luna rerun](http://127.0.0.1:4317/runs/748da07c642541b1a14dde650fc4c0df#work) used the same brief and four rounds. The team wrote *The Ten-Minute Try*. It sent 221 messages including 176 to one recipient. None were empty placeholders. Eleven messages triggered an exact or similar wording flag. Of 581 addressed deliveries, 380 matched a later prompt, 108 had no subsequent recipient prompt and 93 had a later prompt without a match. Some messages can also be retrieved from an inbox.

Of 133 peer checks, 44 approvals and 43 change requests were valid at the time they were issued. There were 30 rejections for a missing read of the latest version and 16 failures of the independent-author requirement. Four agents wrote 30 shared revisions across the four outputs. The shop and teacher editions ended approved. The pitch and student issue still had open objections. No explicit links from peer reads to shared writes were recorded. The rerun used 658,651 tokens over 174.49 seconds, up from 474,559 tokens over 132.04 seconds. Better message transport coincided with more review churn. The trial did not meet the acceptance rule.

### What to change first

1. Close the review loop. Keep one unresolved request per reviewer, file and observed version. Notify the author once. Reserve the last part of the budget for author responses and a fresh independent read. Track accepted, rejected with a reason, superseded and unresolved. Never silently turn silence into approval.
2. Separate research rounds from synthesis by evidence readiness. The [first Luna deck attempt](http://127.0.0.1:4317/runs/526d7338960547dd847e51fba4c546bf#work) used the entire editor allowance on six reads twice. [After restoring twelve steps](http://127.0.0.1:4317/runs/f1aae5f288064636841f6e26dba67c45#work) ten agents wrote research material. The editor returned malformed JSON twice in the last round. No valid deck resulted. Split long artifact authoring into individually checked sections with a deterministic renderer and keep final editorial choices with the team.
3. Track sender, intended audience, actual delivery, model exposure by message ID, acknowledgement and later use. Add a bounded final delivery window and defer nonurgent messages when a recipient has no step left. The current prefix match cannot measure comprehension.
4. Compare solo, independent search, collaboration and role assignment under fixed total spend across repeated seeds. Observe costs and reader outcomes together. Scale workers only after the work queue, evidence checking and recovery hold up under load.

The final ledger covers 46 attempts configured for live providers. Two failed locally before generation. Model usage was 13,383,438 tokens and $5.93984442 estimated inside the runner. This excludes short direct probes and provider invoices. The runner recorded 36 Firecrawl credits and a separate verification query used two. Dollar charges for those credits were not measured. Nothing was sent to newsletter recipients or published.

The verified Luna count and generation matched at 28 input tokens with 17 generated tokens on the direct capability probe. The local API session has the verified flag enabled and selects Luna for OpenAI roundup trials. A future server session must use a verified project before enabling that route. Mistral remains available. Legacy experiments, study scripts and earlier offline checks are separate from the live evidence.
