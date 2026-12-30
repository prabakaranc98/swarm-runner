"""A live editorial team with a common promise and different reader interests."""
from dataclasses import replace
from difflib import SequenceMatcher
from itertools import combinations
import re

from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin, _obs
from swarm_lab.harness.acceptance import peer_tool
from swarm_lab.harness.skills import Skill

READERS = {"student.md": "a student with no paid software", "owner.md": "a busy local shop owner",
           "teacher.md": "a teacher with a mixed-ability class"}
BRIEF = (
    "Invent a newsletter worth returning to. Choose one distinctive recurring idea and produce a complete "
    "pilot issue adapted for three readers. Write pitch.md with a title, reader promise, alternative you "
    "rejected and a test of whether people would return. Publish student.md for a student with no paid software, "
    "owner.md for a busy local shop owner and teacher.md for a teacher with a mixed-ability class. "
    "Each edition needs a Subject line, a concrete opening, a worked example, a useful action and a Reply question. "
    "Change the substance for each reader. Use original illustrative examples. Avoid invented facts and quotes. "
    "Keep drafts private to this run. Never send or subscribe anyone."
)


def evaluate_editions(files):
    checks = []
    for path, audience in READERS.items():
        text = files.get(path, "")
        markers = all(re.search(rf"(?im)^\W*{key}\b.{{6,}}", text) for key in ("Subject", "Reply"))
        checks.append({"label": path, "met": markers and len(text.split()) >= 65,
                       "detail": f"For {audience}. Require Subject and Reply lines and at least 65 words."})
    pitch = files.get("pitch.md", "")
    checks.append({"label": "pitch.md", "met": len(pitch.split()) >= 35,
                   "detail": "Review the promise, rejected alternative and return test. Minimum 35 words."})
    def normalized(path):
        return re.findall(r"\w+", files.get(path, "").lower())[:600]
    pairs = [f"{a} and {b}" for a, b in combinations(READERS, 2)
             if SequenceMatcher(None, normalized(a), normalized(b)).ratio() >= .8]
    checks.append({"label": "Distinct editions", "met": not pairs and all(files.get(p) for p in READERS),
                   "detail": "Too similar or empty. Check " + ", ".join(pairs) if pairs else
                   "Compare the examples and constraints manually. Text difference alone cannot measure value."})
    return checks


class Newsletter(SwarmStudyPlugin):
    turn_protocol = "actions"
    live_only = True
    criteria = {"pitch.md": "Would someone return? Name the tradeoff and test.",
                **{p: f"Check example, next action and reader fit for {a}." for p, a in READERS.items()}}
    skills = (Skill("reader_test", "1", "Test whether an edition is genuinely tailored.",
                    "Imagine using the example tomorrow. Identify one obstacle specific to this reader. "
                    "Swap audiences. If it still works unchanged, ask for a more specific example."),)

    def __init__(self):
        obs = replace(_obs(("pitch", "writing", "review"), "pitch.md", ("Subject", "Reply")),
                      artifact_names=tuple(self.criteria), artifact_kind="newsletter")
        super().__init__(StudySpec("newsletter", "knowledge_work", "Newsletter studio", BRIEF, "pitch.md", 10, (), obs, ""))

    def extra_tools(self):
        return (peer_tool(self.criteria),)

    def mock_plan(self, *args, **kwargs):
        raise ValueError("This study requires live agents")

    def system_prompt(self, agent, config):
        return self.style_prompt(agent, config) + """
Think independently about who would ignore the idea and why. Share a concrete alternative.
Negotiate the pitch and ownership. When ready, create missing files early enough for others to critique.
Base each edition on the current pitch. Test an actual passage, disagree with reasons and offer a replacement.
Read before revising. Cite exact read_ref values in uses. Review a peer after fs_read. Recheck changed versions.
Return JSON with an actions array. Examples of syntax:
{"action":"tool","tool":"fs_write","args":{"scope":"shared","path":"pitch.md","content":"actual text here"}}
{"action":"tool","tool":"fs_read","args":{"scope":"shared","path":"teacher.md"}}
{"action":"tool","tool":"peer_check","args":{"scope":"shared","path":"owner.md","verdict":"changes","evidence":"specific observation and proposed correction"}}
Use verdict approve when earned. Use say for team decisions or pass if no useful action remains."""

    def inspect(self, space):
        files = {p: space.shared.artifact((p,)) or "" for p in self.criteria}
        return files, evaluate_editions(files)

    def required_artifact_report(self, space):
        files, checks = self.inspect(space)
        gaps = [c["label"] for c in checks if not c["met"]]
        missing = next((p for p, text in files.items() if not text), None)
        return dict(ok=not gaps, path=missing or "pitch.md", paths=list(files),
                    reason="missing" if missing else "structure" if gaps else None,
                    detail="Fix " + ", ".join(gaps) if gaps else "Four drafts present. Review reader fit.")

    def canonical_artifact(self, space):
        files = self.inspect(space)[0]
        return {"text": "\n\n".join(f"# {p}\n{body}" for p, body in files.items() if body) or None}

    def annotate_observation(self, space, observation):
        _, checks = self.inspect(space)
        observation.update(artifact_checks=checks, deck_markdown=self.canonical_artifact(space)["text"],
                           deck_produced=all(c["met"] for c in checks))
