"""Validate the study loader without launching a run or creating a provider."""
import json
from pathlib import Path

import pytest

from scripts.live_study import load_request


def test_load_independent_request(tmp_path):
    example = Path(__file__).resolve().parents[2] / "docs/evaluations/dispatch-plans.json"
    request = load_request(example)
    assert request.scheduling == "independent"
    assert len(set(request.agent_models.values())) == 4
    assert request.budget_usd == 0.32
    path = tmp_path / "request.json"
    for change in ({"budget_usd": None}, {"budget_usd": 0}, {"budget_usd": float("inf")},
                   {"provider": "mock"}, {"budjet_usd": 0.1}):
        path.write_text(json.dumps({**json.loads(example.read_text()), **change}))
        with pytest.raises(ValueError):
            load_request(path)
