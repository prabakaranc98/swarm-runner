from __future__ import annotations

from pathlib import Path
from typing import Any


def storage_layout(run_root: str | Path, agent_ids: list[str], shared_log: str | Path) -> dict[str, Any]:
    """Ordinary storage layout for one run.

    Per-agent stores hold local state. The shared log holds swarm records.
    The shared filesystem holds artifacts.
    """
    root = Path(run_root)
    return {
        "shared_log": str(shared_log),
        "shared_artifacts": str(root / "shared"),
        "agents": {
            agent_id: {
                "database": str(root / "agents" / agent_id / "agent.sqlite"),
                "memory": str(root / "agents" / agent_id / "memory" / "journal.md"),
                "notes": str(root / "agents" / agent_id / "notes"),
            }
            for agent_id in agent_ids
        },
        "references": [
            "per-agent store",
            "shared log",
            "artifact storage",
        ],
    }
