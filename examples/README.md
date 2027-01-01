# Your first swarm experiment

[When parallel work helps](../docs/evaluations/collective-gain.md) · [Compare schedules](collective_gain.py) · [Recheck private recordings](audit_collective_gain.py)

[How teams use evidence](../docs/evaluations/teamwork.md) · [Explore 27 recorded teams](../docs/evaluations/teamwork.html)

[Four-framework comparison](../docs/evaluations/frameworks/README.md) · [Explore 56 live teams](../docs/evaluations/frameworks/teams.html)

Python 3.11+ on a trusted local machine. The examples use a private alpha wheel. No package upload is required. From the repository root with uv installed, build it and test from a new directory.

```sh
work=$(mktemp -d)
uv build --wheel --out-dir "$work" engine
uv venv "$work/venv" --python 3.13
uv pip install --python "$work/venv/bin/python" "$work"/*.whl
cp examples/{programme,procurement,verify_install,audit_report}.py "$work/"
cd "$work"
venv/bin/python -I verify_install.py
venv/bin/python -I programme.py
```

If you have the wheel already, put it and the example scripts in an empty folder and run the install and preview steps there. The checks read package resources, register a new study and validate options. They make zero model calls. Use a clean folder because the installed SDK also reads a local `.env`.

## Follow a correction to the saved output

Preview a three-agent study with two separate evidence sources. Only the writer can edit the order.

```sh
venv/bin/python -I procurement.py --writer-last --rounds 2
```

Add `--control` to disable change tracking or omit `--writer-last` to use parallel rounds throughout. The preview is free. Adding `--live` makes billable calls using the provider setup below. After a live run, generate a private report with `venv/bin/python -I audit_report.py --directory .swarm-lab --output procurement-audit.html`. The report contains shared order drafts and message receipts. Review the drafts before sharing. [Inspect the original trials](../docs/evaluations/procurement.md).

- Set `context_policy={"track_changes": True, "fresh_board": True}` in your own study to enable bounded direct updates and request reminders. A specialist must first see a page of the current shared file through `fs_read`. It can then send a direct `say` with `change_path` to the current author, once per version.
- The author can reply to the requester with a `decision` of `accepted`, `declined` or `blocked` and one request reference in `uses`. Accepted requests stay pending until the version changes. A replacement alone cannot establish that a correction was used. Cite the request on the write and check the result independently.
- Optional `final_writer="a000"` lets peers finish in parallel before the writer's last scheduled turn. Earlier rounds stay parallel. Use live round scheduling with a writer able to read and write shared files. Mandatory peer review requires a separate review turn and is incompatible with this option.
- Use `from swarm_lab.sdk import audit_messages` and `audit_messages(run_id, directory=".swarm-lab")` to inspect saved routes without registering the study again.

## Choose visibility

- A sparse topology limits addressed messages. Shared files, public reservations and the work board are separate channels. An omitted claim scope means shared. An explicit private claim fails.
- Pass `share_search_results=False` to `preview` and `run` to keep automatic web search queries and result files off the board. The provider and operator trace still receive the query. Agents can share evidence explicitly. The default is true.
- Use `memory_read` with an exact case-insensitive key. A missing key yields no value. Omit the key to read the journal.
- Stop new paid admissions on ownership loss. Check the original usage ledger before continuing. Changed capabilities can invalidate a saved checkpoint. Keep its original environment for recovery.

## Change the task

For a study that supports a public measurement, such as `dispatch_search`, set `context_policy={"evidence_board": True}`. A trusted study plugin can supply a `ContributionRule.public_measurement` function on parsed public submissions. Use training or public measurements only. Keep the callback small, deterministic and free of side effects. [See what changed in live runs](../docs/evaluations/luna-mechanics.md).

```python
from swarm_lab.sdk import preview, register_document

study = register_document(
    "museum_brief", goal="Compare two exhibition ideas, then defend one and name its main risk.",
    output="choice.md",
    check=lambda text: None if "## Risk" in text else "Add a ## Risk section.",
)
options = dict(experiment=study, provider="openai", model="gpt-6-luna",
               n_agents=3, rounds=2, concurrency=3, budget_usd=0.15, retry_attempts=1)
print(preview(**options)["estimate"])
```

