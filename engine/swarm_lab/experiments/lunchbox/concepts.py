"""Agent-authored dimensions and mechanisms for the three WebGL concepts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, model_validator

from swarm_lab.experiments.lunchbox.packout import Bay, Dimensions, layout_issues
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.workspace import Workspace

CONCEPTS_FILE = "lunchbox-concepts.json"


class LunchboxConcept(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Annotated[str, Field(min_length=3, max_length=60)]
    closure: Literal["hinge", "lift", "slide"]
    color: Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
    envelope_mm: Dimensions
    tray_mm: Dimensions
    bays: Annotated[list[Bay], Field(min_length=1, max_length=6)]
    use: Annotated[str, Field(min_length=12, max_length=160)]
    tradeoff: Annotated[str, Field(min_length=12, max_length=160)]

    @model_validator(mode="after")
    def layout_fits(self):
        if issues := layout_issues(self.envelope_mm, self.tray_mm, self.bays):
            raise ValueError(" ".join(issues[:3]))
        return self


class LunchboxSeries(RootModel[tuple[LunchboxConcept, LunchboxConcept, LunchboxConcept]]):
    @model_validator(mode="after")
    def distinct_concepts(self):
        if len({concept.closure for concept in self.root}) != 3:
            raise ValueError("Provide a hinged lid, a lift-off lid and a sliding lid.")
        if len({concept.name.casefold() for concept in self.root}) != 3:
            raise ValueError("Give the concepts distinct names.")
        return self


def read_concepts(workspace: Workspace) -> dict:
    try:
        payload, identity = workspace.read_version(CONCEPTS_FILE)
    except FileNotFoundError:
        return {"concepts": [], "detail": f"Publish three dimensioned models in {CONCEPTS_FILE}."}
    except (OSError, ValueError):
        return {"concepts": [], "detail": f"Could not read {CONCEPTS_FILE}."}
    try:
        series = LunchboxSeries.model_validate_json(payload)
    except ValidationError as exc:
        issues = [
            f"{'.'.join(map(str, error['loc'])) or 'concepts'}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)[:4]
        ]
        return {"concepts": [], "detail": " ".join(issues)}
    return {
        "concepts": series.model_dump(mode="json"),
        "identity": {"path": CONCEPTS_FILE, **identity},
        "detail": "Three modeled opening mechanisms and dimensioned bay layouts.",
    }


def _check_concepts(*, workspace: Workspace, **_kwargs) -> dict:
    report = read_concepts(workspace)
    return {
        "valid": bool(report["concepts"]), "detail": report["detail"],
        "models": [row["name"] for row in report["concepts"]],
        "source": report.get("identity"),
    }


CONCEPTS_TOOL = ToolSpec(
    "check_lunchbox_concepts", _check_concepts, "either",
    "Validate lunchbox-concepts.json for three closures and dimensioned bay layouts before WebGL rendering.",
    effect="local_read",
)
