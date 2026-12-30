"""Launch independently authored static storyboard studies. The runner supplies no drawings."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.models import mixed_ten
from swarm_lab.providers.registry import ProviderRegistry


def plan(case):
    pooh = case == "pooh"
    brief = (
        "Adapt the classic book incident where Winnie-the-Pooh visits Rabbit, eats too much honey, gets stuck "
        "in the burrow entrance, waits and is pulled free. Use your own compositions, original captions and a "
        "golden, round, bare teddy bear A with dark ears and small eyes. B is Rabbit. Show the comedy physically."
        if pooh else "Invent a silent science-fiction short story about a tiny postal robot A carrying the last "
        "letter on a flooded planet. B is a character or object of your choice. Make a surprising visual ending. "
        "No speech or on-screen lettering. Caption lines are production notes outside each shot."
    )
    roles = ["Direct the visual story. Write story.md now. Give six short numbered staging decisions. "
             "Then check for omissions and suggest specific corrections.",
             "Design two memorable detailed sprites. Draw cast.px immediately with readable expressions, "
             "outline, highlights, contrast and silhouettes. Keep their design stable."] + [
             f"Own shot-{i}.px. Draw it in your first turn using the story brief even if the cast is still coming. "
             "Use layered setting, shadows and clean composition. Read story.md and check continuity when available."
             for i in range(1, 7)] + [
             "Continuity editor. Review story.md and shots 1 to 3. Check for a clear opening and screen direction.",
             "Visual editor. Review cast.px and shots 4 to 6. Check character visibility and emotional payoff."]
    actors = [f"a{j:03d}" for j in range(10)]
    return dict(experiment="storyboard", provider="openai", model="gpt-6-luna", agent_models=mixed_ten(),
                topology="broadcast_board", scheduling="rounds", n_agents=10, rounds=3, seed=7, concurrency=4,
                purpose="work", prompt_condition="explicit", budget_usd=1.45, budget_tokens=850000,
                max_tokens=3200, retry_attempts=2, shared_brief=brief+" Prioritize drawing. Keep cast under 65 lines. "
                "Use pass once you finish each round's work. Review the latest version before changing it.",
                agent_goals=dict(zip(actors, roles)), tool_permissions={a: ["fs_list", "fs_read", "fs_write",
                    "pixel_preview", "peer_check", "inbox_read", "memory_write", "memory_read"] for a in actors})


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--case", choices=["pooh", "letter", "both"], default="pooh")
    args = parser.parse_args()
    cases = ["pooh", "letter"] if args.case == "both" else [args.case]
    for case in cases:
        resolve_run_config(plan(case))
    print(f"{len(cases)} cases. Estimated maximum ${1.45*len(cases):.2f}.", flush=True)
    if not args.live:
        return
    manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
    try:
        async with asyncio.TaskGroup() as group:
            for case in cases:
                record = await manager.start(plan(case))
                print(case, record.id, flush=True)
                async def follow(job):
                    await job
                group.create_task(follow(manager._tasks[record.id]))
    finally:
        manager.close()


if __name__ == "__main__":
    asyncio.run(main())
