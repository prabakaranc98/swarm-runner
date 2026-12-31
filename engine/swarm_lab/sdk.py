"""Public local Python entry points. Preview is offline. Only run() starts a paid study."""
import asyncio
from contextlib import closing
from dataclasses import dataclass
import math
import sqlite3
from pathlib import Path
from typing import Callable

from swarm_lab.config import get_settings
from swarm_lab.experiments.plugin import ObservationSpec
from swarm_lab.experiments.registry import get_teamwork_plugin, is_teamwork_experiment, register_study
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin
from swarm_lab.harness.budget import estimate_cost
from swarm_lab.harness.evidence import EvidenceSnapshot, TrialProjection, TrialRule
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.outputs import collect_outputs
from swarm_lab.harness.types import RunRecord
from swarm_lab.providers import ProviderRegistry

__all__ = ["EvidenceSnapshot", "Result", "ToolSpec", "audit_messages", "audit_teamwork", "carry_forward", "preview", "register_document", "register_study", "run"]


@dataclass(frozen=True)
class Result:
    record: RunRecord
    files: dict[str, str]
    observation: dict


def register_document(
    study_id: str, *, goal: str, output: str, check: Callable[[str], str | None] | None = None,
    tools: tuple[ToolSpec, ...] = (), name: str | None = None, evidence_tool: str | None = None,
    trial_projection: TrialProjection | None = None,
    require_task_receipt: bool = False,
    stop_when_valid: bool = False, version: str = "1", writer_tools: tuple[str, ...] = ("fs_write",),
) -> str:
    """Register trusted Python code once per process. A check returns None or actionable feedback.

    require_task_receipt additionally requires a completed task linked by the author
    to the current shared write. Later revisions need their own receipt.
    trial_projection explicitly declassifies (parameters, metrics) from a successful
    private evidence_tool result. Return only public JSON fields. Bump version when
    the projection, grading or tool contract changes. Visibility is off by default.
    """
    from swarm_lab.harness.outputs import _safe_name
    if not goal.strip() or not _safe_name(output) or output != output.strip():
        raise ValueError("Specify a goal and a visible relative output path")
    if not isinstance(require_task_receipt, bool):
        raise ValueError("require_task_receipt must be a boolean")
    if not isinstance(stop_when_valid, bool) or (stop_when_valid and not callable(check)):
        raise ValueError("stop_when_valid requires a document check")
    if not version.strip() or (check is not None and not callable(check)):
        raise ValueError("Specify a version and a callable check")
    if evidence_tool is not None and not any(t.name == evidence_tool and t.effect == "local_read"
                                              and t.scope == "private" for t in tools):
        raise ValueError("evidence_tool must name a private local_read tool in this study")

    if trial_projection is not None and (not evidence_tool or not callable(trial_projection)):
        raise ValueError("trial_projection requires a callable and a declared evidence_tool")
    projection = TrialRule(evidence_tool, trial_projection) if evidence_tool and trial_projection is not None else None
    producers = tuple(dict.fromkeys(writer_tools))
    allowed = {"fs_write"} | {t.name for t in tools if t.scope in {"shared", "either"}
                              and t.effect in {"workspace", "opaque"}}
    if not producers or set(producers) - allowed:
        raise ValueError("Declare writer_tools using fs_write or registered shared output tools")

    class Document(SwarmStudyPlugin):
        live_only = True
        turn_protocol = "actions"
        stop_on_valid_artifact = stop_when_valid
        required_writer_tools = producers
        trial_rule = projection
        document_contract = (version, goal, output, evidence_tool, stop_when_valid, check is not None, producers)
        requires_task_receipt = require_task_receipt
        if require_task_receipt:
            document_contract += ("current_task_receipt",)
        if projection:
            document_contract += ("trial_projection",)

        def extra_tools(self):
            return tools

        def system_prompt(self, agent, config):
            grants = (config.tool_permissions or {}).get(agent.id)
            enabled = {"fs_write"} | {spec.name for spec in tools if spec.default_enabled}
            allowed = enabled if grants is None else set(grants)
            writers = [name for name in producers if name in allowed]
            instruction = ("Use a granted writer (" + ", ".join(writers) + ") in shared scope. "
                           "Read any existing version before editing." if writers else
                           "Send specific evidence to a writer. You have no publication tool.")
            if require_task_receipt:
                instruction += (" The publisher must claim a task and complete it against the final shared version. "
                                "After a revision the publisher needs a new completion receipt.")
            return self.style_prompt(agent, config) + (
                f"\nThe team must publish shared {output}. {instruction} Avoid repeating identical checks."
            )

        def pending_deliverable(self, report):
            from swarm_lab.harness.agent_turn import Contribution
            if report.get("needs_task"):
                return None
            if report["state"] != "present":
                return Contribution(output, evidence_tool or "",
                                    f"Reconcile document fields with the conclusion. If supported, use a granted writer ({', '.join(producers)}) "
                                    "in shared scope now and verify the saved version.",
                                    state="missing" if report["state"] == "missing" else "failing its check",
                                    recall_measurements=True)
            return None

        def required_artifact_report(self, space):
            try:
                text, version = space.shared.read_version(output)
            except (ValueError, OSError):
                text, version = "", {}
            if not text.strip() or not version.get("write_id"):
                return dict(ok=False, path=output, reason="missing", detail=f"Publish shared {output}.")
            problem = check(text) if check else None
            if problem is not None and (not isinstance(problem, str) or not problem.strip()):
                raise ValueError("The document check must return None or a nonempty issue")
            if problem is None and require_task_receipt:
                from swarm_lab.harness.work_board import has_completion
                row = space.shared.last_write(output)
                if (row.get("write_id") != version["write_id"]
                        or not has_completion(space, output, version["write_id"], row["agent_id"])):
                    return dict(ok=False, path=output, reason="task_receipt", needs_task=True,
                                detail=f"The current author {row.get('agent_id')} must complete a claimed task "
                                       f"linked to {output}. Preserve the current file if correct.")
            return dict(ok=problem is None, path=output, reason="structure" if problem else None,
                        detail=problem[:700] if problem else "Document checks passed.")

    label = name or study_id.replace("_", " ").title()
    spec = StudySpec(id=study_id, kind="document", name=label, common_goal=goal, artifact=output,
                     default_n_agents=3, voices=(), mock_artifact="",
                     observation=ObservationSpec(subgoals=(), subgoal_patterns={}, file_hints={},
                                                 artifact_names=(output,)))
    register_study(Document(spec), name=label, summary=goal, defaults={"purpose": "work", "rounds": 3, "mentor_enabled": False})
    return study_id


