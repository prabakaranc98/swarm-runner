# Running a swarm inside another workflow

**Start with one complete study per external node or step.** The outer workflow chooses when to request a result. Swarm Runner owns agent identities, scheduling, private memory, message delivery, tool permissions, budget accounting and verification. The first integration can use the existing [Python SDK](../../../engine/swarm_lab/sdk.py) with optional dependencies installed outside the engine.

## What works today

- **Offline preflight.** The [workflow example](../../../examples/workflow_preflight.py) calls `sdk.preview` from a compiled LangGraph 1.3.6 `StateGraph` node and an Agno 2.9.0 `Step.aexecute` executor. Both matched the direct SDK call for five-agent dispatch search and six-agent fuel economy. The wrappers returned only the declared output paths and budget ceiling. Both propagated the SDK’s zero-budget validation error.
- **Tool recovery.** I repeated the [four archived comparisons](../../evaluations/checklist-guide.md#repeat-the-four-matched-replays). The [LangGraph replay](../../../examples/langgraph_replay.py) matched 40 recorded tool calls in 20 batches across dispatch search and fuel economy. This verifies receipt identity and resumption at the tested interruption point. Recovery of a whole nested study remains untested.
- **Existing comparisons.** The [four-framework study](../../evaluations/frameworks/README.md) used a common coordinator with fixed waves. The [paired LangGraph trials](../../evaluations/releases/c156fce.md) used a common staged task. Neither measures autonomous cross-framework coordination.

## Reproduce the preflight

From the repository root, use the optional comparison environment. For a fresh install, run the first two commands once. Skip them if the environment already exists.

```sh
uv venv .swarm-lab/framework-env --python 3.13
uv pip install --python .swarm-lab/framework-env/bin/python -e ./engine langgraph==1.3.6 agno==2.9.0

PYTHONPATH=engine .swarm-lab/framework-env/bin/python examples/workflow_preflight.py
PYTHONPATH=engine .swarm-lab/framework-env/bin/python examples/workflow_preflight.py --experiment fuel_economy --n-agents 6
```

Expect five output paths for the first study and seven for the second, with `zero_budget_rejected` true in both reports. The example accepts a registered study, agent count, rounds and an estimated budget. The $0.50 default is a planning input only. No model credentials, study dispatch or output files are involved.

## Smallest useful boundary

| Direction | Proposed contract |
| --- | --- |
| Request | A stable invocation ID, a registered study and version, permitted input references and a bounded allowance. The host validates these against its own grants before calling `preview`. |
| Receipt | Invocation ID, run ID, lifecycle status, stop reason, task verdict, measured usage and approved output references pinned to versions. Treat an absent verdict as unknown. |
| Access | Keep private prompts, workspace paths, observations and credentials inside the host. Resolve references for authorized readers only. [Carry forward](../../../engine/swarm_lab/sdk.py) already checks completed studies, task success and current declared shared versions for short documents. |

[LangGraph documents mapping separate state schemas inside a wrapper](https://docs.langchain.com/oss/python/langgraph/use-subgraphs). Map only the approved inputs and receipt. Keep confidential data out of the parent’s [persisted graph state](https://docs.langchain.com/oss/python/langgraph/persistence). In Agno, wrap the same operation in a [custom step executor](https://docs.agno.com/reference/workflows/step) and explicitly handle failed or absent outputs before continuing.

## Engineering order

1. **Protect retries before enabling paid orchestration.** [RunManager.start](../../../engine/swarm_lab/harness/manager.py) generates a new run ID on each invocation. Atomically link the caller, invocation ID and normalized input digest to a run before dispatch. Return the existing run on replay and reject changed inputs under the same ID. Reserve the parent allowance once. An uncertain outcome requires reconciliation before resubmission.
2. **Test the boundary.** Simultaneously submit the same request twice, interrupt after dispatch, cancel during execution and attempt to retrieve a stale or private artifact. Verify one run, one reservation, correct terminal status and no unauthorized contents. Check that a completed run with failed grading cannot trigger a success branch.
3. **Only then consider external workers.** The existing [AgentWorker protocol](../../../engine/swarm_lab/harness/scheduler.py) describes assignment and status. An external worker would also need a scoped observation, a way to propose actions through host checks, metered calls and replayable receipts. Keep this separate from the simpler whole-study integration.
