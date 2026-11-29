"""reviews.py (service)

Owner: Stream C · Roadmap: Stage 7e
Purpose: wrap ml.inference.reviews.score_reviews (contract C3), and compute trust_rating with the
formula locked in docs/decisions.md (Ranking parameters). Later: fetch reviews for the top 2-3
products only (one page each, cached via serp.py/cache.py) and pick the 2-3 most informative
reviews per card.

STUB: review fetching is not implemented yet (Stage 7e, Tue 12/1).
"""
from __future__ import annotations

from ml.inference.reviews import score_reviews

TRUST_K = 3.0  # prior weight of adjusted_rating (docs/decisions.md; Stream B confirms k by Tue 12/1)


def score(texts: list[str]) -> list[float]:
    """P(helpful) per review text, in [0, 1]."""
    return score_reviews(texts)


def trust_rating(ratings: list[float], texts: list[str], adjusted_rating: float | None,
                 k: float = TRUST_K) -> float | None:
    """Helpfulness-weighted rating for one product, shrunk toward its adjusted (Bayesian) rating.

    trust = (sum(h_i * r_i) + k * adjusted_rating) / (sum(h_i) + k), where r_i is review i's stars
    and h_i = P(helpful) of its text from score_reviews. Clamped to [0, 5].
    Returns None if there are no reviews or adjusted_rating is None. If every h_i is 0 the result
    is adjusted_rating.
    """
    if len(ratings) != len(texts):
        raise ValueError("ratings and texts must have the same length")
    if not ratings or adjusted_rating is None:
        return None
    weights = score(texts)
    value = (sum(w * r for w, r in zip(weights, ratings)) + k * adjusted_rating) / (sum(weights) + k)
    return min(max(value, 0.0), 5.0)