A heading check measures structure only. Keep early exit disabled for creative work. In [programme.py](programme.py), an exhaustive grader checks the optimum and a minimum explanation. Agents choose all candidates, messages and writes. The grader never gives them a solution.

- Define a pure, fast `check(text)` that returns `None` for passing bytes or actionable feedback for a defect. It can run many times. An exception is a study error. Set `stop_when_valid=True` only for a sufficient acceptance test. For an objective document, the harness checks after successful workspace, board or opaque tool actions and closes new admissions when the current version passes. Already admitted actions can finish and the current version is checked again. Scheduled reviews, response rounds and a designated final writer keep their own decision points.
- Add trusted Python tools with `ToolSpec`. Choose effect, scope, description and grants. `evidence_tool` can point to a private local measurement. Pending writers see up to four distinct input/result pairs from their own activation, bounded to 640 characters. Keep secrets out of results. Tool code runs with host authority.
- Set `agent_models` and `tool_permissions` per ID. The programme gives only a000 shared write access. Keep the IDs consistent when changing population. Use `version` on study and tools when changing semantics.
- Register once per process. A separately running web server does not inherit custom Python plugins. Use the returned result and local traces for standalone experiments. For custom observations or multi-file studies, the advanced `register_study` hook uses the existing plugin interface.

## Run with real models

Both examples use GPT-6 Luna for every agent. Set OPENAI_API_KEY privately in the environment with access to that model. Set OPENAI_LUNA_RESPONSES_ACCOUNT_VERIFIED only for an account verified for that route. A preview cannot verify account access. Older mixed-model trials in the reports used different rosters.

```sh
venv/bin/python -I programme.py --live
```

For your own study, after the preview, the following line of work is billable.

```python
import asyncio
from swarm_lab.sdk import run

result = asyncio.run(run(directory="./my-study", **options))
print(result.record.id, result.record.status, result.record.stop_reason)
print(result.files.get("choice.md"), result.observation.get("deliverable"))
```

Use `await run(...)` in a notebook. Check `result.record.metrics.task_success` when metrics exist. Failed runs can still have drafts. The installed package defaults to `.swarm-lab/runs.sqlite` and `.swarm-lab/workspaces/` in the current folder. Keep both private. The returned files are the visible declared outputs. The estimate is a planning heuristic, and the USD budget uses local model pricing. External tools may bill separately. Inspect actual usage after each trial.

[Measured study results](../docs/evaluations/sdk-and-contributions.md) · [Release and experiment plan](../docs/release-plan.md)

## Compose a study with Sonnet 5.6

Copy compose.py alongside the installed examples. Preview first. For live calls save ANTHROPIC_API_KEY in the local .env. Keep it out of shared workspaces and source control.

```sh
venv/bin/python -I compose.py vote --sonnet
venv/bin/python -I compose.py search --agents 5 --next-generation --sonnet
# Billable, five agents, two rounds
venv/bin/python -I compose.py vote --sonnet --live
```

Sonnet is the default here. Use --luna or --claude for Luna or Haiku 4.5. Anthropic uses the direct Messages API by default. SWARM_CLAUDE_CLI=true explicitly replaces it with local Claude Code for Haiku only. Use that option only on a trusted local machine with a signed-in CLI. It disables built-in tools and session persistence. CLI system instructions are process arguments. Neither transport retries with another provider. Strict capstone excludes Anthropic.

Each Sonnet stage has an estimated $0.85 cap. A successor doubles the combined limit and runs only after task success. Stages execute sequentially, agents concurrently. The successor receives selected weights and a new test split. Update PACKS to change grants, or supply per-agent grants in options. Use --no-guide for a matched comparison. context_focus changes automatic private memory excerpts on later prompts. It preserves the journal, shared state, and event log.

## Document feasibility in 0.4.0a4

Registered documents default to purpose="work". Preview verifies that at least one agent with a scheduled turn has a declared publication tool. The default is fs_write. For a custom publisher, supply writer_tools=("publish_report",) and register that ToolSpec for shared or either scope with a workspace effect. This is a capability declaration by trusted study code. It does not verify the bytes until the study checks the artifact. Use purpose="experiment" explicitly for intentionally impossible conditions. The document capability fingerprint includes writer_tools, so finish older checkpoints with their original SDK.

