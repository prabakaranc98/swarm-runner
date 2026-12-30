"""Operator-supplied size checks on declared, shared text deliverables."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OutputConstraint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str = Field(min_length=1, max_length=280)
    unit: Literal["words", "characters", "lines"]
    minimum: int = Field(ge=0)
    maximum: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.minimum > self.maximum:
            raise ValueError("Minimum must be at most maximum")
        return self

    def inspect(self, text: str | None):
        count = None
        if text is not None:
            count = {"words": lambda: len(text.split()), "characters": lambda: len(text),
                     "lines": lambda: len(text.splitlines())}[self.unit]()
        return {**self.model_dump(), "observed": count,
                "met": count is not None and self.minimum <= count <= self.maximum}


def check_outputs(criteria, read, constraints):
    """Never turn evaluator configuration into arbitrary filesystem access."""
    checks = []
    for rule in constraints:
        if rule.path not in criteria:
            raise ValueError("Output constraint must name a declared review file")
        checks.append(rule.inspect(read(rule.path)))
    return checks


def submission_error(path, content, constraints):
    """Check a candidate before it replaces the last reviewable version."""
    if not isinstance(content, str) or not content.strip():
        return None  # The tool handles malformed content.
    errors = []
    for rule in constraints:
        if rule.path == path and not (test := rule.inspect(content))["met"]:
            observed = test["observed"]
            excess = observed > rule.maximum
            delta = observed - rule.maximum if excess else rule.minimum - observed
            margin = (rule.maximum - rule.minimum) // 5
            target = rule.maximum - margin if excess else rule.minimum + margin
            counting = " Count every whitespace-separated token, including headings." if rule.unit == "words" else ""
            errors.append(f'{observed} {rule.unit}, required {rule.minimum}–{rule.maximum}. '
                          f'{"Remove" if excess else "Add"} at least {delta} {rule.unit}. '
                          f'Aim for {target} {rule.unit} total.{counting}'.rstrip("."))
    if errors:
        return f'{path} was not saved. ' + ". ".join(errors) + ". Revise and resubmit the full file."
    return None


def revision_error(plugin, shared, path, content):
    """Evaluate a proposed repair against only its public, declared dependencies.

    Called under the same workspace lock as the write. The optional study hook
    gets plain text and cannot fetch arbitrary private files via this interface.
    """
    from swarm_lab.harness.review_policy import policy_for
    check = getattr(plugin, "check_revision", None)
    if not callable(check) or not isinstance(content, str) or not content.strip():
        return None
    dependencies = {}
    for rule in policy_for(plugin).for_path(path):
        try:
            dependencies[rule.source] = shared.read_version(rule.source)[0]
        except FileNotFoundError:
            continue
    if error := check(path, content, dependencies):
        return f"{path} was not saved. {error} Revise and resubmit the full file."
    return None
