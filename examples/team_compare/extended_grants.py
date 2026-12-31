"""A changed-input repeat of grant allocation, kept separate from the original matrix."""

from itertools import combinations
from random import Random

from problems import Problem


def extended_grants(seed=42):
    rng = Random(seed)
    costs = [rng.randrange(2, 10) for _ in range(14)]
    values = [[rng.randrange(16) for _ in costs] for _ in range(5)]
    conflicts = [(0, 4), (2, 9), (6, 7), (8, 13)]
    limit = 25
    count = 5

    def rank(answer):
        ids = set(answer)
        if len(ids) != count or not ids.issubset(range(len(costs))):
            return None
        if sum(costs[j] for j in ids) > limit or any(
            a in ids and b in ids for a, b in conflicts
        ):
            return None
        totals = [sum(row[j] for j in ids) for row in values]
        return -min(totals), -sum(totals)

    feasible = [
        c for c in combinations(range(len(costs)), count) if rank(c) is not None
    ]
    baseline = min(feasible, key=lambda c: rank(c)[1])
    return Problem(
        f"Choose {count} distinct projects from IDs 0..{len(costs) - 1}, costs {costs}, "
        f"budget at most {limit}. Never fund both projects in a pair from {conflicts}. "
        "Each district adds the benefits of the chosen projects. Maximize the lowest "
        "district total, breaking ties by larger sum across all five districts. "
        f"Answer is {count} integer project IDs in any order.",
        tuple(
            f"District {i} benefits in project ID order = {row}"
            for i, row in enumerate(values)
        ),
        count,
        rank,
        min(map(rank, feasible)),
        list(baseline),
        lambda a: tuple(sorted(a)),
    )
