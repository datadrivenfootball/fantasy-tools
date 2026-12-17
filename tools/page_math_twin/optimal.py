"""JEG-2002: brute-force optimal lineup over every legal starter assignment (small rosters only).

Generic on purpose: it knows nothing about nested slots. It enumerates every subset of valued players up to the
slot count, keeps the subsets that can be seated (a bipartite matching of players to slots, each slot admitting
the positions listed in SLOT_ELIGIBLE), and returns the best by (slots filled, starter value), plus the best by
roster worth (starters in full, bench at its bench weight) for the informational worth-optimal comparison.
"""
from __future__ import annotations

from fractions import Fraction
from itertools import combinations

from tools.page_math_twin.twin import bench_weight, value_of

SLOT_ELIGIBLE = {"QB": {"QB"}, "RB": {"RB"}, "WR": {"WR"}, "TE": {"TE"},
                 "FLEX": {"RB", "WR", "TE"}, "SUPERFLEX": {"QB", "RB", "WR", "TE"}}
MAX_PLAYERS = 18


def _slots(shape):
    return [s for s in SLOT_ELIGIBLE for _ in range(int(shape.get(s) or 0))]


def seatable(players, slots) -> bool:
    """Kuhn's augmenting-path matching: can every player take a distinct slot that admits him?"""
    match = [-1] * len(slots)

    def try_seat(i, seen):
        for j, s in enumerate(slots):
            if players[i] in SLOT_ELIGIBLE[s] and j not in seen:
                seen.add(j)
                if match[j] < 0 or try_seat(match[j], seen):
                    match[j] = i
                    return True
        return False
    return all(try_seat(i, set()) for i in range(len(players)))


def brute_force(rows, shape, key, weights=None):
    valued = [(r, v) for r in rows if (v := value_of(r, key)) is not None]
    if len(valued) > MAX_PLAYERS:
        raise ValueError(f"{len(valued)} valued players is past the brute-force limit {MAX_PLAYERS}")
    slots = _slots(shape)
    total_bench = {id(r): bench_weight(weights, r.get("pos")) * v for r, v in valued}
    best_start = best_worth = None
    for n in range(min(len(slots), len(valued)), -1, -1):
        for combo in combinations(range(len(valued)), n):
            pos = [valued[i][0].get("pos") for i in combo]
            if not seatable(pos, slots):
                continue
            sv = sum(Fraction(valued[i][1]) for i in combo)
            chosen = set(combo)
            worth = sv + sum(Fraction(total_bench[id(valued[i][0])]) for i in range(len(valued)) if i not in chosen)
            ks = (n, sv)
            if best_start is None or ks > best_start[0]:
                best_start = (ks, combo)
            kw = (n, worth)
            if best_worth is None or kw > best_worth[0]:
                best_worth = (kw, combo)
        if best_start is not None:
            break   # the most slots that can be filled is n; fewer starters is never legal-best
    (n, sv), combo = best_start
    (_, worth), wcombo = best_worth
    keys = lambda c: sorted(str(valued[i][0]["player_key"]) for i in c)
    return {"filled": n, "starterValue": float(sv), "starters": keys(combo),
            "worthOptimal": float(worth), "worthStarters": keys(wcombo)}
