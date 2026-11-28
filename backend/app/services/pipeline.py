"""pipeline.py

Owner: Stream C · Roadmap: Stage 4 (live /api/search), 4f (text refinement), 4g (cached mode)
Purpose: the live search pipeline, kept separate from the FastAPI route so it can be tested
without a web server:

    image -> detect -> crop -> Lens (serp.py, cached) -> Shopping on the top title + refinement
          -> fetch candidate images in parallel -> matcher scores + labels -> C7 ranking
          -> SearchResponse (contract C1)

Notes
- Candidates come from both Lens visual matches and Shopping results, de-duplicated by link.
- Only USD prices enter the ranking pool (suggestion 9). Other currencies are still shown.
- A used/refurbished condition from SerpApi goes into `description` (no contract change needed).
- A refinement on the same photo re-uses the cached Lens result, so it only costs a Shopping search.
- Reviews (trust_rating, top_reviews) are Stage 7e and stay empty for now.
"""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from backend.app.config import get_settings
from backend.app.schemas import Box, Candidate, SearchRequest, SearchResponse
from backend.app.services import detect, images, ranking, serp
from backend.app.services import matcher as matcher_service

log = logging.getLogger(__name__)

_CURRENCY = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY", "C$": "CAD", "A$": "AUD"}
_LABEL_ORDER = {"identical": 0, "similar": 1, "none": 2}
MAX_QUERY_CHARS = 100


def _currency(symbol_or_price: Any) -> str:
    s = str(symbol_or_price or "").strip()
    if not s:
        return "USD"
    if s.upper() in {"USD", "EUR", "GBP", "INR", "JPY", "CAD", "AUD"}:
        return s.upper()
    for sym in sorted(_CURRENCY, key=len, reverse=True):
        if s.startswith(sym):
            return _CURRENCY[sym]
    return s[:3].upper()


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _int(v: Any) -> int | None:
    f = _num(v)
    return int(f) if f is not None and f >= 0 else None


def _rating(v: Any) -> float | None:
    f = _num(v)
    return f if f is not None and 0 <= f <= 5 else None


