"""reviews.py (service)

Owner: Stream C · Roadmap: Stage 7e
Purpose: wrap ml.inference.reviews.score_reviews (contract C3). Later: fetch reviews for the top
few products only (cached via serp.py/cache.py), compute trust_rating and pick the 2-3 most
informative reviews per card.

STUB: review fetching is not implemented yet (Stage 7e, Tue 12/1). trust_rating below is the
placeholder formula from this docstring; swap in Stream B's formula once it is in docs/decisions.md.
"""
from __future__ import annotations

from ml.inference.reviews import score_reviews


def score(texts: list[str]) -> list[float]:
    """P(helpful) per review text, in [0, 1]."""
    return score_reviews(texts)


def trust_rating(ratings: list[float], texts: list[str]) -> float | None:
    """Helpfulness-weighted mean rating for one product.

    trust = sum(h_i * r_i) / sum(h_i), where h_i = P(helpful) of review i from score_reviews.
    Returns None if there are no reviews or every helpfulness weight is 0.
    """
    if len(ratings) != len(texts):
        raise ValueError("ratings and texts must have the same length")
    if not ratings:
        return None
    weights = score(texts)
    total = sum(weights)
    if total <= 0:
        return None
    value = sum(w * r for w, r in zip(weights, ratings)) / total
    return min(max(value, 0.0), 5.0)
