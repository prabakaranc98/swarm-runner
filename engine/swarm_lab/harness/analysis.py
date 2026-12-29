from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunAnalysis, RunMetrics, RunRecord, TraceEntry
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, ProviderName

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

ANALYSIS_SYSTEM = """You analyze how agents behaved in a swarm study lab.
Read the digest of communications, handoffs, interactions, and metrics.
Reply with a single JSON object and no extra text. Keys:
summary, communication, handoffs, interactions, agent_performance, findings, score.
findings is an array of short strings. score is a number from 0 to 1 for how well the swarm coordinated.
Write plain sentences. Do not invent messages that are not in the digest."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_digest(
    record: RunRecord,
    traces: list[TraceEntry],
    agents: list[dict[str, Any]],
    metrics: RunMetrics | None,
) -> dict[str, Any]:
    communications = [entry for entry in traces if entry.kind == "communication"]
    handoffs = [entry for entry in traces if entry.kind == "handoff"]
    interactions = [entry for entry in traces if entry.kind == "interaction"]
    influenced = [
        entry
        for entry in interactions
        if entry.payload.get("influenced") or entry.payload.get("kind") == "influence"
    ]
    pair_counts: Counter[tuple[str, str]] = Counter()
    for entry in interactions:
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
    return {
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
        },
        "metrics": metrics.model_dump() if metrics else None,
        "trace_counts": {
            "communication": len(communications),
            "handoff": len(handoffs),
            "interaction": len(interactions),
            "influenced": len(influenced),
        },
        "communications_sample": sample_comms,
        "handoffs_sample": sample_handoffs,
        "interaction_summary": {
            "heard": sum(1 for entry in interactions if entry.payload.get("kind") == "hear"),
            "influenced": len(influenced),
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


def mock_analyze(digest: dict[str, Any]) -> RunAnalysis:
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
    if influenced:
        findings.append(
            f"{influenced} interactions changed a listener's stance after hearing another agent."
        )
    else:
        findings.append("No listener adopted a heard stance, so talk did not move opinions.")
    if handoffs:
        findings.append(f"The trace recorded {handoffs} handoffs of turns, findings, or stances.")
    else:
        findings.append("No handoffs were recorded; agents kept their own stance or spoke in parallel.")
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

    influence_rate = (influenced / interactions) if interactions else 0.0
    summary = (
        f"Mock analysis of a {experiment} run with {n_agents} agents. "
        f"Coordination score {score:.2f}. "
        f"{comms} communications, {handoffs} handoffs, {interactions} interactions."
    )
    communication = (
        f"Agents sent {comms} messages on the {topology} topology. "
        f"Mean traffic was {(comms / max(rounds_completed, 1)):.1f} messages per completed round."
    )
    handoff_text = (
        f"{handoffs} handoffs were stored. "
        "Turn handoffs appear under round-robin speaking; stance handoffs appear when an agent adopts a heard name or opinion; "
        "SHARE messages count as finding handoffs."
    )
    interaction_text = (
        f"{interactions} hear-or-influence interactions were stored. "
        f"{influenced} of them changed a stance ({influence_rate:.0%} of interactions)."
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
    fallback = mock_analyze(digest)
    findings = payload.get("findings")
    if not isinstance(findings, list):
        findings = fallback.findings
    cleaned_findings = [str(item).strip() for item in findings if str(item).strip()]
    score = payload.get("score", fallback.score)
    try:
        score_value = float(score)
    except (TypeError, ValueError):
        score_value = fallback.score
    score_value = min(1.0, max(0.0, score_value))
    return RunAnalysis(
        source="llm",
        provider=provider,
        model=model,
        generated_at=utc_now(),
        summary=str(payload.get("summary") or fallback.summary).strip(),
        communication=str(payload.get("communication") or fallback.communication).strip(),
        handoffs=str(payload.get("handoffs") or fallback.handoffs).strip(),
        interactions=str(payload.get("interactions") or fallback.interactions).strip(),
        agent_performance=str(payload.get("agent_performance") or fallback.agent_performance).strip(),
        findings=cleaned_findings or fallback.findings,
        score=round(score_value, 3),
        trace_counts=fallback.trace_counts,
    )


async def analyze_run(
    store: RunStore,
    registry: ProviderRegistry,
    run_id: str,
) -> RunAnalysis:
    record = store.get_run(run_id)
    if record is None:
        raise KeyError(run_id)
    traces = store.list_traces(run_id)
    agents = [agent.model_dump() for agent in store.latest_snapshot(run_id)]
    digest = build_digest(record, traces, agents, record.metrics)
    if registry.mock_mode():
        analysis = mock_analyze(digest)
        store.save_analysis(run_id, analysis)
        return analysis

    provider_name = registry.default_provider()
    try:
        provider = registry.get(provider_name)
        result = await provider.complete(
            [
                ChatMessage(role="system", content=ANALYSIS_SYSTEM),
                ChatMessage(role="user", content=json.dumps(digest, ensure_ascii=True)),
            ],
            model=provider.default_model,
            max_tokens=700,
        )
        analysis = parse_llm_analysis(
            result.text,
            provider=provider_name,
            model=result.model,
            digest=digest,
        )
    except (ProviderError, ValueError, json.JSONDecodeError) as exc:
        analysis = mock_analyze(digest)
        analysis.fallback_reason = f"LLM analysis failed: {exc}"
        analysis.summary = f"{analysis.summary} Fell back to mock analysis."
    store.save_analysis(run_id, analysis)
    return analysis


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
