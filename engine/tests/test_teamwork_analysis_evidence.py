import pytest

from swarm_lab.experiments.capstone.plugin import CAPSTONE_OBSERVATION
from swarm_lab.harness.analysis import local_analysis
from swarm_lab.harness.manager import RunManager
from swarm_lab.harness.observe import observe_coordination, score_artifact, score_blog
from swarm_lab.harness.store import RunStore
from swarm_lab.harness.types import RunAnalysis, RunConfig, RunMetrics, RunRecord, TraceEntry


def _trace(seq, kind, **payload):
    return TraceEntry(seq=seq, kind=kind, run_id="run", ts="t", payload=payload)


def _write_run(store, traces, observation):
    run = RunRecord(
        id="run", status="completed", created_at="t",
        config=RunConfig(experiment="capstone_roundup", provider="openai"),
        metrics=RunMetrics(task_success=True),
    )
    store.create_run(run)
    for entry in traces:
        store.append_trace(entry)
    if observation is not None:
        store.save_teamwork(run.id, observation)
    return run


def _analyze(tmp_path, traces, observation):
    store = RunStore(tmp_path / "runs.sqlite")
    try:
        return local_analysis(store, _write_run(store, traces, observation))
    finally:
        store.close()


def _fact(analysis, label):
    return next(fact for fact in analysis.evidence if fact.label == label)


def test_solo_writer_and_failed_read_do_not_show_effective_coordination(tmp_path):
    traces = [
        _trace(1, "file_write", scope="shared", agent_id="a000", path="slides.md"),
        _trace(2, "tool_call", scope="shared", agent_id="a000", tool="fs_read", ok=False),
    ]
    diagnostic = observe_coordination(traces)
    assert diagnostic["score"] == 1.0 and diagnostic["shared_reads"] == 1

    analysis = _analyze(tmp_path, traces, {"deck_produced": True, "coordination": diagnostic})
    assert _fact(analysis, "Shared writes").counts == {"write recorded": 1}
    reads = _fact(analysis, "Shared reads")
    assert reads.counts == {"failed": 1}
    assert [(ref.seq, ref.kind, ref.outcome) for ref in reads.refs] == [(2, "tool_call", "failed")]
    assert _fact(analysis, "Work handoffs").counts == {}
    assert any("Effective coordination" in item for item in analysis.unverified)
    assert "Task success" not in analysis.agent_performance
    assert "Runner status: completed" in analysis.summary
    assert analysis.score == 0.0  # legacy placeholder, not a failed coordination verdict


def test_invented_citations_do_not_show_source_quality(tmp_path):
    deck = "# Draft\n\nSource: Invented-one\n\nSource: Invented-two\n\nSource: Invented-three\n"
    traces = [
        _trace(1, "tool_call", tool="web_search", ok=True, result={"source": "none", "hits": []}),
        _trace(2, "tool_call", tool="web_search", ok=True, result={"source": "briefing", "hits": [{"title": "Notes"}]}),
        _trace(3, "tool_call", tool="web_search", ok=False),
    ]
    diagnostic = score_artifact(CAPSTONE_OBSERVATION, deck, [], traces, [])
    assert diagnostic["source_quality"] == 1.0
    analysis = _analyze(tmp_path, traces, {"deck_produced": True, "deck_markdown": deck, "quality": diagnostic})
    search = _fact(analysis, "Search")
    assert search.counts == {"no hits": 1, "briefing hits returned": 1, "failed": 1}
    assert [ref.seq for ref in search.refs] == [1, 2, 3]
    assert any("sources support" in item for item in analysis.unverified)
    assert "Sources 1.00" not in " ".join(analysis.findings)
    assert analysis.quality["source_quality"] == 1.0  # legacy diagnostic unchanged


def test_swapped_blog_counts_remain_unverified_even_with_authorship(tmp_path):
    text = (
        "a000 was observed as a writer, wrote 2 files and sent 3 messages. "
        "a001 was observed as a writer, wrote 5 files and sent 7 messages."
    )
    work = [
        {"agent_id": "a000", "files_written": 5, "messages": 7},
        {"agent_id": "a001", "files_written": 2, "messages": 3},
    ]
    diagnostic = score_blog(text, ["a000", "a001"], work)
    assert diagnostic["factual"] is None
    assert "unverified" in diagnostic["notes"]
    assert score_blog("An account of the work", ["a000"])["factual"] is None
    provenance = {
        "path": "blog.md", "agent_id": "a000", "round": 2, "provider": "openai",
        "turn_id": "2.a000.1", "action_id": "2.a000.1.1", "write_id": "write-1", "sha256": "digest",
        "source_author_id": "a000", "source_action_id": "2.a000.1.1",
    }
    trace = _trace(1, "file_write", scope="shared", **provenance)
    analysis = _analyze(tmp_path, [trace], {
        "blog_status": "agent_authored", "blog_produced": True, "blog_markdown": text,
        "blog_provenance": provenance, "work_split": work, "blog_quality": diagnostic,
    })
    blog = _fact(analysis, "Team blog")
    assert blog.provenance == provenance and blog.refs[0].seq == 1
    assert "Its claims were not checked" in blog.detail
    assert any("per-agent counts" in item for item in analysis.unverified)
    assert "trace counts yes" not in analysis.presentation


