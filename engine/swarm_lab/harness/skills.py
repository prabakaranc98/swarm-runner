"""Versioned procedural content installed by the study host."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    description: str
    instructions: str

    def __post_init__(self) -> None:
        if not self.name or not self.version or not self.description or not self.instructions:
            raise ValueError("A skill needs a name, version, description and instructions")
        if len(self.instructions) > 6000:
            raise ValueError("Keep skill instructions within 6,000 characters")

    def receipt(self) -> dict[str, str]:
        return {"skill": self.name, "version": self.version, "instructions": self.instructions}


def study_skills(plugin) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for skill in getattr(plugin, "skills", ()):
        if skill.name in skills:
            raise ValueError(f"Duplicate skill: {skill.name}")
        skills[skill.name] = skill
    return skills


def trial_skill(text: str) -> Skill:
    """A read-only, single-agent trial. No code loading or writes to the installed skill set."""
    from hashlib import sha256

    if not isinstance(text, str) or not (10 <= len(text.strip()) <= 1200):
        raise ValueError("Trial instructions must contain 10 to 1200 characters.")
    instructions = text.strip()
    return Skill("trial", sha256(instructions.encode()).hexdigest()[:12],
                 "Operator-selected trial procedure. Use skill_read with name trial to inspect it.", instructions)


def propose_skill(*, args: dict, agent_id: str, **_) -> dict:
    """Persist a proposal in the normal tool receipt. Nothing is automatically activated."""
    if set(args) - {"instructions", "observation", "scope"}:
        raise ValueError("Supply only instructions and an observation.")
    evidence = args.get("observation")
    if not isinstance(evidence, str) or not (10 <= len(evidence.strip()) <= 480):
        raise ValueError("Describe the observed failure or improvement in 10 to 480 characters.")
    proposal = trial_skill(args.get("instructions"))
    return {**proposal.receipt(), "agent": agent_id, "observation": evidence.strip(), "activated": False}
