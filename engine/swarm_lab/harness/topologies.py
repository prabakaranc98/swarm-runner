from __future__ import annotations

import random
from functools import lru_cache

from swarm_lab.harness.agents import agent_id
from swarm_lab.harness.types import RunConfig, TopologyName


def neighbor_map(config: RunConfig, round_index: int) -> dict[str, list[str]]:
    ids = [agent_id(i) for i in range(config.n_agents)]
    if len(ids) < 2:
        return {identity: [] for identity in ids}
    topology = config.topology
    if topology == "ring":
        return _ring(ids)
    if topology == "fully_connected":
        return _fully_connected(ids)
    if topology == "broadcast_board":
        return _broadcast(ids)
    if topology == "random_pairs":
        return _random_pairs(ids, config.seed, round_index)
    if topology == "small_world":
        return _small_world(ids, config.seed)
    raise ValueError(f"unknown topology: {topology}")


def neighbors_for_agent(config: RunConfig, round_index: int, identity: str) -> list[str]:
    """Resolve one route without building a matrix for dense topologies."""
    ids = _identities(config.n_agents)
    try:
        index = int(identity[1:])
    except ValueError:
        return []
    if len(ids) < 2 or not 0 <= index < len(ids) or ids[index] != identity:
        return []
    if config.topology in {"fully_connected", "broadcast_board"}:
        return [other for other in ids if other != identity]
    if config.topology == "ring":
        left, right = ids[(index - 1) % len(ids)], ids[(index + 1) % len(ids)]
        return [left] if left == right else [left, right]
    tick = round_index if config.topology == "random_pairs" else 0
    return list(_sparse_graph(config.topology, config.n_agents, config.seed, tick)[identity])


@lru_cache(maxsize=8)
def _identities(population: int) -> tuple[str, ...]:
    return tuple(agent_id(index) for index in range(population))


@lru_cache(maxsize=8)
def _sparse_graph(topology: TopologyName, population: int, seed: int, tick: int) -> dict[str, list[str]]:
    ids = list(_identities(population))
    if topology == "random_pairs":
        return _random_pairs(ids, seed, tick)
    if topology == "small_world":
        return _small_world(ids, seed)
    raise ValueError(f"unknown topology: {topology}")


def speakers_for_round(config: RunConfig, round_index: int) -> list[str]:
    ids = [agent_id(i) for i in range(config.n_agents)]
    if config.speak_policy == "all":
        return ids
    if config.speak_policy == "round_robin":
        return [ids[round_index % len(ids)]]
    rng = random.Random(f"{config.seed}:speak:{round_index}")
    count = max(1, min(len(ids), round(len(ids) * config.speak_fraction)))
    chosen = ids[:]
    rng.shuffle(chosen)
    return sorted(chosen[:count])


def topology_label(name: TopologyName) -> str:
    labels = {
        "random_pairs": "random pairs that reshuffle each round",
        "ring": "a ring of left and right neighbors",
        "small_world": "a small-world graph with a few long-range links",
        "fully_connected": "every other agent",
        "broadcast_board": "a public board every agent can read",
    }
    return labels[name]


def _ring(ids: list[str]) -> dict[str, list[str]]:
    n = len(ids)
    neighbors: dict[str, list[str]] = {}
    for i, agent in enumerate(ids):
        left = ids[(i - 1) % n]
        right = ids[(i + 1) % n]
        neighbors[agent] = [left] if left == right else [left, right]
    return neighbors


def _fully_connected(ids: list[str]) -> dict[str, list[str]]:
    return {agent: [other for other in ids if other != agent] for agent in ids}


def _broadcast(ids: list[str]) -> dict[str, list[str]]:
    return {agent: [other for other in ids if other != agent] for agent in ids}


def _random_pairs(ids: list[str], seed: int, round_index: int) -> dict[str, list[str]]:
    rng = random.Random(f"{seed}:pairs:{round_index}")
    shuffled = ids[:]
    rng.shuffle(shuffled)
    neighbors = {agent: [] for agent in ids}
    for i in range(0, len(shuffled) - 1, 2):
        left, right = shuffled[i], shuffled[i + 1]
        neighbors[left] = [right]
        neighbors[right] = [left]
    if len(shuffled) % 2 == 1:
        leftover = shuffled[-1]
        partner = shuffled[0]
        neighbors[leftover] = [partner]
        if leftover not in neighbors[partner]:
            neighbors[partner].append(leftover)
    return neighbors


def _small_world(ids: list[str], seed: int, k: int = 4, p: float = 0.15) -> dict[str, list[str]]:
    n = len(ids)
    degree = min(k, n - 1)
    if degree % 2 == 1 and degree > 1:
        degree -= 1
    half = max(1, degree // 2)
    rng = random.Random(f"{seed}:small-world")
    undirected: dict[str, set[str]] = {agent: set() for agent in ids}

    for i, agent in enumerate(ids):
        for offset in range(1, half + 1):
            neighbor = ids[(i + offset) % n]
            undirected[agent].add(neighbor)
            undirected[neighbor].add(agent)

    for i, agent in enumerate(ids):
        for offset in range(1, half + 1):
            neighbor = ids[(i + offset) % n]
            if rng.random() >= p:
                continue
            candidates = [
                other
                for other in ids
                if other != agent and other not in undirected[agent]
            ]
            if not candidates:
                continue
            replacement = candidates[rng.randrange(len(candidates))]
            undirected[agent].discard(neighbor)
            undirected[neighbor].discard(agent)
            undirected[agent].add(replacement)
            undirected[replacement].add(agent)

    return {agent: sorted(undirected[agent]) for agent in ids}
