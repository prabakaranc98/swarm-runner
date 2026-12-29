from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from swarm_lab.harness.budget import token_cost
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunAnalysis, RunMetrics, RunRecord, TraceEntry
from swarm_lab.providers.base import ProviderError
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage, ProviderName

JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

ANALYSIS_SYSTEM = """You analyze how agents behaved in a swarm study lab.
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
    if digest.get("teamwork"):
        return _mock_teamwork_analyze(digest)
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
    record = store.get_run(run_id)
    if record is None:
        raise KeyError(run_id)
    if record.config.experiment == "capstone_roundup" or record.config.provider == "mock" or registry.mock_mode():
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


def _mock_teamwork_analyze(digest: dict[str, Any]) -> RunAnalysis:
    teamwork = digest.get("teamwork") or {}
    counts = digest.get("trace_counts") or {}
    config = digest.get("config") or {}
    metrics = digest.get("metrics") or {}
    n_agents = int(config.get("n_agents") or 0)
    comms = int(counts.get("communication") or 0)
    handoffs = int(counts.get("handoff") or 0)
    interactions = int(counts.get("interaction") or 0)
    tools = int(counts.get("tool_call") or 0)
    files = int(counts.get("file_write") or 0)
    reasoning = int(counts.get("reasoning") or 0)
    memory = int(counts.get("memory") or 0)
    tool_use = teamwork.get("tool_use") or digest.get("tool_use") or {}
    quality = teamwork.get("quality") or {}
    work_split = teamwork.get("work_split") or []
    subgoals = teamwork.get("subgoals") or []
    leaders = teamwork.get("leaders") or []
    free_riders = teamwork.get("free_riders") or []
    deck_produced = bool(teamwork.get("deck_produced"))
    condition = str(config.get("prompt_condition") or teamwork.get("prompt_condition") or "implicit")
    experiment = str(config.get("experiment") or "teamwork")
    appeared = [item for item in subgoals if not item.get("missing")]
    quality_score = float(quality.get("score") or 0.0)
    coordination = teamwork.get("coordination") or {}
    coordination_score = float(coordination.get("score") or 0.0)
    score = 0.15 + 0.25 * quality_score + 0.5 * coordination_score
    if deck_produced:
        score += 0.1
    if appeared:
        score += min(0.1, 0.02 * len(appeared))
    if free_riders:
        score -= min(0.15, 0.04 * len(free_riders))
    if int(coordination.get("duplicate_writes") or 0):
        score -= min(0.2, 0.02 * int(coordination.get("duplicate_writes") or 0))
    score = round(min(1.0, max(0.0, score)), 3)

    role_bits = [
        f"{row.get('agent_id')} acted as {row.get('inferred_role')}"
        for row in work_split
        if row.get("inferred_role") and row.get("inferred_role") != "idle"
    ]
    organization = (
        f"The {condition} condition left roles unassigned. "
        + ("Observed work: " + "; ".join(role_bits[:8]) + "." if role_bits else "Little specialized work appeared.")
    )
    leadership = (
        f"Lead activity concentrated on {', '.join(leaders)}."
        if leaders
        else "No agent clearly led the team."
    )
    free_riding_notes = (
        f"Low-activity agents: {', '.join(free_riders)}."
        if free_riders
        else "No clear free-rider stood out from the activity scores."
    )
    presentation = (
        f"A presentation was produced. {quality.get('notes') or ''}".strip()
        if deck_produced
        else "No presentation was produced."
    )
    blog_produced = bool(teamwork.get("blog_produced"))
    blog_quality = teamwork.get("blog_quality") or {}
    blog_note = (
        f"The team wrote a blog. {blog_quality.get('notes') or ''}".strip()
        if blog_produced
        else "No team blog was stored."
        if teamwork.get("follow_up")
        else ""
    )
    dispositions = teamwork.get("dispositions") or {}
    findings = [
        f"{n_agents} agents ran the {experiment} teamwork study under the {condition} prompt.",
        f"Trace stored {comms} messages, {tools} tool calls, {files} file writes, {reasoning} reasoning rows, and {memory} memory summaries.",
        leadership,
        free_riding_notes,
        presentation,
    ]
    if blog_note:
        findings.append(blog_note)
    mentor_rounds = teamwork.get("mentor_rounds") or []
    if mentor_rounds:
        findings.append(
            f"An outside mentor gave {len(mentor_rounds)} critiques. "
            f"After the last critique, responders were {', '.join(mentor_rounds[-1].get('responders') or []) or 'none'}."
        )
    if dispositions.get("summary"):
        findings.append(str(dispositions["summary"]))
    model_follow = teamwork.get("model_follow") or {}
    if model_follow.get("notes"):
        findings.append(str(model_follow["notes"]))
    if teamwork.get("model_note"):
        findings.append(str(teamwork["model_note"]))
    if tool_use.get("used") or tool_use.get("unused"):
        findings.append(
            "Tools used: "
            + (", ".join(tool_use.get("used") or []) or "none")
            + ". Unused primitives: "
            + (", ".join(tool_use.get("unused") or []) or "none")
            + "."
        )
    if digest.get("memory_files"):
        findings.append(f"{digest.get('memory_files')} agents kept a markdown memory file.")
    for item in appeared:
        findings.append(
            f"Subgoal {item.get('subgoal')} first appeared in round {item.get('first_round')} via {item.get('started_by')}."
        )
    for item in teamwork.get("unresolved") or []:
        findings.append(str(item))

    return RunAnalysis(
        source="mock",
        provider="mock",
        model="mock-scripted",
        generated_at=utc_now(),
        summary=(
            f"Mock analysis of a {experiment} run with {n_agents} agents "
            f"({condition} prompts). Coordination score {score:.2f}. "
            f"{'A deck was produced.' if deck_produced else 'No deck was produced.'} "
            f"{'A blog was produced.' if blog_produced else ''} "
            f"{dispositions.get('summary') or ''}"
        ).strip(),
        communication=(
            f"Agents exchanged {comms} messages and made {tools} tool calls "
            f"in a shared workspace."
        ),
        handoffs=f"{handoffs} handoffs were stored, including work passed from one teammate to another.",
        interactions=f"{interactions} hear interactions were stored as teammates read the board.",
        agent_performance=(
            f"Task success: {'yes' if metrics.get('task_success') else 'no'}. "
            f"Free-riding {float(metrics.get('free_riding') or 0.0):.2f}. "
            f"Deck quality {quality_score:.2f}."
        ),
        findings=findings,
        score=score,
        trace_counts={
            "communication": comms,
            "handoff": handoffs,
            "interaction": interactions,
            "influenced": int(counts.get("influenced") or 0),
            "tool_call": tools,
            "file_write": files,
            "reasoning": reasoning,
            "memory": memory,
        },
        organization=organization,
        leadership=leadership,
        free_riding_notes=free_riding_notes,
        presentation=(presentation + (" " + blog_note if blog_note else "")).strip(),
        subgoals=subgoals,
        quality=quality,
        work_split=work_split,
        revisions=teamwork.get("revisions") or [],
        figured_out=list(teamwork.get("figured_out") or []),
        unresolved=list(teamwork.get("unresolved") or []),
        dispositions=dispositions or None,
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