## Prioritize current requests in the final round (0.4.0a5)

Enable context_policy={"track_changes": True, "response_round": True}. This requires a live action study, all speakers, at least two agents and two synchronized rounds. Final-writer scheduling, mandatory review and staged review have their own ordering and cannot be combined with this mode.

Agents can send a change_path to the current author after reading the shared version. Send requests before the last round. That round first runs authors with outstanding requests on unchanged files in parallel, then the remaining speakers in parallel. When nobody has a request the whole team runs together. Each speaker keeps one slot. Ordinary discussion never triggers priority. Decisions and revisions remain voluntary. Budget, cancellation and context limits still apply.

Use audit_messages(run_id, directory=...) to inspect change.exposure, first_full_prompt, first_full_reply, reminder_prompts and deferred_prompts when present. A reply can be unrelated. Only a cited write on the requested version establishes an attributed revision.

Keep response_trial.py and procurement.py together. In a clean directory with the wheel installed, run the preview first. The live option uses five Sonnet 5.6 agents twice with an estimated $0.40 per study. SDK recordings stay separate from the main lab database.

```sh
venv/bin/python response_trial.py
venv/bin/python response_trial.py --live
venv/bin/python audit_report.py --directory .swarm-lab/response-trial --output trial.html
```

## Project awareness and independent checks in 0.4.0a6

`venv/bin/python response_trial.py --critique` previews one five-agent condition. Adding `--live` spends up to a locally estimated $0.38 on Sonnet 5.6. Inspect the saved results with audit_report.py. The trial uses the existing rounds and agent permissions. No reviewer automatically approves a result.

Three optional context_policy fields apply to synchronized live action studies. They default to false.

- `project_board=True` shows shared targets with recorded writes, authors, round numbers, open claim counts and whether the reader has already seen a page. It requires file listing or reading access. Private journals and message contents stay out of this summary.
- `peer_critique=True` requires `track_changes=True`, `response_round=True` and at least three rounds. It postpones early completion through the final round. At the penultimate barrier, each current shared target with a verified write by an fs_write author can be paired with one reachable fs_read peer. Each reader gets at most one job. The author must be reachable now and able to reply next round. Unwritten targets and late drafts can miss this window. Authors choose how to respond. A final recheck depends on timing.
- `share_trials=True` explicitly discloses selected private measurements before submission. Use a broadcast board or fully connected team. Only peers with the measurement tool see the notice. The study supplies a trusted `ContributionRule.trial_projection` mapping a successful tool result to two small JSON dictionaries of canonical parameters and public metrics. Whitelist fields and exclude private data and held-out scores. The run keeps the last 1,024 distinct choices and shows up to five recent choices within a character limit. Repeats remain allowed. Dispatch and fuel economy include projectors.

Grant `context_focus` separately to agents that should maintain private summaries. A valid example after seeing a shared file is `{"summary":"Recheck the capacity estimate","recent":1,"sources":["route.csv"]}`. Up to four paths can be linked. Replacing an explicit note, adding a new one or changing a linked version retires the summary on its next use. Routine activity does not retire it. The agent can reset the projection with `{"reset":true}`. This mechanism cannot infer dependencies omitted by the agent.

## Inspect a live campaign without spending

Run scaling.py, field_trials.py, board_trial.py, editorial_retry.py or delegation.py with the installed SDK. Each previews by default. Adding --live spends provider credits in fresh run folders. Start with one study and inspect its per-run cap before launching a batch. A preview is an estimate.

### Register measurements and display a campaign

[programme_pair.py](programme_pair.py) defines a private scoring tool, a public projection, a shared file and an independent grader. The projection receives a successful tool result and returns two nonempty dictionaries containing public parameters and metrics. Their compact JSON strings must total at most 240 characters. Keep secrets out of both. Increment the registered document version whenever the tool, projection or check changes.

Use `context_policy={"trial_snapshot":"team"}` for the previous round's latest visible measurements. `self` selects the reader's own row and `neighbors` uses the publication round's outgoing edges. A reader needs access to the evidence tool. A snapshot has a 620-character display budget, with the reader first. Other channels such as conversations, shared files and submission boards remain independent. Choose synchronized live action rounds for snapshots. Omitting the option disables them.

