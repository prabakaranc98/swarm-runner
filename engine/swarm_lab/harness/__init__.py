"""Custom swarm harness: agents, topologies, incentives, bus, logs, and replay."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from swarm_lab.harness.manager import RunManager, get_run_manager, reset_run_manager

__all__ = ["RunManager", "get_run_manager", "reset_run_manager"]


def __getattr__(name: str):
    # Keep the public manager exports without importing the swarm and provider
    # registry when a caller only needs an independent harness submodule.
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module("swarm_lab.harness.manager"), name)
    globals()[name] = value
    return value
