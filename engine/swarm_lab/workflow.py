"""Small local DAG of live SDK studies. No model calls until execute() is awaited."""
from dataclasses import dataclass
from graphlib import TopologicalSorter
from math import isfinite
from typing import Callable

from swarm_lab.sdk import Result, preview, run


@dataclass(frozen=True)
class Stage:
    options: dict
    needs: tuple[str, ...] = ()
    # Trusted host adapter. Project only approved evidence from successful direct parents.
    inputs: Callable[[dict[str, Result]], dict] | None = None


def plan(stages: dict[str, Stage], *, budget_usd: float) -> dict:
    if not stages or not isfinite(budget_usd) or budget_usd <= 0:
        raise ValueError("Provide stages and a finite positive workflow budget")
    graph = TopologicalSorter()
    for name, stage in stages.items():
        if not name or set(stage.needs) - stages.keys() or len(stage.needs) != len(set(stage.needs)):
            raise ValueError(f"Invalid dependencies for {name}")
        graph.add(name, *stage.needs)
    order = list(graph.static_order())
    previews = {name: preview(**stages[name].options) for name in order}
    cap = sum(p["budget_usd"] for p in previews.values())
    if cap > budget_usd + 1e-10:
        raise ValueError("Combined stage limits exceed workflow budget")
    return {"order": order, "edges": [(p, n) for n in order for p in stages[n].needs],
            "estimated_cap_usd": cap, "previews": previews}


def bind(stage, parents):
    if set(parents) != set(stage.needs):
        raise ValueError("Missing or unexpected workflow parent")
    if any(r.record.status != "completed" or not r.record.metrics or
           not r.record.metrics.task_success for r in parents.values()):
        return None
    updates = stage.inputs(parents) if stage.inputs else {}
    if not isinstance(updates, dict) or updates.keys() - {"shared_brief", "context_documents", "starting_weights"}:
        raise ValueError("Stage inputs can only supply evidence, briefs or starting weights")
    options = {**stage.options, **updates}
    preview(**options)
    return options


async def execute(stages: dict[str, Stage], *, budget_usd: float, directory=None):
    """Stages run sequentially. Each study retains its configured agent parallelism."""
    from copy import deepcopy
    stages = deepcopy(stages)
    compiled = plan(stages, budget_usd=budget_usd)
    results = {}
    provider_failure = False
    for name in compiled["order"]:
        stage = stages[name]
        parents = {k:results[k] for k in stage.needs}
        if provider_failure or any(r is None for r in parents.values()):
            results[name] = None
            continue
        options = bind(stage, parents)
        if options is None:
            results[name] = None
            continue
        if options["budget_usd"] != compiled["previews"][name]["budget_usd"]:
            raise ValueError("Stage budget changed after preview")
        result = await run(directory=directory, **options)
        results[name] = result
        provider_failure = result.record.stop_reason == "provider_error"
    return results
