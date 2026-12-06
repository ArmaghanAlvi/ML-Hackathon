"""reviews.py (service)

Owner: Stream C · Roadmap: Stage 7e
Purpose: review integration for the top products of a search:
- fetch one page of reviews (Google Immersive Product, via serp.py and its cache) for the top
  REVIEWS_TOP_N candidates only (default 3), in parallel;
- score each review's helpfulness with ml.inference.reviews.score_reviews (contract C3);
- set trust_rating (formula below), reviews_scanned, and top_reviews (the most helpful reviews).

trust_rating (docs/decisions.md, k = 1 confirmed 2026-12-03, TICKET-B15):
    trust = (sum(h_i * r_i) + k * adjusted_rating) / (sum(h_i) + k)
r_i = review i's stars, h_i = P(helpful) of its text. Null when no reviews were fetched or the
candidate has no adjusted_rating (not in the rated USD pool).

Quota safety (fixed server settings, never user controls):
- REVIEWS_ENABLED=false (default) -> nothing is fetched. Turn it on for demo caching.
- Cached product pages are free and always used. New (uncached) fetches stop once the quota log
  shows REVIEWS_BUDGET product-page searches (decisions.md budget: ~20).
- Only Shopping results carry the product-page token, so Lens-only candidates never get reviews.
- Any failure (quota, cache miss in DEMO_CACHED, network) only skips that product's reviews; the
  search itself still succeeds.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.app.config import get_settings
from backend.app.services import cache, serp
from ml.inference.reviews import score_reviews

log = logging.getLogger(__name__)

TRUST_K = 1.0  # prior weight of adjusted_rating (docs/decisions.md; confirmed 2026-12-03, TICKET-B15)
MAX_REVIEW_CHARS = 300  # top_reviews text is trimmed to this for the cards


def score(texts: list[str]) -> list[float]:
    """P(helpful) per review text, in [0, 1]."""
    return score_reviews(texts)


def _trust_from_weights(weights: list[float], ratings: list[float], adjusted_rating: float | None,
                        k: float) -> float | None:
    if not ratings or adjusted_rating is None:
        return None
    value = (sum(w * r for w, r in zip(weights, ratings)) + k * adjusted_rating) / (sum(weights) + k)
    return min(max(value, 0.0), 5.0)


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
    return _trust_from_weights(score(texts), ratings, adjusted_rating, k)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def parse_user_reviews(raw: dict[str, Any]) -> list[tuple[float, str]]:
    """product_results.user_reviews -> [(stars, text)]. Reviews without valid stars or text are dropped.

    Text is "<title>. <text>" when the review has a title that the text doesn't already start with.
    """
    product = raw.get("product_results") if isinstance(raw, dict) else None
    items = product.get("user_reviews") if isinstance(product, dict) else None
    out: list[tuple[float, str]] = []
    for r in items if isinstance(items, list) else []:
        if not isinstance(r, dict):
            continue
        try:
            stars = float(r.get("rating"))
        except (TypeError, ValueError):
            continue
        if not 0 <= stars <= 5:
            continue
        title = str(r.get("title") or "").strip()
        body = " ".join(str(r.get("text") or "").split())
        text = f"{title}. {body}" if title and body and not body.startswith(title) else (body or title)
        if text:
            out.append((stars, text))
    return out


def _trim(text: str, limit: int = MAX_REVIEW_CHARS) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return cut + "…"


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------
def pick_targets(cands: list[dict[str, Any]], lists: dict[str, Any], n: int) -> list[dict[str, Any]]:
    """The top `n` products that can get reviews: the #1 of best value, top rated and cheapest
    first, then the rest of those lists in order. Only candidates with a product-page token."""
    by_id = {c["id"]: c for c in cands}
    ordered: list[str] = []
    best, rated, cheap = lists.get("best_value", []), lists.get("top_rated", []), lists.get("top_cheapest", [])
    for i in range(max(len(best), len(rated), len(cheap))):
        for lst in (best, rated, cheap):
            if i < len(lst) and lst[i] not in ordered:
                ordered.append(lst[i])
    targets = [by_id[i] for i in ordered if i in by_id and by_id[i].get("_page_token")]
    return targets[:max(0, n)]


def _is_cached(page_token: str) -> bool:
    return cache.load(cache.cache_key(b"", serp.ENGINE_PRODUCT, page_token.strip())) is not None


def _fetch(page_token: str) -> tuple[list[tuple[float, str]], bool] | None:
    """(reviews, cached) for one product, or None if fetching failed (logged, never raised)."""
    meta: dict = {}
    try:
        raw = serp.product_search(page_token, meta=meta)
    except (serp.SerpError, ValueError) as e:
        log.info("reviews skipped for one product: %s", e)
        return None
    return parse_user_reviews(raw), bool(meta.get("cached"))


def enrich(cands: list[dict[str, Any]], lists: dict[str, Any]) -> dict[str, Any]:
    """Fill trust_rating / reviews_scanned / top_reviews on the top products, in place.

    `cands` are pipeline candidate dicts (with `adjusted_rating` already set and an optional
    `_page_token`); `lists` is ranking.top_k_lists output. Returns stats for logging/tests:
    {"products": n_with_reviews, "fetched": n_real_calls, "skipped": n_failed_or_over_budget}.
    """
    s = get_settings()
    stats = {"products": 0, "fetched": 0, "skipped": 0}
    if not s.REVIEWS_ENABLED or s.REVIEWS_TOP_N <= 0:
        return stats

    targets = pick_targets(cands, lists, s.REVIEWS_TOP_N)
    budget_left = max(0, s.REVIEWS_BUDGET - serp.quota_used().get(serp.ENGINE_PRODUCT, 0))
    allowed = []
    for c in targets:
        if _is_cached(c["_page_token"]):
            allowed.append(c)
        elif budget_left > 0:
            budget_left -= 1
            allowed.append(c)
        else:
            stats["skipped"] += 1
    if not allowed:
        return stats

    with ThreadPoolExecutor(max_workers=len(allowed)) as pool:
        results = list(pool.map(lambda c: _fetch(c["_page_token"]), allowed))

    for c, res in zip(allowed, results):
        if res is None:
            stats["skipped"] += 1
            continue
        reviews, was_cached = res
        stats["fetched"] += 0 if was_cached else 1
        if not reviews:
            continue
        ratings = [r for r, _ in reviews]
        texts = [t for _, t in reviews]
        weights = score(texts)
        trust = _trust_from_weights(weights, ratings, c.get("adjusted_rating"), TRUST_K)
        c["trust_rating"] = trust
        c["reviews_scanned"] = len(reviews) if trust is not None else None
        order = sorted(range(len(texts)), key=lambda i: (-weights[i], i))
        c["top_reviews"] = [_trim(texts[i]) for i in order[:max(0, s.REVIEWS_PER_CARD)]]
        stats["products"] += 1
    return stats
