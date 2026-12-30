"""Validate an agent-authored planner and render a self-contained app."""

import html
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ASSETS = Path(__file__).parent
STYLE = (ASSETS / "planner.css").read_text(encoding="utf-8")
SCRIPT = (ASSETS / "planner.js").read_text(encoding="utf-8")
ShortLabel = Annotated[str, Field(min_length=2, max_length=28)]
ReflectionCue = Annotated[str, Field(min_length=8, max_length=100)]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=2, max_length=40)
    prompt: str = Field(min_length=10, max_length=160)


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    start_section: Literal["planning", "journal", "vision"] = "planning"
    task_order: Literal["entry", "deadline"] = "entry"
    journal_cues: list[ReflectionCue] = Field(default_factory=list, max_length=4)
    vision_groups: list[ShortLabel] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def distinct_options(self):
        if len({group.casefold() for group in self.vision_groups}) != len(self.vision_groups):
            raise ValueError("Vision groups must have distinct names")
        return self


class PlannerDesign(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=60)
    introduction: str = Field(min_length=12, max_length=160)
    accent: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    planning: Section
    journal: Section
    vision: Section
    workflow: Workflow = Field(default_factory=Workflow)

    @model_validator(mode="after")
    def distinct_sections(self):
        sections = (self.planning, self.journal, self.vision)
        if len({item.title.casefold() for item in sections}) != len(sections):
            raise ValueError("Give planning, journal and vision distinct titles")
        return self


FIELDS = {
    "planning": '<label class="field" for="task-due">Due date <input id="task-due" type="date"></label>',
    "journal": '<label class="field" for="journal-date">Entry date <input id="journal-date" type="date" required></label>',
    "vision": (
        '<label class="field" for="vision-next">Next step <input id="vision-next" maxlength="160"></label>'
        '<label class="field" for="vision-image">Image <input id="vision-image" type="file" '
        'accept="image/jpeg,image/png,image/webp" aria-describedby="image-help"></label>'
        '<small id="image-help">Optional JPEG, PNG or WebP, up to 1 MB.</small>'
        '<label id="vision-remove-image" hidden><input id="remove-image" type="checkbox"> Remove current image</label>'
    ),
}
SECTIONS = (
    ("planning", "Add task", "Tasks", "No tasks here yet."),
    ("journal", "Save entry", "Entries", "Your dated reflections will appear here."),
    ("vision", "Add goal", "Goals", "Add a goal to start your board."),
)


def render_app(design: PlannerDesign) -> str:
    workflow = design.workflow
    extra_fields = dict(FIELDS)
    if workflow.vision_groups:
        options = "".join(f"<option>{html.escape(group)}</option>" for group in workflow.vision_groups)
        extra_fields["vision"] = (
            '<label class="field" for="vision-group">Group <select id="vision-group">'
            f'<option value="">No group</option>{options}</select></label>'
            + extra_fields["vision"]
        )

    cues = "".join(
        f'<button class="secondary cue" type="button" data-cue="{html.escape(cue, quote=True)}">{html.escape(cue)}</button>'
        for cue in workflow.journal_cues
    )
    navigation, panels = [], []
    for key, action, results, empty in SECTIONS:
        section = getattr(design, key)
        active = key == workflow.start_section
        title = html.escape(section.title)
        navigation.append(
            f'<button type="button" data-open="{key}" aria-controls="{key}-panel" '
            f'aria-pressed="{str(active).lower()}">{title}</button>'
        )
        extra = (
            '<label class="field filter" for="task-filter">Show '
            '<select id="task-filter"><option value="all">All tasks</option>'
            '<option value="open">Open</option><option value="done">Done</option></select></label>'
            if key == "planning" else ""
        )
        panels.append(
            f'<section id="{key}-panel" class="panel {key}" aria-labelledby="{key}-heading"'
            f'{" hidden" if not active else ""}>'
            f'<div class="composer"><h2 id="{key}-heading">{title}</h2>'
            f'<form data-section="{key}">'
            f'<label class="field" for="{key}">{html.escape(section.prompt)}'
            f'<textarea id="{key}" required maxlength="{2000 if key == "journal" else 160}"></textarea></label>'
            + (f'<div class="cues" aria-label="Reflection cues">{cues}</div>' if key == "journal" and cues else "")
            + extra_fields[key]
            + f'<p id="{key}-error" class="error" role="status" hidden></p>'
            f'<div class="form-actions"><button data-save data-label="{action}">{action}</button>'
            '<button class="secondary" data-cancel type="button" hidden>Cancel edit</button></div></form></div>'
            f'<div class="collection"><div class="collection-heading"><h3>{results}</h3>{extra}</div>'
            f'<p class="empty" id="{key}-empty">{empty}</p><ul class="entries" id="{key}-items"></ul>'
            '</div></section>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>{html.escape(design.title)}</title>
<style>
:root {{ --accent: {design.accent}; }}
{STYLE}
</style>
</head>
<body data-start="{workflow.start_section}" data-task-order="{workflow.task_order}">
<main>
<header>
<div><h1>{html.escape(design.title)}</h1><p>{html.escape(design.introduction)}</p></div>
<div class="today"><time id="today"></time><span id="task-count"></span></div>
</header>
<nav aria-label="Planner sections">{"".join(navigation)}</nav>
<p id="storage-status" role="status"></p>
{"".join(panels)}
<details class="backup">
<summary>Backup and restore</summary>
<div class="backup-controls">
<p id="backup-help">A backup contains your saved tasks, journal entries, goals and images. Restoring adds entries to this planner and skips matching copies.</p>
<button id="backup-download" class="secondary" type="button">Download backup</button>
<label class="field" for="backup-file">Restore a backup <input id="backup-file" type="file" accept=".json,application/json" aria-describedby="backup-help"></label>
<p id="backup-status" role="status"></p>
</div>
</details>
</main>
<script>{SCRIPT}</script>
</body>
</html>"""