The launcher writes the output list returned by `preview(...)["outputs"]` to a private outputs.json beside plan.json. A campaign uses one database per run directory. The dashboard reopens only listed, versioned shared files. Previously indexed campaigns remain readable. Old campaigns lacking declarations can provide a reviewed outputs.json mapping every plan key to a list of allowed relative paths. Use an empty list for studies without files. No plugin code is loaded by the indexer.

From the repository root, preview a plan for free. The other commands assume the campaign has already run. Add `--live` only to launch a paid study in a fresh directory.

```sh
export PYTHONPATH=engine
engine/.venv/bin/python examples/programme_pair.py
engine/.venv/bin/python examples/index_campaigns.py programme-pair
engine/.venv/bin/python examples/index_campaigns.py programme-pair --add
engine/.venv/bin/python examples/audit_coordination.py programme-pair
```

Inspect the proposed file list before adding the campaign. Passing `--show-board` also exposes eligible broadcast and task text to local viewers. Keep the manifest and databases private. Open /campaigns to compare measurements by round or agent. The timeline limits its action list to the first 500 actions.

Each run's `tool_use` counts distinct agents with explicit configuration (`configured`), a matching system tool line (`listed`) or a traced invocation including failures (`called`). Defaults can supply tools absent from explicit configuration. The `listings` and `clipped` counts include repetitions and use the current system prompt format and trailing ellipsis as indicators. A listing cannot establish that a model understood or needed the tool.

For continuity across studies the SDK can grant a previously verified output to a specific reader. Pass the returned document in context_documents, grant the reader context_read, and tell it where to look. The next run can have a different team. Use the actual prior ID and directory.

```python
from swarm_lab.sdk import carry_forward

prior = carry_forward(directory=previous_directory, run_id=previous_id,
                      path="pitch.md", recipients=["a002"])
# Include context_documents=[prior] in preview or run.
```

The prior file must match its recorded output version. The entire document with provenance must fit 4,000 characters. No automatic transfer of private memory or permissions occurs. A recipient can still choose to share information through granted channels. Use separate runs for separate trust boundaries.

For a common deliverable, grant work_list and work_update and include target_path in a post. Two posts to the same active target return the same item. Inspect the returned owner and revision before claiming. For large documents, grant fs_write, assemble_private and publish so an agent can prepare several private parts. A final_check requires synchronized action rounds with track_changes, response_round and peer_critique, at least four rounds and no mentor or follow-up. The read-only check is diagnostic and consumes the run budget.

## Compare exploration policies

From the current checkout, run `PYTHONPATH=engine engine/.venv/bin/python examples/pattern_matrix.py` to validate the design without provider calls. The [comparison guide](../docs/design/exploration/README.md) explains the axes, restrictions, evidence and replay commands.

## Compare how teams organize

