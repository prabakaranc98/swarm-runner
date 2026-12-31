"""Three private-information problems. Only public rules and the caller's shard enter prompts."""
from dataclasses import dataclass
from itertools import combinations, permutations
from typing import Callable

ACTORS = tuple(f"a{i}" for i in range(5))


@dataclass(frozen=True)
class Problem:
    rules: str
    shards: tuple[str, ...]
    width: int
    rank: Callable
    optimum: tuple
    baseline: list
    answer_key: Callable = tuple

    def score(self, answer):
        valid = isinstance(answer, list) and len(answer) == self.width and all(type(x) is int for x in answer)
        rank = self.rank(answer) if valid else None
        return dict(feasible=rank is not None, exact=rank == self.optimum, rank=rank)


def assignment():
    # Minimize (largest assigned cost, total assigned cost).
    costs = ((8, 6, 7, 12, 7), (5, 8, 9, 6, 11), (7, 11, 4, 5, 9),
             (6, 9, 8, 7, 10), (8, 4, 7, 10, 13))

    def rank(answer):
        if sorted(answer) != list(range(5)):
            return None
        used = [row[j] for row, j in zip(costs, answer)]
        return max(used), sum(used)

    greedy = []
    for row in costs:
        greedy.append(min((j for j in range(5) if j not in greedy), key=row.__getitem__))
    return Problem("Assign five emergency crews 0..4 to sites 0..4, one site per crew and one crew per site. "
                   "Minimize the slowest assigned travel time, breaking ties by smaller total travel time. "
                   "Answer is five integer site IDs in crew order 0..4.",
                   tuple(f"Crew {i} minutes to sites 0..4 = {list(row)}" for i,row in enumerate(costs)),
                   5, rank, min(map(rank, permutations(range(5)))), greedy)


def grants():
    costs = (4, 3, 6, 5, 2, 7, 3, 4)
    values = ((9,1,7,1,2,4,6,0), (2,7,0,6,1,8,2,4), (1,6,7,8,0,2,3,3),
              (1,2,6,0,8,7,3,5), (7,0,1,2,6,8,1,9))

    def rank(answer):
        if len(set(answer)) != 3 or not set(answer) <= set(range(8)):
            return None
        if sum(costs[j] for j in answer) > 13 or {1,6} <= set(answer):
            return None
        totals = [sum(row[j] for j in answer) for row in values]
        # Unify objective ordering with the other minimization problem.
        return -min(totals), -sum(totals)

    choices = [c for c in combinations(range(8),3) if rank(c) is not None]
    utilitarian = min(choices, key=lambda c: rank(c)[1])
    return Problem(f"Choose three distinct projects from IDs 0..7, costs {list(costs)}, budget at most 13. "
                   "Projects 1 and 6 are incompatible. Each of five districts adds the benefits of the chosen "
                   "projects. Maximize the lowest district total, breaking ties by larger sum across districts. "
                   "Answer is three integer project IDs in any order.",
                   tuple(f"District {i} benefits for projects 0..7 = {list(row)}" for i,row in enumerate(values)),
                   3, rank, min(map(rank, choices)), list(utilitarian), lambda answer: tuple(sorted(answer)))


def reconciliation():
    events = (
        ((14,1,3,8), (3,2,0,5), (7,0,2,9), (17,0,1,10)),
        ((5,3,2,7), (11,2,1,5), (2,0,1,6), (16,3,0,2)),
        ((9,3,1,4), (1,1,3,7), (12,0,3,8), (14,1,3,8)),
        ((6,2,3,8), (13,3,0,10), (4,1,2,8), (10,1,0,6)),
        ((8,2,0,7), (15,2,3,4), (11,2,1,5), (18,3,1,6)),
    )
    initial = [12,8,9,6]
    def replay(records):
        balance = initial.copy()
        failed = 0
        for _, src, dst, qty in records:
            if balance[src] < qty:
                failed += 1
            else:
                balance[src] -= qty
                balance[dst] += qty
        return [*balance,failed]
    all_rows = [row for shard in events for row in shard]
    final = replay(sorted(set(all_rows)))
    def rank(answer):
        if min(answer) < 0 or sum(answer[:4]) != sum(initial) or answer[4] > 18:
            return None
        return (sum(abs(a-b) for a,b in zip(answer,final)),)
    return Problem(f"Reconcile four depots starting with quantities {initial}. Each record is "
                   "[ID,source,destination,quantity]. Combine all five shards. Ignore duplicate IDs. "
                   "Process IDs 1..18 in increasing order. Move the full quantity or reject permanently if "
                   "source stock is insufficient then. Answer is final quantities at depots 0..3 followed by "
                   "the number of rejected unique transfers, five integers total.",
                   tuple(f"Shard {i} records {list(map(list,rows))}" for i,rows in enumerate(events)),
                   5, rank, (0,), replay(sorted(all_rows)))


TASKS = {"assignment":assignment(), "grants":grants(), "reconciliation":reconciliation()}