def parse_lens(raw: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Lens visual_matches -> internal candidate dicts (plus `_urls` to fetch for matching)."""
    out = []
    for i, m in enumerate((raw.get("visual_matches") or [])[:limit]):
        link, image = m.get("link"), m.get("image") or m.get("thumbnail")
        if not link or not image or not m.get("title"):
            continue
        price = m.get("price") or {}
        out.append({
            "id": f"l{m.get('position', i + 1)}",
            "title": m["title"],
            "description": m.get("condition"),
            "price": _num(price.get("extracted_value")) if isinstance(price, dict) else None,
            "currency": _currency(price.get("currency") if isinstance(price, dict) else None),
            "rating": _rating(m.get("rating")),
            "review_count": _int(m.get("reviews")),
            "source": m.get("source") or "Unknown",
            "link": link,
            "image_url": image,
            "_urls": [m.get("image"), m.get("thumbnail")],
        })
    return out


def parse_shopping(raw: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Shopping shopping_results -> internal candidate dicts."""
    out = []
    for i, r in enumerate((raw.get("shopping_results") or [])[:limit]):
        link = r.get("product_link") or r.get("link")
        image = r.get("thumbnail") or r.get("serpapi_thumbnail")
        if not link or not image or not r.get("title"):
            continue
        cond = r.get("second_hand_condition")
        out.append({
            "id": f"s{r.get('position', i + 1)}",
            "title": r["title"],
            "description": f"Condition: {cond}" if cond else (r.get("snippet") or None),
            "price": _num(r.get("extracted_price")),
            "currency": _currency(r.get("price")),
            "rating": _rating(r.get("rating")),
            "review_count": _int(r.get("reviews")),
            "source": r.get("source") or "Unknown",
            "link": link,
            "image_url": image,
            "_urls": [r.get("thumbnail"), r.get("serpapi_thumbnail")],
        })
    return out


def _dedupe(cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for c in cands:
        if c["link"] in seen:
            continue
        seen.add(c["link"])
        out.append(c)
    return out


def shopping_query(lens_raw: dict[str, Any], text: str | None) -> str | None:
    """Top Lens title (+ the user's refinement text), or the text alone if Lens found nothing."""
    vm = lens_raw.get("visual_matches") or []
    title = (vm[0].get("title") or "") if vm else ""
    title = title[:MAX_QUERY_CHARS].rsplit(" ", 1)[0] if len(title) > MAX_QUERY_CHARS else title
    q = " ".join(p for p in (title, (text or "").strip()) if p)
    return q or None


def run_search(req: SearchRequest) -> SearchResponse:
    s = get_settings()
    timings: dict[str, float] = {}
    t_all = time.perf_counter()

    def lap(name: str, t0: float) -> None:
        timings[name] = round((time.perf_counter() - t0) * 1000, 1)

    # 1. Image in
    t0 = time.perf_counter()
    raw = images.decode_base64(req.image_base64) if req.image_base64 is not None else images.fetch_bytes(req.image_url)
    img = images.load_image(raw)
    lap("decode", t0)

    # 2. Detection + crop
    t0 = time.perf_counter()
    detections = detect.detect(img)
    selected: Box | None = req.box or (detections[0] if detections else None)
    crop = detect.crop_to_box(img, selected)
    lap("detect", t0)

    # 3. Lens (URL flow when there is no crop and we were given a URL, else upload the crop)
    t0 = time.perf_counter()
    metas: list[dict] = []
    lens_meta: dict = {}
    if selected is None and req.image_url is not None:
        lens_raw = serp.lens_search(image_url=req.image_url, meta=lens_meta)
        lens_key = req.image_url
    else:
        jpeg = images.to_jpeg(crop)
        lens_raw = serp.lens_search(image_bytes=jpeg, meta=lens_meta)
        lens_key = hashlib.sha256(jpeg).hexdigest()
    metas.append(lens_meta)
    lap("lens", t0)

    # 4. Shopping on the top title + refinement (4f)
    t0 = time.perf_counter()
    shop_raw: dict[str, Any] = {}
    q = shopping_query(lens_raw, req.text)
    if s.SHOPPING_ENABLED and q:
        shop_meta: dict = {}
        shop_raw = serp.shopping_search(q, meta=shop_meta)
        metas.append(shop_meta)
    lap("shopping", t0)

    cands = _dedupe(parse_lens(lens_raw, s.MAX_LENS_CANDIDATES)
                    + parse_shopping(shop_raw, s.MAX_SHOPPING_CANDIDATES))

    # 5. Match: fetch images in parallel, score against the crop
    t0 = time.perf_counter()
    scores, labels, n_failed = matcher_service.score_candidate_urls(crop, [c["_urls"] for c in cands])
    for c, sc, lab in zip(cands, scores, labels):
        c["match_score"], c["match_label"] = sc, lab
    lap("match", t0)
    if n_failed:
        log.info("%d of %d candidate images could not be fetched", n_failed, len(cands))

    # 6. Rank (C7) over USD-priced identical/similar candidates
    t0 = time.perf_counter()
    rank_in = [c for c in cands if c["currency"] == "USD"]
    lists = ranking.top_k_lists(rank_in)
    for c in cands:
        adj = lists["adjusted_rating"].get(c["id"])
        c["adjusted_rating"] = None if adj is None else min(max(adj, 0.0), 5.0)
    lap("rank", t0)

    cands.sort(key=lambda c: (_LABEL_ORDER[c["match_label"]], -c["match_score"]))
    candidates = [Candidate(**{k: v for k, v in c.items() if not k.startswith("_")}) for c in cands]
    timings["total"] = round((time.perf_counter() - t_all) * 1000, 1)

    qid = hashlib.sha256(f"{lens_key}|{(req.text or '').strip()}".encode()).hexdigest()[:16]
    return SearchResponse(
        query_id=qid,
        detections=detections,
        selected_box=selected,
        candidates=candidates,
        top_cheapest=lists["top_cheapest"],
        top_rated=lists["top_rated"],
        best_value=lists["best_value"],
        frontier=lists["frontier"],
        cached=all(m.get("cached") for m in metas),
        timings_ms=timings,
    )
