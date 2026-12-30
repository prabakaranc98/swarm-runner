"""A product study where teammates design a mobile planner together."""

from pydantic import ValidationError

from swarm_lab.experiments.planner.app import PlannerDesign, Section, Workflow, render_app
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.skills import Skill

DESIGN_FILE = "planner.json"
SCHEMA_EXAMPLE = PlannerDesign(
    title="Week by week",
    introduction="Pick a task, reflect on your day, and keep an idea in view.",
    accent="#705173",
    planning=Section(title="Plan", prompt="Choose one small task for today."),
    journal=Section(title="Journal", prompt="What is worth remembering about today?"),
    vision=Section(title="Vision board", prompt="Capture a project you want to work toward."),
    workflow=Workflow(
        start_section="planning", task_order="deadline",
        journal_cues=["What moved forward today?", "What would make tomorrow easier?"],
        vision_groups=["Personal", "Learning", "Work"],
    ),
)

OBSERVATION = ObservationSpec(
    subgoals=("discovery", "interaction", "validation"),
    subgoal_patterns={
        "discovery": (r"\b(search|interview|reference)\b",),
        "interaction": (r"\b(planning|journal|vision)\b",),
        "validation": (r"\b(validate_planner|accessibility|test)\b",),
    },
    file_hints={"interaction": (DESIGN_FILE,)},
    artifact_names=(DESIGN_FILE,),
    dashboard_archive_inputs=(),
    artifact_kind="web_app",
)


def inspect_design(workspace, path: str) -> tuple[PlannerDesign | None, dict]:
    try:
        content = workspace.read(path, limit=8001)
    except FileNotFoundError:
        return None, {"ok": False, "reason": "missing", "detail": f"{path} does not exist", "path": path}
    try:
        if len(content) > 8000:
            raise ValueError("Planner design exceeds 8,000 characters")
        design = PlannerDesign.model_validate_json(content)
    except ValidationError as exc:
        detail = "; ".join(
            f"{'.'.join(map(str, issue['loc'])) or 'document'}: {issue['msg']}"
            for issue in exc.errors(include_url=False, include_input=False)[:6]
        )
        return None, {"ok": False, "reason": "schema", "detail": detail, "path": path}
    except ValueError as exc:
        return None, {"ok": False, "reason": "size", "detail": str(exc), "path": path}
    return design, {"ok": True, "reason": None, "detail": None, "path": path}


def validate_planner(*, workspace, args: dict, **_kwargs) -> dict:
    design, report = inspect_design(workspace, str(args.get("path") or DESIGN_FILE))
    if design is None:
        raise ValueError(report["detail"])
    return {
        "path": report["path"], "workflow": design.workflow.model_dump(),
        "features": ["dated and filterable tasks", "dated journal", "image and next step per goal", "local backup and restore"],
    }


class PlannerPlugin(SwarmStudyPlugin):
    turn_protocol = "actions"

    def __init__(self) -> None:
        super().__init__(StudySpec(
            id="mobile_planner",
            kind="product_design",
            name="Mobile planner",
            common_goal=(
                "Together design a useful mobile planner for an adult organizing their day. "
                "Make planning, journaling and a vision board feel distinct and coherent."
            ),
            artifact=DESIGN_FILE,
            default_n_agents=3,
            voices=(),
            observation=OBSERVATION,
            mock_artifact=SCHEMA_EXAMPLE.model_dump_json(indent=2),
            search_hits=(
                {
                    "title": "W3C mobile accessibility guidance",
                    "url": "https://www.w3.org/WAI/standards-guidelines/mobile/",
                    "snippet": "Reference for reviewing mobile layouts and input accessibility.",
                },
            ),
        ))
        self.skills = (Skill(
        "mobile-planner-design", "2",
            "Evaluate mobile planning, reflection and visual goal capture.",
            "Give each activity a distinct purpose. Keep task capture short, use an open-ended journal prompt, "
            "and invite a concrete idea or longer-term goal on the vision board. Review the app at phone width. "
            "Choose the starting section, task order, optional journal cues and vision groups for the audience. "
            "Use plain labels, descriptive input prompts and short strings. Validate before sharing the final design.",
        ),)

    def system_prompt(self, agent, config) -> str:
        return (
            self.style_prompt(agent, config)
            + "\nPublish shared planner.json. The harness builds a standalone responsive app from its JSON. "
            "The design must specify title, introduction, accent as a six-digit hex color, and "
            "planning, journal and vision sections with title and prompt strings. "
            "Choose workflow.start_section (planning, journal or vision), workflow.task_order (entry or deadline), "
            "up to four journal_cues and up to five distinct vision_groups. Choose values that suit the user's day. "
            "The app lets users date and edit tasks, save dated reflections, and put an image and a next step on a goal. "
            "A next step can be added to the plan. "
            "Use the example for its shape and make your own design choices. "
            f"Example: {SCHEMA_EXAMPLE.model_dump_json()}\n"
            "Return JSON with actions. Use action=tool with tool and args, say with optional to, "
            "handoff with to and path, meet with attendees, or pass. "
            "For fs_write provide path, scope and content. Read a current shared file before editing it. "
            "You can search, read your skills, and coordinate through the shared board and direct messages."
        )

    def mock_plan(self, agent_index, config, round_index, context=None) -> list[dict]:
        if round_index == 1 and agent_index == 0:
            return [
                {"action": "tool", "tool": "fs_write", "args": {
                    "path": DESIGN_FILE, "scope": "private", "content": self.spec.mock_artifact,
                }},
                {"action": "tool", "tool": "validate_planner", "args": {"path": DESIGN_FILE}},
                {"action": "tool", "tool": "publish", "args": {"path": DESIGN_FILE}},
                {"action": "say", "text": "The planner design is available for review."},
            ]
        return [{"action": "tool", "tool": "validate_planner", "args": {"scope": "shared", "path": DESIGN_FILE}}]

    def extra_tools(self) -> tuple[ToolSpec, ...]:
        return (ToolSpec(
            "validate_planner", validate_planner, "either",
            "Validate planner.json in private or shared scope and report missing fields",
            effect="local_read",
        ),)

    def required_artifact_report(self, space) -> dict:
        return inspect_design(space.shared, DESIGN_FILE)[1]

    def annotate_observation(self, space, observation: dict) -> None:
        design, report = inspect_design(space.shared, DESIGN_FILE)
        observation["artifact_validation"] = report
        observation["deck_produced"] = report["ok"]
        if design:
            observation["view_html"] = render_app(design)
            observation["figured_out"] = ["The planner design passed the schema check and rendered as a web app."]
        else:
            observation["unresolved"] = [report["detail"]]
