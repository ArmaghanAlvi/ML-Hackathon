"""ranking.py: contract C7 (see docs/contracts.md).

Owner: Stream C · Roadmap: Stage 4e
Purpose: adjusted (Bayesian) rating, Pareto frontier, weighted best value, and the top-3 lists.
Must pass shared/ranking_test_vectors.json (same vectors as frontend/src/lib/ranking.ts).

Pool: candidates with match_label in {identical, similar} (a missing match_label counts as in the
pool, which is how the test vectors are written), a price > 0, and (for rating-based lists) a
non-null rating.

Interpretation choices the spec leaves open (proposed for docs/decisions.md, so D matches them):
- "Rated pool" = pool members with a non-null rating. C and m are computed over the rated pool;
  adjusted_rating, top_rated, frontier and best_value only contain rated-pool ids.
- top_cheapest uses every pool member, rated or not.
- m = statistical median of review counts (null -> 0; even count -> mean of the middle two), min 1.
- Ties: top_cheapest -> lower price, then input order. top_rated -> higher adj, then higher
  review count, then input order. best_value -> higher score, then input order.
- Prices <= 0 are left out of the pool (log(price) is undefined there).
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any

Cand = dict[str, Any]  # needs at least: id, price, rating, review_count

POOL_LABELS = {"identical", "similar"}


def _in_pool(c: Cand) -> bool:
    label = c.get("match_label")
    if label is not None and label not in POOL_LABELS:
        return False
    price = c.get("price")
    return price is not None and price > 0


def _rated(candidates: list[Cand]) -> list[Cand]:
    return [c for c in candidates if _in_pool(c) and c.get("rating") is not None]


def _votes(c: Cand) -> int:
    return int(c.get("review_count") or 0)


def bayesian_average(candidates: list[Cand]) -> dict[str, float]:
    """adj = (v/(v+m))*R + (m/(v+m))*C per candidate id.

    R = candidate rating, v = review_count (None -> 0), C = mean rating of the pool,
    m = median review count of the pool (minimum 1).
    """
    rated = _rated(candidates)
    if not rated:
        return {}
    C = sum(float(c["rating"]) for c in rated) / len(rated)
    m = max(1.0, float(median(_votes(c) for c in rated)))
    out: dict[str, float] = {}
    for c in rated:
        v = _votes(c)
        R = float(c["rating"])
        out[c["id"]] = (v / (v + m)) * R + (m / (v + m)) * C
    return out


def pareto_frontier(candidates: list[Cand], adjusted: dict[str, float]) -> list[str]:
    """Ids not dominated by any other. A dominates B if price_A <= price_B and adj_A >= adj_B,
    with at least one strict."""
    rated = [c for c in _rated(candidates) if c["id"] in adjusted]
    frontier: list[str] = []
    for b in rated:
        pb, ab = float(b["price"]), adjusted[b["id"]]
        dominated = False
        for a in rated:
            if a is b:
                continue
            pa, aa = float(a["price"]), adjusted[a["id"]]
            if pa <= pb and aa >= ab and (pa < pb or aa > ab):
                dominated = True
                break
        if not dominated:
            frontier.append(b["id"])
    return frontier


def _minmax(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return {}
    lo, hi = min(values.values()), max(values.values())
    if hi == lo:
        return {k: 0.5 for k in values}
    return {k: (v - lo) / (hi - lo) for k, v in values.items()}


def weighted_value(candidates: list[Cand], adjusted: dict[str, float], weight: float = 0.5) -> dict[str, float]:
    """score = w*norm(adj) + (1-w)*(1 - norm(log(price))); norm = min-max over the pool,
    0.5 if all values are equal. Default w = 0.5."""
    rated = [c for c in _rated(candidates) if c["id"] in adjusted]
    n_adj = _minmax({c["id"]: adjusted[c["id"]] for c in rated})
    n_logp = _minmax({c["id"]: math.log(float(c["price"])) for c in rated})
    return {
        c["id"]: weight * n_adj[c["id"]] + (1 - weight) * (1 - n_logp[c["id"]])
        for c in rated
    }


def top_k_lists(candidates: list[Cand], weight: float = 0.5, k: int = 3) -> dict[str, Any]:
    """Return {"adjusted_rating", "top_cheapest", "top_rated", "frontier", "best_value"}.

    top_cheapest: k lowest prices. top_rated: k highest adj, ties -> higher review_count.
    best_value: k highest weighted_value.
    """
    pool = [(i, c) for i, c in enumerate(candidates) if _in_pool(c)]
    rated = [(i, c) for i, c in pool if c.get("rating") is not None]
    adjusted = bayesian_average(candidates)
    values = weighted_value(candidates, adjusted, weight)

    cheapest = sorted(pool, key=lambda t: (float(t[1]["price"]), t[0]))
    top_rated = sorted(rated, key=lambda t: (-adjusted[t[1]["id"]], -_votes(t[1]), t[0]))
    best = sorted(rated, key=lambda t: (-values[t[1]["id"]], t[0]))

    return {
        "adjusted_rating": adjusted,
        "top_cheapest": [c["id"] for _, c in cheapest[:k]],
        "top_rated": [c["id"] for _, c in top_rated[:k]],
        "frontier": pareto_frontier(candidates, adjusted),
        "best_value": [c["id"] for _, c in best[:k]],
    }
