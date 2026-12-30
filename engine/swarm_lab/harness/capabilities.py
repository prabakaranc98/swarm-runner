"""Resolve the host-installed capability inventory and each agent's grants."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from swarm_lab.harness.context_documents import CONTEXT_READ, ContextDocument, ContextPack
from swarm_lab.harness.kit import ToolKit, ToolSpec, kit_for, permissions_for
from swarm_lab.harness.skills import Skill, study_skills
from swarm_lab.harness.types import RunConfig
from swarm_lab.harness.work_board import WorkBoard


def study_kit(
    plugin: Any, *, enable_wait: bool, skill_selections: dict[str, list[str]] | None = None,
    context: ContextPack | None = None,
) -> ToolKit:
    """Build the same registry for discovery, validation and tool execution."""
    kit = kit_for(plugin)
    for spec in WorkBoard.tools(enable_wait=enable_wait):
        kit.register(spec)
    if context and context.documents:
        kit.register(context.tool())
    skills = study_skills(plugin)
    if skills:
        selections = skill_selections or {}

        def read_skill(*, agent_id: str, args: dict, **_kwargs) -> dict:
            name = str(args.get("name") or "")
            if name not in skills or name not in selections.get(agent_id, skills):
                raise ValueError("Skill is unavailable for this agent")
            return skills[name].receipt()

        kit.register(ToolSpec(
            "skill_read", read_skill, "private", "Read an assigned skill by name",
            effect="local_read", reference_field="instructions",
        ))
    return kit


@dataclass(frozen=True)
class AgentCapabilities:
    kit: ToolKit
    permissions: dict[str, frozenset[str]]
    skills: dict[str, tuple[Skill, ...]]
    context: ContextPack

    def fingerprint(self) -> str:
        """Identify the resolved contracts that affect this run's prompts and actions."""
        tools = set().union(*self.permissions.values())
        selected_skills = {skill for entries in self.skills.values() for skill in entries}
        evidence = {
            "tools": sorted(
                (descriptor for descriptor in self.kit.descriptors() if descriptor["name"] in tools),
                key=lambda descriptor: descriptor["name"],
            ),
            "permissions": {identity: sorted(names) for identity, names in self.permissions.items()},
            "skills": {identity: [skill.name for skill in entries] for identity, entries in self.skills.items()},
            "skill_content": [
                {**skill.receipt(), "description": skill.description}
                for skill in sorted(selected_skills, key=lambda entry: entry.name)
            ],
        }
        if self.context.documents:
            evidence["context_documents"] = self.context.fingerprint_entries()
        return sha256(json.dumps(evidence, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def resolve_capabilities(
    plugin: Any, config: RunConfig, identities: Iterable[str], *, documents: Sequence[ContextDocument] = (),
) -> AgentCapabilities:
    context = ContextPack(documents)
    kit = study_kit(
        plugin, enable_wait=config.scheduling == "independent", skill_selections=config.agent_skills, context=context,
    )
    skills = study_skills(plugin)
    selections = config.agent_skills or {}
    assigned = {}
    permissions = {}
    for identity in identities:
        allowed = permissions_for(config, identity, kit)
        assigned[identity] = tuple(skills[name] for name in selections.get(identity, skills))
        if not assigned[identity] and "skill_read" in allowed:
            allowed = allowed - {"skill_read"}
        if CONTEXT_READ in allowed and not context.has_access(identity):
            allowed = allowed - {CONTEXT_READ}
        permissions[identity] = allowed
    return AgentCapabilities(kit, permissions, assigned, context)
