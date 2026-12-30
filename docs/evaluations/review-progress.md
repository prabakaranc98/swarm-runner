# What stopped the calendar team?

The calendar team had 1,750,000 tokens shared across the entire run and a separate per-call output allowance. A large run budget cannot rescue a response cut off halfway through a JSON file write. The first calendar team eventually saved a functioning calendar. It never delivered the launch strategy.

## What ran

These are private provider-backed studies. Each calendar study used six synchronized rounds including two repair rounds, seed 7, ten agents and an estimated $1.45 model ceiling. Four agents used GPT-6 Luna, three used Mistral Flash, two used Nano and one used Large. The operator set assignments, tools and goals. Models chose actions and generated the files. Only two agents were granted Firecrawl search. Search credits are separate from model estimates.

| Study request | Change | Local evidence |
| --- | --- | --- |
| [Calendar](calendar-review.json) | 4,096 output tokens per reply | [Run and agents](http://127.0.0.1:4317/runs/9be355aaca1b4617b7124e1269a2c76e#work) |
| [Private assembly](calendar-assembly.json) | Four leads could assemble private parts and were told how | [Run and agents](http://127.0.0.1:4317/runs/e4f222601312455c8c02b1aef1182659#work) |
| [Individual limits](calendar-reply-limits.json) | Assembly retained. a001 and a003 received 8,192, a002 received 16,384, others kept 4,096 | [Run and agents](http://127.0.0.1:4317/runs/aeb719221b424669b2a8cb9c7b3f61c2#work) |

See [engine usage and parallelism](live-review-progress.json) and [review coverage](review-coverage.json). The latter includes two older newsletter baselines. Each configuration was sampled once. Generation is stochastic, the last two runs overlapped, and the model mix differs by task. Treat these as observations, not causal estimates.

| Calendar trial | Provider length stops | Invalid replies | Rechecks submitted | Peak output by a002 | Run tokens | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 10 | 24 | 7 / 7 | 4,096 | 1,049,770 | 0.35213 |
| Assembly available | 16 | 23 | 11 / 11 | 4,096 | 1,065,579 | 0.39642 |
| Individual limits | 3 | 9 | 8 / 10 | 3,825 | 1,264,998 | 0.43773 |

All three peaked at ten simultaneous client calls with no overlapping turns for the same agent. All ended with plan and decision approved, changes requested on both pages and strategy.md missing. The assembly tool was available in two trials and used in neither. In the last run a001 reached 8,192 tokens three times. The strategy agent a003 peaked at only 595 output tokens despite its 8,192 allowance. It made 41 successful reads and ten successful searches without a write. The larger allowance coincided with fewer truncations, higher cost and no accepted product.

## Why a draft went missing

The first calendar lead a002 hit six truncated replies before writing calendar.html at trace 1534 in round five. An offline Chromium check at 390 and 1,280 pixels found all 365 dates under the right weekdays, 12 valid month targets, working navigation to December and no horizontal overflow. A peer objected to the promised current-day behavior. Passing a calendar arithmetic test does not establish usability or buyer demand.

The strategy lead a003 had write permission. The first trace shows 41 successful file reads, eight successful searches, six successful handoff acknowledgements and zero file writes by that agent. Its draft assignment was present in the fitted prompts. In the assembly trial it saved private notes and a verification script but never shared strategy.md. The team also failed the structural check on the calendar revision. During round five of the larger-limit trial a003 spent 12 read actions on four paths, then hit its step limit. Extra output capacity has little value when the agent keeps reading.

The larger-limit trial's first calendar version came from a002 in round three at trace 848. Offline Chromium at both widths confirmed January through December, dates and weekdays, mood suggestions and separate month notes. A saved December 1 note survived switching to November and back. This tested in-session behavior with local storage enabled. It did not test a page reload, a screen reader, visual quality or willingness to pay.

### A false objection survived a recheck

Reviewer a007 reported that January's Previous button and December's Next button remained enabled. The model input at `6.a007.3` contained both assignments to the disabled property in render(). At `6.a007.4`, when the reviewer decided, only the end of the file appeared as a full calendar page. The reviewer cited the click handlers and overlooked the state update elsewhere. This is consistent with evidence falling out of context. The trace cannot establish the cause.

In offline Chrome, each of the 12 rendered months was checked at 390 and 1,280 pixels. Previous was disabled only in January. Next was disabled only in December. The recorded objection is wrong on this point. The original verdict and run status are preserved. To reproduce on the same file, check SHA-256 `5aa2a308da8f898f8d64a411a114ef5f1e242f467ca04537fbc42ab3bf638e69`, then inspect the disabled properties of #prev and #next before advancing one month at a time from January. The next review experiment should let reviewers attach an executable check or retrieve the contradictory passage before repeating a negative claim.

## Review integrity

An earlier newsletter run rechecked one of two revisions and repeated 27 of 43 recheck reads within the same round. A subsequent run rechecked two of three. In the [new newsletter trial](http://127.0.0.1:4317/runs/3495f23af24747b6b5b8bfd0bcf4bbaf#work), a spare reviewer submitted a missing verdict. All three revisions received rechecks. The student edition still had objections and the run failed. Review coverage and agreement measure different things.

Policy version 3 verifies that an agent received a current shared page and any required source pages in a fitted input before deciding. Reading and voting in a single reply cannot supply that evidence. All 72 recorded calendar checks had prior display evidence. Complete receipt coverage does not establish that an agent read every page or understood it. Recheck guidance reports missing pages and offsets separately. Historical runs without this telemetry return null for prior display. Spare reviewers cover unanswered work only. They cannot erase dissent. In the last run, two rechecks ended without a verdict after all required pages were shown. Reviewers repeated 21 of 48 page reads in the same round.

## Operational changes and next test

- In Configure, set **Output tokens per reply** for the team and optionally per live teammate. Empty fields inherit the study or team setting. Open **Who did what** and select an agent to compare peak output, configured limit, provider length stops and invalid replies at that limit. Usage includes provider-reported output, which can differ from visible text length.
- **Run token limit** counts input and output across calls. The estimate uses scheduled participation, three calls per teamwork activation and a 120-token prompt assumption. Real prompts can be much larger. Runtime admission estimates input from the actual messages and reserves the requested completion each time. Large output limits can reduce concurrency or cause earlier budget denial. A configured maximum is neither a generation target nor a provider guarantee.
- The ordinary lab ceiling is 16,384. Short standard chat requests accepted this setting on all four routes. This does not measure a provider maximum. The strict roundup retains one shared ceiling of 4,096. The opt-in private assembly tool joins 2 to 32 ledger-verified private text parts into a separate private draft of up to 256 KiB. Publication is a separate action.
- Nano's round-four call 4.a009.6 lasted 180.51 seconds. The entire round waited for its remaining work. Open **Parallel execution** to see the longest closed request and pending requests by agent, model, round and output limit. The live view refreshes every five seconds while expanded. Ordinary generation now uses the 120-second wall clock guard. A separate live deadline probe used a 50 ms deadline to verify one transport start, cancellation, unknown usage allocation and no silent retry. This does not establish whether the provider processed the cancelled request.
- Subsequent repairs can offer a still-absent first draft to another scheduled writer with read and write grants. Published versions stay with their authors. Existing objections and independent review continue to apply. This and the ordinary deadline were implemented after the calendar runs started. Their effects on output quality remain unmeasured.
- Next compare the same request over multiple seeds, changing one variable per pair. Track time to first verified write, repeated pages, rechecks, independent interaction tests, supported claims, final acceptance, elapsed time and cost per accepted result. Include a solo baseline and slow-provider cases. Do not treat a successful tool call or a majority vote as a quality score.

## Reproduction

From the project root, inspect the resolved configuration without creating a paid run. The audit commands use the original local database. They emit counts and identifiers, leaving raw private prompts and files local.

```sh
engine/.venv/bin/python engine/scripts/live_study.py docs/evaluations/calendar-reply-limits.json
engine/.venv/bin/python engine/scripts/live_report.py --since-run 3495f23af24747b6b5b8bfd0bcf4bbaf --through-run aeb719221b424669b2a8cb9c7b3f61c2
engine/.venv/bin/python engine/scripts/review_audit.py 53316bd35058476f84f2ec645b84c897 af5acc7f9c9449308a1f1e4f7ba55741 3495f23af24747b6b5b8bfd0bcf4bbaf 9be355aaca1b4617b7124e1269a2c76e e4f222601312455c8c02b1aef1182659 aeb719221b424669b2a8cb9c7b3f61c2
cd engine
export SWARM_REVIEW_IDS="9be355aaca1b4617b7124e1269a2c76e e4f222601312455c8c02b1aef1182659 aeb719221b424669b2a8cb9c7b3f61c2"
SWARM_MISSING_DRAFT_IDS="$SWARM_REVIEW_IDS" SWARM_REPLY_IDS=aeb719221b424669b2a8cb9c7b3f61c2 .venv/bin/python -m pytest -q tests/test_reply_limits.py tests/test_review_progress.py tests/test_review_policy.py tests/test_assembly.py
```