def test_legacy_blog_flag_without_write_evidence_does_not_establish_authorship(tmp_path):
    analysis = _analyze(tmp_path, [], {"blog_produced": True, "blog_quality": {"factual": True}})
    blog = _fact(analysis, "Team blog")
    assert blog.detail == "Blog authorship is unverified."
    assert not blog.refs and blog.provenance is None


def test_delivered_file_and_later_named_read_have_distinct_refs(tmp_path):
    def handoff(seq, write_id):
        return _trace(seq, "handoff", reason="work_handoff", to_agent="a001", recipient_write_id=write_id)

    def read(seq, agent_id, write_id, ok):
        return _trace(seq, "tool_call", agent_id=agent_id, tool="fs_read", ok=ok, result={"write_id": write_id})

    traces = [
        handoff(1, "matched"), handoff(2, "unmatched"),
        read(3, "a000", "unmatched", True), read(4, "a001", "unmatched", False), read(5, "a001", "matched", True),
    ]
    fact = _fact(_analyze(tmp_path, traces, None), "Work handoffs")
    assert fact.counts == {"recipient read matched": 1, "no linked recipient read": 1}
    assert [(ref.seq, ref.outcome) for ref in fact.refs] == [
        (1, "recipient read matched"), (5, "matching read"), (2, "no linked recipient read"),
    ]


def test_cited_handoff_is_linked_through_an_exact_private_draft(tmp_path):
    traces = [
        _trace(1, "handoff", reason="work_handoff", from_agent="a000", to_agent="a001",
               path="part.md", recipient_write_id="copy", sha256="part"),
        _trace(2, "tool_call", tool="fs_read", scope="private", agent_id="a001", action_id="read",
               ok=True, result={"write_id": "copy", "sha256": "part", "read_ref": "read"}),
        _trace(3, "file_write", tool="fs_write", scope="private", agent_id="a001", path="slides.md",
               write_id="draft", sha256="deck", uses=["read"]),
        _trace(4, "file_write", tool="publish", scope="shared", agent_id="a001", path="slides.md",
               write_id="publish", source_write_id="draft", sha256="deck"),
    ]
    observation = {"artifact_identity": {"path": "slides.md", "write_id": "publish", "sha256": "deck"}}
    fact = _fact(_analyze(tmp_path, traces, observation), "Peer inputs cited in shared writes")
    assert fact.counts == {"final artifact writes with a linked peer input": 1}
    assert [[ref.seq for ref in path] for path in fact.trace_paths] == [[1, 2, 3, 4]]


@pytest.mark.parametrize("case", ["same_agent", "foreign_receipt", "mismatched_digest", "future_read", "uncited"])
def test_peer_file_evidence_excludes_unlinked_reads(tmp_path, case):
    source = _trace(1, "file_write", scope="shared", agent_id="a001" if case == "same_agent" else "a000",
                    path="fact.md", write_id="input", sha256="fact")
    read = _trace(4 if case == "future_read" else 2, "tool_call", tool="fs_read", scope="shared",
                  agent_id="a002" if case == "foreign_receipt" else "a001", action_id="receipt", ok=True,
                  result={"write_id": "input", "sha256": "wrong" if case == "mismatched_digest" else "fact", "read_ref": "receipt"})
    output = _trace(3, "file_write", tool="fs_write", scope="shared", agent_id="a001", path="slides.md",
                    sha256="deck", write_id="output", uses=[] if case == "uncited" else ["receipt"])
    fact = _fact(_analyze(tmp_path, [source, read, output], None), "Peer inputs cited in shared writes")
    assert fact.counts == {} and fact.trace_paths == []


@pytest.mark.asyncio
async def test_cached_legacy_analysis_is_replaced_without_calling_provider(tmp_path):
    # No provider registry is usable, including for an explicit re-analysis.
    manager = RunManager(tmp_path / "runs.sqlite", None)
    try:
        _write_run(manager.store, [], None)
        old = RunAnalysis(
            source="llm", provider="openai", model="fixture", generated_at="t", score=1,
            summary="Task success!", communication="", handoffs="", interactions="", agent_performance="",
        )
        manager.store.save_analysis("run", old)
        first = await manager.analyze("run")
        assert first.evidence is not None and first.summary != old.summary
        assert manager.get("run").analysis.summary == old.summary  # GET leaves history alone
        again = await manager.analyze("run", force=True)
        assert manager.get("run").analysis == again
        assert again.source == "local" and again.cost_usd == 0
    finally:
        manager.close()
