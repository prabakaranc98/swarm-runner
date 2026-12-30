# Your first swarm experiment

Python 3.11+ on a trusted local machine. The examples use a private alpha wheel. No package upload is required. From the repository root with uv installed, build it and test from a new directory.

```sh
work=$(mktemp -d)
uv build --wheel --out-dir "$work" engine
uv venv "$work/venv" --python 3.13
uv pip install --python "$work/venv/bin/python" "$work"/*.whl
cp examples/{programme,verify_install}.py "$work/"
cd "$work"
venv/bin/python -I verify_install.py
venv/bin/python -I programme.py
```

If you have the wheel already, put it and both examples in an empty folder and run the install and preview steps there. The checks read package resources, register a new study and validate options. They make zero model calls. Use a clean folder because the installed SDK also reads a local `.env`.

## Change the task

```python
from swarm_lab.sdk import preview, register_document

study = register_document(
    "museum_brief", goal="Compare two exhibition ideas, then defend one and name its main risk.",
    output="choice.md",
    check=lambda text: None if "## Risk" in text else "Add a ## Risk section.",
)
options = dict(experiment=study, provider="mistral", model="mistral-5-0-flash",
               n_agents=3, rounds=2, concurrency=3, budget_usd=0.15, retry_attempts=1)
print(preview(**options)["estimate"])
```

A heading check measures structure only. Keep early exit disabled for creative work. In [programme.py](programme.py), an exhaustive grader checks the optimum and a minimum explanation. Agents choose all candidates, messages and writes. The grader never gives them a solution.

- Define a pure, fast `check(text)` that returns `None` for passing bytes or actionable feedback for a defect. It can run many times. An exception is a study error. Set `stop_when_valid=True` only for a sufficient acceptance test. It checks at completed rounds or common progress boundaries. In-flight work can finish.
- Add trusted Python tools with `ToolSpec`. Choose effect, scope, description and grants. `evidence_tool` can point to a private local measurement. Pending writers see up to four distinct input/result pairs from their own activation, bounded to 640 characters. Keep secrets out of results. Tool code runs with host authority.
- Set `agent_models` and `tool_permissions` per ID. The programme gives only a000 shared write access. Keep the IDs consistent when changing population. Use `version` on study and tools when changing semantics.
- Register once per process. A separately running web server does not inherit custom Python plugins. Use the returned result and local traces for standalone experiments. For custom observations or multi-file studies, the advanced `register_study` hook uses the existing plugin interface.

## Run with real models

Set provider keys privately in the environment. The programme needs OPENAI_API_KEY and MISTRAL_API_KEY plus access to the three model names in the example. Change the roster to models available to your account if necessary. Set OPENAI_LUNA_RESPONSES_ACCOUNT_VERIFIED only for an account verified for that route. No fallback to a scripted provider. A preview cannot verify account access.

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
