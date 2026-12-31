# Your first swarm experiment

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

- Define a pure, fast `check(text)` that returns `None` for passing bytes or actionable feedback for a defect. It can run many times. An exception is a study error. Set `stop_when_valid=True` only for a sufficient acceptance test. It checks at completed rounds or common progress boundaries. In-flight work can finish.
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
