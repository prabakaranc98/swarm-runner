"""Host guarantees across populations and fault injection on copies of recorded traces."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3

import pytest

from scripts.audit_runtime import audit
from swarm_lab.harness.budget import Budget
from swarm_lab.harness.topologies import neighbor_map, neighbors_for_agent
from swarm_lab.harness.types import RunConfig


@pytest.mark.parametrize("size", [1, 2, 5, 6, 7, 10, 100])
@pytest.mark.parametrize("topology", ["ring", "small_world", "fully_connected", "random_pairs", "broadcast_board"])
def test_addressing(size, topology):
    config = RunConfig(n_agents=size, topology=topology)
    for turn in (1, 2, 3):
        all_routes = neighbor_map(config, turn)
        assert len(all_routes) == size
        for actor, targets in all_routes.items():
            assert targets == neighbors_for_agent(config, turn, actor)
            assert actor not in targets and len(set(targets)) == len(targets)
            assert all(actor in all_routes[peer] for peer in targets)


@pytest.mark.parametrize("size", [1, 5, 6, 7, 10, 100])
def test_reservations_survive_contention_and_release(size):
    budget = Budget(RunConfig(n_agents=size, budget_tokens=100 * size, budget_usd=size * .01))
    held = [budget.try_reserve(100, .01)[0] for _ in range(size)]
    assert None not in held and len(set(held)) == size
    assert budget.try_reserve(1, .001) == (None, "contention")
    budget.release(held.pop())
    replacement, state = budget.try_reserve(100, .01)
    assert state == "reserved"
    for reservation in [replacement, *reversed(held)]:
        budget.commit(reservation, 100, .01)
    assert budget.tokens_reserved == budget.cost_reserved == 0
    assert budget.try_reserve(1, .001) == (None, "exhausted")


@pytest.mark.skipif(not os.getenv("SWARM_CONTRACT_RUN"), reason="Needs a local completed live run with messages")
def test_replay_detects_damage_without_modifying_source():
    key = os.environ["SWARM_CONTRACT_RUN"]
    source = Path(os.environ.get("SWARM_CONTRACT_DB", "data/runs.sqlite")).resolve()
    with closing(sqlite3.connect(":memory:", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS original", (source.as_uri() + "?mode=ro",))
        for table, col in (("runs","id"), ("events","run_id"), ("traces","run_id"), ("teamwork_artifacts","run_id")):
            db.execute(f"CREATE TABLE main.{table} AS SELECT * FROM original.{table} WHERE {col}=?", (key,))
        db.execute("DETACH DATABASE original")
        assert audit(db, key)["mechanics"] == "pass"
        for statement, error in [
            ("DELETE FROM events WHERE kind='message'", "route and event mismatch"),
            ("DELETE FROM traces WHERE kind='file_write'", "stale final artifact"),
            ("DELETE FROM traces WHERE kind='model_attempt' AND json_extract(payload_json,'$.state')='settled'", "unsettled calls"),
            ("UPDATE runs SET budget_json=json_set(budget_json,'$.tokens_reserved',1)", "reservation leak"),
            ("UPDATE runs SET config_json=json_set(config_json,'$.concurrency',1)", "concurrency"),
        ]:
            db.execute("SAVEPOINT damage")
            db.execute(statement)
            assert error in audit(db, key)["violations"]
            db.execute("ROLLBACK TO damage")
            db.execute("RELEASE damage")
