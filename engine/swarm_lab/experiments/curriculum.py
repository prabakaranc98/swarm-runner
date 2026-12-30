"""A shared ten-module course. Each module is a versioned, independently writable artifact."""

import json
import re
from dataclasses import replace

from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin, VOICES, _obs
from swarm_lab.harness.skills import Skill

PATHS = tuple(f"course/week-{i:02}.md" for i in range(1, 11))
BRIEF = (
    "Build a practical 10-week 2027 AI course for a small business owner. Start with a real task "
    "and finish with a measured pilot. Publish course/week-01.md through course/week-10.md. "
    "Each file must start with a unique # title and have three separate lines starting with "
    "Outcome, Exercise and Check, each followed by a dash and a concrete instruction. "
    "Choose unfinished weeks together. Review a peer's work and check continuity."
)
LESSONS = (
    ("Find the bottleneck", "Select a recurring task worth changing", "Time five support replies", "Report median minutes and the main source of delay"),
    ("Build a safe sample", "Remove sensitive details from example requests", "Create ten fictional support tickets", "Check for identifiers and missing edge cases"),
    ("Write a task brief", "Specify inputs and an acceptance rule", "Draft a response template with a fallback", "Test a ticket missing its order number"),
    ("Establish a baseline", "Separate usefulness from writing style", "Score five manual replies with one rubric", "Record errors and reviewer disagreement"),
    ("Ground the answer", "Connect answers to approved information", "Draft replies using a sample returns policy", "Verify every policy claim against a passage"),
    ("Use a tool", "Limit automation to reversible actions", "Mock an order lookup with a local table", "Test a missing order and duplicate records"),
    ("Route exceptions", "Keep ambiguous requests under human review", "Route refund disputes to a review queue", "Confirm all test disputes reach the queue"),
    ("Compare designs", "Choose based on held-out examples", "Blindly compare two drafts per new ticket", "Count factual errors and ties before choosing"),
    ("Budget the workflow", "Estimate cost per resolved ticket", "Include review time and repeated attempts", "Recalculate for twice the usual error rate"),
    ("Run a pilot", "Decide whether to keep the workflow", "Repeat the timed baseline on fresh fictional tickets", "Compare median time and errors against a written stop rule"),
)


def modules(space):
    return [space.shared.artifact((path,)) or "" for path in PATHS]


def gaps(texts):
    titles = set()
    for path, text in zip(PATHS, texts, strict=True):
        title = re.match(r"^# ([^\n]+)", text)
        key = title[1].strip().casefold() if title else ""
        if not key or key in titles or not all(
            re.search(rf"(?m)^{label} - \S[^\n]{{9,}}$", text) for label in ("Outcome", "Exercise", "Check")
        ):
            yield path
        titles.add(key)


class Curriculum(SwarmStudyPlugin):
    turn_protocol = "actions"
    skills = (Skill("course_review", "1", "Check learning progression and practical assessment.",
                    "Read the prior module. Identify the learner's output. Make the next exercise use it. "
                    "Test the assessment on a plausible failure. Give the author a specific revision."),)

    def __init__(self):
        observation = replace(_obs(("design", "exercise", "review"), "course/", ("Exercise", "Check")),
                              artifact_names=PATHS, artifact_kind="course")
        super().__init__(StudySpec("curriculum_2027", "knowledge_work", "AI curriculum for 2027", BRIEF,
                                   PATHS[0], 10, VOICES, observation, ""))

    def system_prompt(self, agent, config):
        return (self.style_prompt(agent, config) + '\nReturn JSON with an "actions" list. Use say to coordinate. '
                'Example action {"action":"tool","tool":"fs_write","args":{"scope":"shared",'
                '"path":"course/week-01.md","content":"..."}}. Read an existing file before revising it.')

    def required_artifact_report(self, space):
        texts = modules(space)
        missing = list(gaps(texts))
        if missing:
            return {"ok": False, "path": missing[0], "reason": "sections" if any(texts) else "missing",
                    "detail": "Complete or fix " + ", ".join(missing)}
        return {"ok": True, "path": PATHS[0], "paths": list(PATHS), "reason": None,
                "detail": "Ten distinct weeks each have an outcome, exercise and check."}

    def canonical_artifact(self, space):
        return {"text": "\n\n".join(text for text in modules(space) if text) or None}

    def annotate_observation(self, space, observation):
        texts = modules(space)
        missing = set(gaps(texts))
        observation["artifact_checks"] = [
            {"label": f"Week {i}", "met": path not in missing,
             "detail": f"{path} · {space.shared.last_author(path) or 'unwritten'}"}
            for i, path in enumerate(PATHS, 1)
        ]
        observation["deck_markdown"] = self.canonical_artifact(space)["text"]

    def mock_plan(self, agent_index, config, round_index, context=None):
        # The script divides the files explicitly. Live agents choose their own work.
        plan = []
        if round_index == 1:
            for i in range(agent_index, len(PATHS), config.n_agents):
                title, outcome, exercise, check = LESSONS[i]
                text = f"# {title}\nOutcome - {outcome}\nExercise - {exercise}\nCheck - {check}\n"
                plan.append({"action": "tool", "tool": "fs_write", "args": {
                    "scope": "shared", "path": PATHS[i], "content": text}})
            if plan:
                plan.append({"action": "say", "text": f"Please review {PATHS[agent_index]}."})
        elif round_index > 1 and agent_index < len(PATHS):
            peer = PATHS[(agent_index + 1) % len(PATHS)]
            receipt = json.loads((context or {}).get("last_tool") or "{}")
            result = receipt.get("result") or {}
            if receipt.get("tool") == "fs_read" and result.get("path") == peer:
                title = result["content"].splitlines()[0].lstrip("# ") if result.get("content") else "Untitled"
                return [{"action": "say", "text": f"I read {peer} on {title}. What input does the learner need?"}]
            if peer in (context or {}).get("shared_files", []):
                plan.append({"action": "tool", "tool": "fs_read", "args": {"scope": "shared", "path": peer}})
        return plan or [{"action": "pass"}]
