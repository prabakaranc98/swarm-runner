"""Compatibility import. The capstone runs on the general teamwork engine."""

from swarm_lab.experiments.capstone.plugin import CapstonePlugin
from swarm_lab.harness.teamwork import TeamworkEngine

CapstoneEngine = TeamworkEngine

__all__ = ["CapstoneEngine", "CapstonePlugin", "TeamworkEngine"]