def _request(options):
    if unknown := options.keys() - StartRunRequest.model_fields.keys():
        raise ValueError(f"Unknown run options: {sorted(unknown)}")
    request = StartRunRequest.model_validate(options)
    if not request.experiment:
        raise ValueError("Specify an experiment")
    if request.provider not in ("mistral", "openai", "anthropic") or not (request.model or "").strip():
        raise ValueError("Specify a live provider and model")
    if not request.budget_usd or request.budget_usd <= 0 or not math.isfinite(request.budget_usd):
        raise ValueError("Specify a finite positive budget_usd")
    config = resolve_run_config(request)
    if config.budget_usd != request.budget_usd:
        raise ValueError("The study changed the requested budget")
    return request, config


def preview(**options) -> dict:
    """Validate and estimate without launching models, writing files or requiring credentials."""
    _, config = _request(options)
    from swarm_lab.harness.outputs import declared_outputs
    return {"config": config.model_dump(mode="json"),
            "outputs": declared_outputs(config.experiment, config.n_agents),
            "budget_usd": config.budget_usd,
            "notice": "Planning estimate only. Tool loops, context and retries can increase usage. "
                      "The run budget uses local estimates and is not a provider billing guarantee.",
            "estimate": estimate_cost(config, config.model).model_dump(mode="json")}


