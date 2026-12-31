"""Offline numerical and reporting contracts. No provider calls or simulated agents."""
from itertools import permutations
from fractions import Fraction

import pytest

from scripts import compare_results as bench
from scripts.live_mpg import comparison
from swarm_lab.experiments.resolve import resolve_run_config
from swarm_lab.harness.contributions import ContributionRule
from swarm_lab.harness.workspace import SwarmSpace


def test_board_is_opt_in_and_surfaces_only_valid_public_measurements(tmp_path):
    cfg = dict(provider="openai", n_agents=5, experiment="dispatch_search")
    assert not resolve_run_config(cfg).context_policy.evidence_board
    with pytest.raises(ValueError, match="public measurement"):
        resolve_run_config(dict(cfg, experiment="newsletter", context_policy={"evidence_board": True}))
    rule = ContributionRule("counts/{agent}.txt", "measure", "Estimate a count", int,
                            public_measurement=lambda n: f"count={n}")
    space = SwarmSpace(tmp_path, ["alice", "bob", "eve"])
    space.private["alice"].write("notes.txt", "Secret", agent_id="alice", round_index=1)
    space.shared.write("counts/bob.txt", "42", agent_id="bob", round_index=1)
    space.shared.write("counts/eve.txt", "12", agent_id="bob", round_index=1)
    assert "42" not in rule.evidence_board(space, "alice")
    space.shared.write("counts/alice.txt", "42", agent_id="alice", round_index=1)
    view = rule.evidence_board(space, "alice")
    assert "count=42 · 2 submitted · counts/bob.txt" in view
    assert "Secret" not in view and "count=12" not in view
    space.shared.resolve("counts/bob.txt").write_text("70")
    assert "counts/bob.txt" not in rule.evidence_board(space, "alice")


def test_pairwise_ratio_optimum_and_independent_replay():
    jobs = [(5, 3), (1, 2), (10, 6), (9, 1), (4, 8), (3, 7)]
    best = min(bench.cost(order) for order in permutations(jobs))
    assert bench.cost(sorted(jobs, key=lambda j: Fraction(*j))) == best
    for pair in ((0, 0), (1, 0), (0, -1), (-4, 8), (3, -5)):
        split = "heldout/71"
        result = bench.schedule_metrics(split, bench.linear(pair))
        assert len(result["cases"]) == 12
        assert result["objective"] == bench.discovery.score(*pair, split)
    *rules, optimum = bench.dispatch_references(split)
    assert all(a <= b for rule in rules for a, b in zip(optimum["cases"], rule["cases"]))


def test_mpg_grid_is_selected_only_on_validation(monkeypatch):
    score = bench.mpg.score
    def guarded(*args):
        assert args[-1] == "validation"
        return score(*args)
    with monkeypatch.context() as m:
        m.setattr(bench.mpg, "score", guarded)
        chosen = bench.choose_grid()
    assert len(set(bench.mpg_grid())) == 48
    assert score(*chosen, "validation")["objective"] == min(
        score(*spec, "validation")["objective"] for spec in bench.mpg_grid())
    median, reference, search = bench.mpg_references()
    assert median["mae"] == reference["baseline_mae"]
    assert search["n"] == reference["n"] == 60


@pytest.mark.parametrize("n", (5, 6, 7))
def test_scaling_profiles_use_only_current_agents(n):
    cfg = resolve_run_config(comparison(n))
    assert cfg.n_agents == cfg.concurrency == n
    assert set(cfg.agent_models.values()) == {"gpt-6-luna"}
    assert set(cfg.agent_models) == set(cfg.tool_permissions) == set(cfg.agent_goals)
    assert cfg.file_leads == {"report.md": "a000"}
