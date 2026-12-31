"""Self-organizing team. No assigned roles or pre-populated tickets."""
import argparse
import asyncio
from pathlib import Path
from scaling import launch, MODEL
from swarm_lab.sdk import register_document, preview


def plan(*, require_task_receipt=True):
    study = register_document("accessibility_walk", output="guide.md",
        require_task_receipt=require_task_receipt, version="2" if require_task_receipt else "1",
        goal="As a team, create guide.md, a concise 30-minute accessibility walk for a public library. "
             "Include an arrival test, navigation test, and a way to record problems and verify repairs. "
             "Use original hypothetical examples, avoid legal claims. The handover must include a shared "
             "task log using work_update with claimed and completed work linked to real shared files. "
             "Choose your own roles and approach. Do not contact anyone.")
    tools = ["fs_write","fs_read","fs_list","work_update","work_list","inbox_read","assemble_private","publish"]
    return {"library":dict(experiment=study, purpose="work", provider="anthropic", model=MODEL,
        budget_usd=.42, budget_tokens=250000, retry_attempts=1, max_tokens=1100, seed=72,
        scheduling="rounds", speak_policy="all", topology="broadcast_board", n_agents=5, concurrency=5, rounds=3,
        tool_permissions={f"a{i:03d}":tools for i in range(5)},
        context_policy=dict(project_board=True,retain_updates=True,fresh_board=True),
        shared_brief="Nobody is preassigned. Use the task board to divide ownership and prevent duplication. "
                     "Use shared scope for work_update. Post with title and target_path for a deliverable, claim with id and revision, "
                     "complete with id, current revision and path to your own shared output. "
                     "Keep drafts short and leave time for integration. Pass once done.")}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true")
    cfg = plan()
    print(preview(**cfg["library"])["estimate"], flush=True)
    if p.parse_args().live:
        asyncio.run(launch(cfg, Path(".swarm-lab/delegation"), 1))
