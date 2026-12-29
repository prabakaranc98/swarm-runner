from swarm_lab.harness.agents import build_agents, remember
from swarm_lab.harness.budget import Budget, estimate_cost, token_cost
from swarm_lab.harness.bus import MessageBus
from swarm_lab.harness.incentives import consensus_reached, score_round
from swarm_lab.harness.metrics import compute_metrics, polarization
from swarm_lab.harness.policy import parse_reply, truncate
from swarm_lab.harness.topologies import neighbor_map, speakers_for_round
from swarm_lab.harness.types import AgentState, RunConfig, SwarmMessage


def _config(**overrides) -> RunConfig:
    payload = {"n_agents": 6, "seed": 7, "rounds": 3}
    payload.update(overrides)
    return RunConfig.model_validate(payload)


def test_ring_is_symmetric() -> None:
    neighbors = neighbor_map(_config(topology="ring"), 1)
    for agent, peers in neighbors.items():
        assert len(peers) == 2
        for peer in peers:
            assert agent in neighbors[peer]


def test_fully_connected_reaches_everyone() -> None:
    neighbors = neighbor_map(_config(topology="fully_connected", n_agents=5), 1)
    for agent, peers in neighbors.items():
        assert set(peers) == {other for other in neighbors if other != agent}


def test_random_pairs_change_with_round() -> None:
    config = _config(topology="random_pairs", n_agents=8, seed=11)
    first = neighbor_map(config, 1)
    second = neighbor_map(config, 2)
    assert first != second
    for peers in first.values():
        assert 1 <= len(peers) <= 2


def test_small_world_is_connected_enough() -> None:
    neighbors = neighbor_map(_config(topology="small_world", n_agents=12, seed=3), 1)
    for agent, peers in neighbors.items():
        assert peers
        assert agent not in peers
        for peer in peers:
            assert agent in neighbors[peer]


def test_broadcast_board_lists_everyone_else() -> None:
    neighbors = neighbor_map(_config(topology="broadcast_board", n_agents=4), 1)
    assert neighbors["a000"] == ["a001", "a002", "a003"]


def test_speak_policies() -> None:
    all_speakers = speakers_for_round(_config(speak_policy="all"), 1)
    assert all_speakers == ["a000", "a001", "a002", "a003", "a004", "a005"]
    one = speakers_for_round(_config(speak_policy="round_robin"), 2)
    assert one == ["a002"]
    subset = speakers_for_round(_config(speak_policy="random_subset", speak_fraction=0.5), 1)
    assert len(subset) == 3


def test_bus_delivers_only_to_recipients() -> None:
    bus = MessageBus(["a000", "a001", "a002"])
    message = SwarmMessage(
        id="m1",
        run_id="r1",
        round=1,
        sender="a000",
        recipients=["a001"],
        text="hello",
        stance="dax",
    )
    delivered = bus.publish(message)
    assert delivered == ["a001"]
    assert [item.text for item in bus.inbox("a001")] == ["hello"]
    assert bus.inbox("a002") == []
    assert bus.inbox("a000") == []


def test_broadcast_bus_posts_to_board() -> None:
    bus = MessageBus(["a000", "a001", "a002"], broadcast=True)
    message = SwarmMessage(
        id="m1",
        run_id="r1",
        round=1,
        sender="a000",
        recipients=[],
        text="board note",
    )
    delivered = bus.publish(message)
    assert set(delivered) == {"a001", "a002"}
    assert bus.board()[0].text == "board note"
    assert bus.inbox("a001")[0].text == "board note"


def test_memory_truncation_keeps_private_goal() -> None:
    agent = AgentState(
        id="a000",
        role="participant",
        private_goal="dax",
        incentive="shared",
        stance="dax",
        memory=["private goal is dax"],
    )
    for index in range(10):
        remember(agent, f"note {index}", 4)
    assert len(agent.memory) == 4
    assert agent.memory[0] == "private goal is dax"
    assert agent.memory[-1] == "note 9"


