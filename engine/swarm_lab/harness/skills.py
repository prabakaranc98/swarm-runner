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