def carry_forward(*, directory: str | Path, run_id: str, path: str, recipients: list[str],
                  document_id: str = "prior_output") -> dict:
    """Export a pinned shared result to named readers of another study. No provider calls."""
    import json
    import re
    from swarm_lab.harness.campaign import shared_files
    from swarm_lab.harness.context_documents import ContextDocument

    if (not isinstance(recipients, list) or not recipients or not all(isinstance(a, str) and a for a in recipients)
            or not re.fullmatch("[a-f0-9]{32}", run_id)):
        raise ValueError("Specify a run ID and explicit recipients")
    base = Path(directory).resolve()
    root = base / "workspaces" / run_id
    if root.resolve() != root:
        raise ValueError("Invalid run workspace")
    with closing(sqlite3.connect((base / "runs.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("""SELECT metrics_json,payload_json FROM runs JOIN teamwork_artifacts ON id=run_id
                            WHERE id=? AND status='completed'""", (run_id,)).fetchone()
    if not row or json.loads(row[0] or "{}").get("task_success") is not True:
        raise ValueError("Choose a completed run that passed task checks")
    obs = json.loads(row[1])
    if "final_checks" in obs and not obs["final_checks"].get("approved"):
        raise ValueError("Final check did not approve this run")
    files = shared_files(root, [path])
    versions = obs.get("artifact_versions", [])
    if not files or not any(item["path"] == path and item.get("write_id") == files[0]["write_id"]
                            for item in versions):
        raise ValueError("Choose a current version of a declared shared output")
    file = files[0]
    body = json.dumps(dict(source_run=run_id, path=path, write_id=file["write_id"],
                           author=file["author"], text=file["text"]), ensure_ascii=False)
    if len(body) > 4000:
        raise ValueError("Carry forward a shorter artifact. No content was truncated.")
    return ContextDocument(id=document_id, title=("Prior evidence · " + path)[:100],
                           agents=recipients, content=body).model_dump()


def audit_messages(run_id: str, *, directory: str | Path | None = None) -> dict:
    """Replay local delivery, decision and revision evidence without loading the original plugin."""
    from swarm_lab.harness.communication_audit import communication_audit
    db = Path(directory) / "runs.sqlite" if directory is not None else Path(get_settings().swarm_db_path)
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("BEGIN")
        if not connection.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
            raise KeyError(run_id)
        routes = {}
        totals, agents = communication_audit(connection, run_id, routes=routes)
    return {"totals": totals, "agents": agents, "messages": routes}


def audit_teamwork(run_id: str, *, directory: str | Path | None = None, paths: list[str] | None = None) -> dict:
    """Audit recorded goal visibility, planning, evidence and output versions. No provider or plugin calls.

    Supply expected paths to expose missing outputs. By default inspect archived artifact versions only.
    """
    from swarm_lab.harness.team_audit import team_audit
    if paths is not None and (not isinstance(paths, list) or not all(isinstance(p, str) and p for p in paths)):
        raise ValueError("Use a list of nonempty output paths")
    db = Path(directory) / "runs.sqlite" if directory is not None else Path(get_settings().swarm_db_path)
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("BEGIN")
        return team_audit(connection, run_id, paths)


async def run(*, directory: str | Path | None = None, **options) -> Result:
    """Run a live study through the same scheduler and budget as the dashboard."""
    request, config = _request(options)
    db = Path(directory).resolve() / "runs.sqlite" if directory is not None else Path(get_settings().swarm_db_path)
    with closing(RunManager(db, ProviderRegistry())) as manager:
        started = await manager.start(request)
        try:
            record = await manager.wait(started.id)
        except asyncio.CancelledError:
            await manager.stop(started.id)
            await manager.wait(started.id)
            raise
        observation = manager.store.get_teamwork(record.id) or {}
        files = {}
        if is_teamwork_experiment(config.experiment):
            shared = collect_outputs(manager.workspace_root, record.id, get_teamwork_plugin(config.experiment), observation)
            files = {f["path"]: f["text"] for f in shared["files"] if "text" in f}
        return Result(record, files, observation)