Run `PYTHONPATH=engine engine/.venv/bin/python examples/organization.py` from the repository root. This checks 26 SDK configurations offline. See [the comparison plan](../docs/release-plan.md#organization-is-an-experiment) for controls, limits and measures. A valid configuration shows that the SDK accepted the options. To observe leadership or quality you need an actual run.

With the SDK installed and the examples directory on the import path, adapt a single configuration as follows.

```python
from organization import options, register
from swarm_lab.sdk import preview

study = register()
team = options(study, 6, "independent", coordinator="a003")
plan = preview(**team)
print(plan["config"]["shared_brief"], plan["estimate"])
```

Omit `coordinator` for peers with identical instructions. Set `publisher="a002"` to restrict shared writing separately. The common task, exact score and custom tool live in [programme.py](programme.py). The rationale check covers length only. Use blinded review for explanation quality. No example result is substituted for a model response.

## Reproduce the LangGraph comparison offline

The [single-agent audit](../docs/evaluations/releases/970857a.md) uses the original two private dispatch-search archives. The check does not require model keys. Keep LangGraph in its own environment. From the project root, install the optional dependencies once and then run the comparison locally.

```sh
uv venv --python 3.13 .swarm-lab/lg-check/venv
uv pip install --python .swarm-lab/lg-check/venv/bin/python \
  langgraph==1.3.6 langgraph-prebuilt==1.2.0 langgraph-checkpoint-sqlite==3.2.0 langchain-core==1.9.8
PYTHONPATH=engine .swarm-lab/lg-check/venv/bin/python examples/langgraph_replay.py \
  .swarm-lab/field-trials/dispatch_search-0/runs.sqlite \
  .swarm-lab/field-trials/dispatch_search-1/runs.sqlite
```

The script accepts one or more matching local scheduling archives with the first two prompts, original provider replies, settled usage and traced tool results. It fails on missing evidence or an unexpected action. Keep the archive inputs private. The comparison emits aggregate counts only. With no private archive, run `cd engine && .venv/bin/python -m pytest -q tests/test_turn_boundaries.py` for the independent software regression checks.

## Compare individual decisions with LangGraph

The [paired example](matched_decisions.py) is a component study. The runtime and LangGraph each use the same isolated agent tools and two-stage protocol. LangGraph stays an optional comparison dependency. See [the measured results](../docs/evaluations/releases/c156fce.md) and [per-agent view](../docs/evaluations/releases/c156fce.html).

Use a separate environment with the engine, LangGraph 1.3.6 and NumPy installed. From the repository root, the following commands preview the campaign or verify an existing one. They contact no provider.

```sh
python examples/matched_decisions.py
python examples/matched_decisions.py --redeliver .swarm-lab/matched-decisions --directory .swarm-lab/matched-delivery
python examples/matched_decisions.py --redeliver .swarm-lab/matched-decisions --direct .swarm-lab/matched-delivery --directory .swarm-lab/matched-direct
python examples/audit_decisions.py
```

Add `--live` to each of the first three commands in sequence only for a new paid campaign with a configured Anthropic key. Each subsequent preview requires the previous local journals. A live directory is single-use. The first phase has a $0.40 estimated ceiling. Later phases reduce the ceiling by recorded charges. Unsettled operations block dependent phases. A separate run in a fresh directory has a new budget. Local accounting cannot guarantee an invoice amount.

The example stores provider output privately. Keep the journals under the ignored `.swarm-lab` directory. The last command verifies the default directories and prints only the model, measured parameters, outcomes and aggregate costs. The independent verifier uses source-tree scripts and data, so use a checkout with the matching engine version.

## Control the final turn and verify delivery

Set `context_policy={"final_barrier": True, "calls_per_turn": 4}` for independent live action studies with at least two turns, two agents and all speakers. Both options default to off and can be used separately. Earlier turns remain asynchronous. The barrier defers claims for the last turn until earlier turns settle. It leaves worker slots free and respects existing waits, early acceptance, cancellation and global budgets. Queue time includes barrier delay. No extra turn is created. A message sent during the last turn can still go unseen.

The reply cap applies to action turns. All admitted actions in a reply retain their normal tool checks. Retries at the transport layer, separate evaluations and other phases can still incur charges. The cap does not reserve dollars. A dispute panel requires at least two replies for reading and voting.

Pass `require_task_receipt=True` to `register_document` when the handover must include the publisher's task record. Give a scheduled writer both a publication tool and `work_update`. The publisher must complete a claimed task linked to the current write. A later write, even with the same bytes, needs its own receipt. Keep a content check as well. This rule covers provenance alone. See [delegation.py](delegation.py).

The following commands preview without model calls. The comparison examples freeze the original document acceptance rule. Live mode requires an explicit `--live` and fresh campaign directories.

```sh
export PYTHONPATH=engine
engine/.venv/bin/python examples/closing_window.py control
engine/.venv/bin/python examples/closing_window.py window
engine/.venv/bin/python examples/market_settlement.py
engine/.venv/bin/python examples/market_settlement.py --visible
engine/.venv/bin/python examples/exploration_timing.py
```

Market participants can attest to a received message using `confirm_exchange`. A reciprocal pair must also appear on a separate line under `## Settlement` in the shared ledger, for example `Trade notes_1 a001 a002`. Use a short agreed label with letters, digits, underscores or hyphens. Grant `exchange_status` explicitly to expose matching public pairs. It returns up to five entries and a next offset. The lookup discloses the trade label and parties. It omits the message body. Read the [results](../docs/evaluations/releases/da496db.md) before enabling it.
