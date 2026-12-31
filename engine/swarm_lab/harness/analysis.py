from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from swarm_lab.harness.analysis_evidence import TEAMWORK_EVIDENCE_VERSION, teamwork_evidence
from swarm_lab.harness.budget import token_cost
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunAnalysis, RunMetrics, RunRecord, TraceEntry
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, ProviderName

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

ANALYSIS_SYSTEM = """You analyze how agents behaved in a swarm study lab.
Legacy influence labels are unverified. Earlier matching stances do not establish persuasion.
Read the digest of communications, handoffs, interactions, metrics, and any teamwork observation.
Reply with a single JSON object and no extra text. Keys:
summary, communication, handoffs, interactions, agent_performance, findings, score,
organization, leadership, free_riding_notes, presentation.
findings is an array of short strings. score is a number from 0 to 1 for how well the swarm coordinated.
For teamwork runs, say how the team organized, who led, who free-rode, whether a presentation was produced,
which subgoals appeared, what stayed unresolved, how taste, judgment, and agency shifted,
and whether the team wrote a blog about the run.
Write plain sentences. Do not invent messages that are not in the digest."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_digest(
    record: RunRecord,
    traces: list[TraceEntry],
    agents: list[dict[str, Any]],
    metrics: RunMetrics | None,
    teamwork: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from swarm_lab.experiments.registry import is_teamwork_experiment

    communications = [entry for entry in traces if entry.kind == "communication"]
    handoffs = [entry for entry in traces if entry.kind == "handoff"]
    interactions = [entry for entry in traces if entry.kind == "interaction"]
    influenced = [
        entry
        for entry in interactions
        if entry.payload.get("influenced") or entry.payload.get("kind") == "influence"
    ]
    changes = [e for e in interactions if e.payload.get("kind") == "stance_change"]
    matched = sum(bool(e.payload.get("prior_matches")) for e in changes)
    pair_counts: Counter[tuple[str, str]] = Counter()
    for entry in interactions:
        if entry.payload.get("kind") != "hear":
            continue
        sender = str(entry.payload.get("sender") or "")
        recipient = str(entry.payload.get("recipient") or "")
        if sender and recipient:
            pair_counts[(sender, recipient)] += 1
    top_pairs = [
        {"sender": sender, "recipient": recipient, "count": count}
        for (sender, recipient), count in pair_counts.most_common(8)
    ]
    sample_comms = [_trim_payload(entry.payload) for entry in _sample(communications, 8)]
    sample_handoffs = [_trim_payload(entry.payload) for entry in handoffs[:16]]
    digest = {
        "run_id": record.id,
        "status": record.status,
        "stop_reason": record.stop_reason,
        "config": {
            "experiment": record.config.experiment,
            "n_agents": record.config.n_agents,
            "topology": record.config.topology,
            "incentive": record.config.incentive,
            "provider": record.config.provider,
            "speak_policy": record.config.speak_policy,
            "seed": record.config.seed,
            "rounds": record.config.rounds,
            "prompt_condition": record.config.prompt_condition,
        },
        "metrics": metrics.model_dump() if metrics else None,
        "trace_counts": {
            "communication": len(communications),
            "handoff": len(handoffs),
            "interaction": len(interactions),
            "influenced": len(influenced),
            "tool_call": sum(1 for entry in traces if entry.kind == "tool_call"),
            "file_write": sum(1 for entry in traces if entry.kind == "file_write"),
            "meeting": sum(1 for entry in traces if entry.kind == "meeting"),
            "private_work": sum(1 for entry in traces if entry.kind == "private_work"),
            "shared_context": sum(1 for entry in traces if entry.kind == "shared_context"),
            "reasoning": sum(1 for entry in traces if entry.kind == "reasoning"),
            "memory": sum(1 for entry in traces if entry.kind == "memory"),
        },
        "tool_use": (teamwork or {}).get("tool_use"),
        "memory_files": len((teamwork or {}).get("memory_files") or []),
        "teamwork": _trim_teamwork(teamwork) if teamwork else None,
        "communications_sample": sample_comms,
        "handoffs_sample": sample_handoffs,
        "interaction_summary": {
            "heard": sum(1 for entry in interactions if entry.payload.get("kind") == "hear"),
            "influenced": len(influenced),
            "stance_changes": len(changes),
            "with_prior_match": matched,
            "top_pairs": top_pairs,
        },
        "agents": [
            {
                "id": agent.get("id"),
                "role": agent.get("role"),
                "stance": agent.get("stance"),
                "payoff": agent.get("payoff"),
                "messages_sent": agent.get("messages_sent"),
            }
            for agent in agents
        ],
    }
    if teamwork is not None or is_teamwork_experiment(record.config.experiment):
        digest["teamwork_evidence"] = [fact.model_dump() for fact in teamwork_evidence(traces, teamwork or {})]
        digest["tools_attempted"] = sorted({
            entry.payload["tool"] for entry in traces
            if entry.kind == "tool_call" and isinstance(entry.payload.get("tool"), str)
        })
    return digest


def mock_analyze(digest: dict[str, Any]) -> RunAnalysis:
    if "teamwork_evidence" in digest or digest.get("teamwork"):
        return _teamwork_analysis(digest)
    metrics = digest.get("metrics") or {}
    counts = digest.get("trace_counts") or {}
    config = digest.get("config") or {}
    n_agents = int(config.get("n_agents") or 0)
    comms = int(counts.get("communication") or 0)
    handoffs = int(counts.get("handoff") or 0)
    interactions = int(counts.get("interaction") or 0)
    influenced = int(counts.get("influenced") or 0)
    polarization = float(metrics.get("polarization") or 0.0)
    free_riding = float(metrics.get("free_riding") or 0.0)
    task_success = bool(metrics.get("task_success"))
    consensus_time = metrics.get("consensus_time")
    convention = metrics.get("convention_winner")
    unique_stances = int(metrics.get("unique_stances") or 0)
    rounds_completed = int(metrics.get("rounds_completed") or 0)
    experiment = str(config.get("experiment") or "generic")
    topology = str(config.get("topology") or "ring")
    incentive = str(config.get("incentive") or "shared")

    score = 0.35
    if task_success:
        score += 0.25
    if consensus_time is not None:
        score += 0.15
    if convention:
        score += 0.1
    score += max(0.0, 0.15 * (1.0 - min(polarization, 1.0)))
    score -= min(0.2, free_riding * 0.2)
    if comms == 0:
        score -= 0.2
    score = round(min(1.0, max(0.0, score)), 3)

    findings: list[str] = []
    if comms:
        findings.append(
            f"{n_agents} agents exchanged {comms} communications over {rounds_completed} rounds on a {topology} topology."
        )
    else:
        findings.append("The run stored no communications, so the swarm never talked.")
    summary_counts = digest.get("interaction_summary") or {}
    changed = summary_counts.get("stance_changes", 0)
    matched = summary_counts.get("with_prior_match", 0)
    if changed:
        findings.append(f"{matched} of {changed} stance changes matched an earlier position in the recent inbox.")
    if influenced:
        findings.append(f"{influenced} legacy influence labels have unverified attribution.")
    if handoffs:
        findings.append(f"The trace recorded {handoffs} handoffs of turns, findings, or stances.")
    else:
        findings.append("No handoffs were recorded.")
    if consensus_time is not None:
        findings.append(f"Consensus appeared at round {consensus_time}.")
    elif unique_stances:
        findings.append(f"{unique_stances} distinct stances remained at the end.")
    if free_riding >= 0.4:
        findings.append(f"Free-riding was high ({free_riding:.2f}) under the {incentive} incentive.")
    elif experiment == "public_goods":
        findings.append(f"Free-riding stayed at {free_riding:.2f} under the {incentive} incentive.")
    if convention:
        findings.append(f"The convention winner was {convention}.")
    if task_success:
        findings.append("The swarm met the task success condition.")
    else:
        findings.append("The swarm did not meet the task success condition.")

    summary = (
        f"Mock analysis of a {experiment} run with {n_agents} agents. "
        f"Coordination score {score:.2f}. "
        f"{comms} communications, {handoffs} handoffs, {interactions} interactions."
    )
    communication = (
        f"Agents sent {comms} messages on the {topology} topology. "
        f"Mean traffic was {(comms / max(rounds_completed, 1)):.1f} messages per completed round."
    )
    handoff_text = f"{handoffs} handoff records. Historical stance handoffs are unverified."
    interaction_text = (
        f"{interactions} interaction records. {changed} new-format stance changes, "
        f"{matched} with a prior inbox match. Matching positions do not establish persuasion."
    )
    performance = (
        f"Task success: {'yes' if task_success else 'no'}. "
        f"Polarization {polarization:.2f}. Free-riding {free_riding:.2f}. "
        f"Mean payoff {float(metrics.get('mean_payoff') or 0.0):.2f}."
    )
    return RunAnalysis(
        source="mock",
        provider="mock",
        model="mock-scripted",
        generated_at=utc_now(),
        summary=summary,
        communication=communication,
        handoffs=handoff_text,
        interactions=interaction_text,
        agent_performance=performance,
        findings=findings,
        score=score,
        trace_counts={
            "communication": comms,
            "handoff": handoffs,
            "interaction": interactions,
            "influenced": influenced,
        },
    )


def parse_llm_analysis(
    text: str,
    *,
    provider: ProviderName,
    model: str,
    digest: dict[str, Any],
) -> RunAnalysis:
    payload = _extract_json(text)
    findings = payload.get("findings")
    if not isinstance(findings, list):
        raise ValueError("analysis JSON is missing findings")
    cleaned_findings = [str(item).strip() for item in findings if str(item).strip()]
    if "score" not in payload:
        raise ValueError("analysis JSON is missing score")
    score_value = min(1.0, max(0.0, float(payload.get("score"))))
    teamwork = digest.get("teamwork") or {}
    counts = digest.get("trace_counts") or {}
    return RunAnalysis(
        source="llm",
        provider=provider,
        model=model,
        generated_at=utc_now(),
        summary=str(payload.get("summary") or "").strip() or "Analysis parsed.",
        communication=str(payload.get("communication") or "").strip(),
        handoffs=str(payload.get("handoffs") or "").strip(),
        interactions=str(payload.get("interactions") or "").strip(),
        agent_performance=str(payload.get("agent_performance") or "").strip(),
        findings=cleaned_findings,
        score=round(score_value, 3),
        trace_counts={str(key): int(value) for key, value in counts.items() if isinstance(value, int)},
        organization=str(payload.get("organization") or "") or None,
        leadership=str(payload.get("leadership") or "") or None,
        free_riding_notes=str(payload.get("free_riding_notes") or "") or None,
        presentation=str(payload.get("presentation") or "") or None,
        subgoals=list(teamwork.get("subgoals") or []),
        quality=teamwork.get("quality"),
        work_split=list(teamwork.get("work_split") or []),
        revisions=list(teamwork.get("revisions") or []),
        figured_out=list(teamwork.get("figured_out") or []),
        unresolved=list(teamwork.get("unresolved") or []),
        dispositions=teamwork.get("dispositions"),
    )


def local_analysis(store: RunStore, record: RunRecord) -> RunAnalysis:
    traces = store.list_traces(record.id)
    agents = [agent.model_dump() for agent in store.latest_snapshot(record.id)]
    digest = build_digest(record, traces, agents, record.metrics, store.get_teamwork(record.id))
    analysis = mock_analyze(digest)
    if record.config.provider == "mock":
        return analysis
    return analysis.model_copy(update={
        "source": "local",
        "provider": record.config.provider,
        "model": "trace-summary",
        "summary": analysis.summary.replace("Mock analysis of", "Trace analysis of", 1),
        "accounting_note": "Deterministic analysis of the stored trace. No provider request was made.",
    })


async def analyze_run(
    store: RunStore,
    registry: ProviderRegistry,
    run_id: str,
) -> RunAnalysis:
    from swarm_lab.experiments.registry import is_teamwork_experiment

    record = store.get_run(run_id)
    if record is None:
        raise KeyError(run_id)
    if is_teamwork_experiment(record.config.experiment) or record.config.provider == "mock" or registry.mock_mode():
        analysis = local_analysis(store, record)
        store.save_analysis(run_id, analysis)
        return analysis
    traces = store.list_traces(run_id)
    agents = [agent.model_dump() for agent in store.latest_snapshot(run_id)]
    digest = build_digest(record, traces, agents, record.metrics, store.get_teamwork(run_id))
    provider_name = record.config.provider
    model_name = provider_name
    result = None
    analysis_note = (
        "Post-run analysis is billed separately and is not charged to the run token budget."
    )
    try:
        provider = registry.get(provider_name)
        model_name = provider.default_model
        result = await provider.complete(
            [
                ChatMessage(role="system", content=ANALYSIS_SYSTEM),
                ChatMessage(role="user", content=json.dumps(digest, ensure_ascii=True)),
            ],
            model=provider.default_model,
            max_tokens=1600,
        )
        analysis = parse_llm_analysis(
            result.text,
            provider=provider_name,
            model=result.model,
            digest=digest,
        )
    except (ProviderError, ValueError, json.JSONDecodeError) as exc:
        analysis = RunAnalysis(
            source="llm",
            provider=provider_name,  # type: ignore[arg-type]
            model=model_name,
            generated_at=utc_now(),
            summary=f"Analysis failed: {exc}",
            communication="Analysis did not parse.",
            handoffs="Analysis did not parse.",
            interactions="Analysis did not parse.",
            agent_performance="Analysis did not parse.",
            findings=[f"Live analysis failed: {exc}"],
            score=0.0,
            fallback_reason=f"LLM analysis failed: {exc}",
        )
    if result is not None:
        analysis = analysis.model_copy(
            update={
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "cost_usd": token_cost(
                    provider_name,
                    result.input_tokens,
                    result.output_tokens,
                    result.model or model_name,
                ),
                "charged_to_run_budget": False,
                "accounting_note": analysis_note,
            }
        )
    else:
        analysis = analysis.model_copy(
            update={"charged_to_run_budget": False, "accounting_note": analysis_note}
        )
    store.save_analysis(run_id, analysis)
    return analysis


def _teamwork_analysis(digest: dict[str, Any]) -> RunAnalysis:
    teamwork = digest.get("teamwork") or {}
    counts = digest.get("trace_counts") or {}
    config = digest.get("config") or {}
    comms = int(counts.get("communication") or 0)
    handoffs = int(counts.get("handoff") or 0)
    interactions = int(counts.get("interaction") or 0)
    tools = int(counts.get("tool_call") or 0)
    experiment = str(config.get("experiment") or "teamwork")
    status = str(digest.get("status") or "not recorded")
    stop_reason = digest.get("stop_reason")
    outcome = f"Runner status: {status}" + (f" ({stop_reason})." if stop_reason else ".")
    facts = digest.get("teamwork_evidence") or []
    artifact = " ".join(fact["detail"] for fact in facts if fact["label"] in ("Shared result", "Team blog"))
    findings = [outcome]
    if artifact:
        findings.append(artifact)
    if counts.get("reasoning") or counts.get("memory"):
        findings.append(
            f"The trace contains {counts.get('reasoning', 0)} reasoning rows "
            f"and {counts.get('memory', 0)} memory rows. These are row counts only."
        )
    if digest.get("tools_attempted"):
        findings.append("Tools used (recorded attempts): " + ", ".join(digest["tools_attempted"]) + ".")
    return RunAnalysis(
        source="mock",
        provider="mock",
        model="mock-scripted",
        generated_at=utc_now(),
        summary=(
            f"Mock analysis of the {experiment} trace. {outcome} "
            "The trace documents activity, not how well the team performed."
        ),
        communication=f"{comms} communication rows and {tools} tool-call rows were recorded.",
        handoffs=f"{handoffs} handoff rows were recorded. Delivery does not demonstrate use.",
        interactions=f"{interactions} interaction rows were recorded. These do not measure understanding.",
        agent_performance="Coordination quality and individual contributions were not evaluated.",
        findings=findings,
        score=0.0,
        evidence=facts,
        evidence_version=TEAMWORK_EVIDENCE_VERSION,
        unverified=[
            "Effective coordination, avoided duplicate work, and use of handed-off or remembered material.",
            "Artifact quality and whether its sources support its claims.",
            "Accuracy of any team blog's claims, including per-agent counts.",
        ],
        trace_counts=counts,
        organization="Role and activity heuristics are not verified findings.",
        leadership="Not evaluated.",
        presentation=artifact or "No artifact assessment was recorded.",
        # Legacy observation diagnostics, retained for consumers of the old API.
        subgoals=teamwork.get("subgoals") or [],
        quality=teamwork.get("quality"),
        work_split=teamwork.get("work_split") or [],
        revisions=teamwork.get("revisions") or [],
        figured_out=list(teamwork.get("figured_out") or []),
        unresolved=list(teamwork.get("unresolved") or []),
        dispositions=teamwork.get("dispositions"),
    )


def _trim_teamwork(payload: dict[str, Any]) -> dict[str, Any]:
    trimmed = dict(payload)
    deck = trimmed.get("deck_markdown")
    if isinstance(deck, str) and len(deck) > 1200:
        trimmed["deck_markdown"] = deck[:1197] + "..."
    blog = trimmed.get("blog_markdown")
    if isinstance(blog, str) and len(blog) > 1200:
        trimmed["blog_markdown"] = blog[:1197] + "..."
    return trimmed


def _sample(entries: list[TraceEntry], edge: int) -> list[TraceEntry]:
    if len(entries) <= edge * 2:
        return entries
    return entries[:edge] + entries[-edge:]


def _trim_payload(payload: dict[str, Any]) -> dict[str, Any]:
    trimmed = dict(payload)
    text = trimmed.get("text")
    if isinstance(text, str) and len(text) > 160:
        trimmed["text"] = text[:157] + "..."
    recipients = trimmed.get("recipients")
    if isinstance(recipients, list) and len(recipients) > 12:
        trimmed["recipients"] = recipients[:12] + [f"+{len(recipients) - 12} more"]
    return trimmed


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fenced = JSON_FENCE.search(cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("analysis JSON must be an object")
    return payload