def test_incentives_score_differently() -> None:
    agents = build_agents(_config(n_agents=3, incentive="shared", seed=1))
    for agent in agents:
        agent.stance = "dax"
    score_round(agents, "shared")
    assert all(agent.payoff == 1.0 for agent in agents)

    agents = build_agents(_config(n_agents=3, incentive="individual", seed=1))
    agents[0].stance = agents[0].private_goal
    agents[1].stance = "not-the-goal"
    agents[2].stance = agents[2].private_goal
    score_round(agents, "individual")
    assert agents[0].payoff == 1.0
    assert agents[1].payoff == 0.0

    agents = build_agents(_config(n_agents=3, incentive="competing", seed=2))
    goal = agents[0].private_goal
    for agent in agents:
        agent.stance = goal
        agent.private_goal = goal if agent.id == "a000" else "ember"
    score_round(agents, "competing")
    assert agents[0].payoff == 1.0
    assert agents[1].payoff == 0.0


def test_metrics_and_polarization() -> None:
    agents = build_agents(_config(n_agents=4, seed=4))
    for agent in agents:
        agent.stance = "amber"
    assert consensus_reached(agents)
    assert polarization(agents) == 0.0
    metrics = compute_metrics(
        agents=agents,
        config=_config(n_agents=4),
        message_volume=8,
        tokens=100,
        cost_usd=0.0,
        rounds_completed=2,
        consensus_time=1,
    )
    assert metrics.task_success is True
    assert metrics.convention_winner == "amber"
    assert metrics.consensus_time == 1


def test_budget_caps_and_mock_cost() -> None:
    config = _config(budget_tokens=10, budget_usd=1.0)
    budget = Budget(config)
    assert token_cost("mock", 100, 20) == 0.0
    luna = token_cost("openai", 1_000_000, 1_000_000, "gpt-6-luna")
    sol = token_cost("openai", 1_000_000, 1_000_000, "gpt-6-sol")
    assert luna == 0.6
    assert sol == 12.0
    assert sol > luna
    mixed = Budget(_config(budget_tokens=10_000_000, budget_usd=1.0, provider="openai"))
    sol_call = token_cost("openai", 80_000, 20_000, "gpt-6-sol")
    assert sol_call > 0.3
    assert mixed.can_spend(100_000, sol_call)
    mixed.record(100_000, sol_call, "gpt-6-sol")
    assert mixed.snapshot().cost_by_model["gpt-6-sol"] == sol_call
    cheap = token_cost("openai", 80_000, 20_000, "gpt-6-luna")
    assert mixed.cost_usd + cheap < 1.0
    assert mixed.can_spend(100_000, token_cost("openai", 200_000, 80_000, "gpt-6-sol")) is False
    assert mixed.snapshot().exhausted is True
    assert budget.can_spend(6, 0.0)
    budget.record(6, 0.0)
    assert budget.can_spend(6, 0.0) is False
    assert budget.snapshot().exhausted is True
    estimate = estimate_cost(_config(provider="mock", n_agents=8, rounds=4), "mock-scripted")
    assert estimate.estimated_calls == 32
    assert estimate.estimated_usd == 0.0


def test_parse_and_truncate_reply() -> None:
    stance, message = parse_reply(
        "I heard cobalt twice, so I am switching to cobalt. Why are we still on amber?",
        ["amber", "cobalt"],
        "amber",
    )
    assert stance == "cobalt"
    assert "switching to cobalt" in message
    assert "STANCE:" not in message
    old_stance, old_message = parse_reply(
        "STANCE: cobalt\nMESSAGE: Let's use cobalt.",
        ["amber", "cobalt"],
        "amber",
    )
    assert old_stance == "cobalt"
    assert old_message == "Let's use cobalt."
    assert truncate("abcdefghij", 6).endswith("…")
    assert len(truncate("short", 20)) == 5
