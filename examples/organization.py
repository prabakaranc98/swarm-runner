"""Preview comparisons of leadership, publishing rights and scheduling. No model calls."""
from itertools import product
import json

from programme import SESSIONS, check, score
from swarm_lab.sdk import ToolSpec, preview, register_document


def register():
    return register_document(
        "organization_study", output="programme.json", check=check, evidence_tool="score_sessions",
        goal="Choose three non-overlapping sessions maximizing audience points. Touching boundaries are valid. "
             "Each entry is [start, end, points]. " + json.dumps(SESSIONS) +
             " Submit JSON with codes, points and a rationale explaining a tradeoff in at least 40 characters.",
        tools=(ToolSpec("score_sessions", score, "private", 'Score {"codes":["A","D","F"]}. Zero means overlap.',
                        effect="local_read"),))


def options(study, size, scheduling, *, coordinator=None, publisher=None):
    """Apply organization choices to the same task, resources, model and budget."""
    ids = [f"a{i:03d}" for i in range(size)]
    if any(actor is not None and actor not in ids for actor in (coordinator, publisher)):
        raise ValueError("Coordinator and publisher must belong to the team")
    tools = ["score_sessions", "fs_list", "fs_read", "inbox_read", "work_list", "work_update",
             "memory_read", "memory_write", "context_focus"]
    grants = {actor: tools + (["fs_write"] if publisher in (None, actor) else []) for actor in ids}
    brief = ["The same session data and scoring rule are available to everyone."]
    if coordinator:
        brief.append(f"{coordinator} is asked to coordinate the team. Peers can communicate directly.")
    if publisher:
        brief.append(f"Only {publisher} can publish the shared result.")
    return dict(experiment=study, provider="anthropic", model="claude-sonnet-5-6", purpose="work",
                n_agents=size, concurrency=size, scheduling=scheduling, rounds=3, seed=71,
                topology="broadcast_board", speak_policy="all", prompt_condition="implicit",
                tool_permissions=grants, context_policy=dict(runtime_guide=True),
                shared_brief=" ".join(brief), budget_usd=1.50, budget_tokens=500000, max_tokens=1600,
                retry_attempts=1)


def matrix():
    study = register()
    for size, scheduling in product((1, 5, 6, 7), ("rounds", "independent")):
        arms = [("solo", None, None)] if size == 1 else [
            ("peers", None, None), ("leader_forum", "a000", None),
            ("publisher_only", None, "a000"), ("coordinator_publisher", "a000", "a000")]
        for arm, coordinator, publisher in arms:
            opts = options(study, size, scheduling, coordinator=coordinator, publisher=publisher)
            plan = preview(**opts)
            cfg = plan["config"]
            writers = [who for who, grants in cfg["tool_permissions"].items() if "fs_write" in grants]
            if (cfg["scheduling"] != scheduling or cfg["n_agents"] != size or cfg["concurrency"] != size
                    or cfg["topology"] != "broadcast_board" or cfg["speak_policy"] != "all"
                    or cfg["final_writer"] or cfg["agent_goals"] or cfg["roles"] or cfg["file_leads"]
                    or cfg["tool_permissions"] != opts["tool_permissions"]
                    or writers != ([publisher] if publisher else list(opts["tool_permissions"]))):
                raise RuntimeError(f"Resolved configuration changed for {size}, {scheduling}, {arm}")
            yield dict(pattern=arm, agents=size, scheduling=scheduling, writers=len(writers),
                       estimate=plan["estimate"]["estimated_usd"], cap=plan["budget_usd"])


if __name__ == "__main__":
    print(json.dumps(list(matrix()), indent=2))
