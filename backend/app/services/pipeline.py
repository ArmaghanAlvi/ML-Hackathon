"""pipeline.py

Owner: Stream C · Roadmap: Stage 4 (live /api/search), 4f (text refinement), 4g (cached mode),
4i (condition), 4j (text-only search), 7e (reviews)
Purpose: the live search pipeline, kept separate from the FastAPI route so it can be tested
without a web server. `run_search` picks the mode from the request:

  image mode: image -> detect (always >= 1 box; the user's box wins) -> crop
              -> Lens (serp.py, cached) -> Shopping on the top title + refinement
              -> fetch candidate images in parallel -> matcher scores + labels
              -> C7 ranking -> reviews for the top 2-3 -> SearchResponse(mode="image")
  text mode:  text, no image -> Shopping on the text (1 search) -> no matcher, match fields null
              -> C7 ranking on every USD-priced candidate -> reviews -> SearchResponse(mode="text")

Notes
- Candidates come from both Lens visual matches and Shopping results, de-duplicated by link.
- Only USD prices enter the ranking pool. Other currencies are still shown.
- `condition` comes from a structured SerpApi field, else title keywords (condition.py).
- A refinement on the same photo re-uses the cached Lens result, so it only costs a Shopping search.
- Text mode always uses Shopping (it is the only source); SHOPPING_ENABLED only gates the extra
  Shopping search in image mode.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time
from typing import Any

from backend.app.config import get_settings
from backend.app.schemas import Box, Candidate, SearchRequest, SearchResponse
from backend.app.services import condition, detect, images, ranking, reviews, serp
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


def _items(raw: Any, field: str) -> list[dict[str, Any]]:
    """raw[field] as a list of dicts, tolerating missing / malformed SerpApi bodies."""
    items = raw.get(field) if isinstance(raw, dict) else None
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


def parse_lens(raw: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Lens visual_matches -> internal candidate dicts (plus `_urls` to fetch for matching)."""
    out = []
    for i, m in enumerate(_items(raw, "visual_matches")[:limit]):
        link, image = m.get("link"), m.get("image") or m.get("thumbnail")
        if not link or not image or not m.get("title"):
            continue
        price = m.get("price") or {}
        out.append({
            "id": f"l{m.get('position', i + 1)}",
            "title": m["title"],
            "description": None,
            "condition": condition.infer_condition(m.get("condition"), m["title"]),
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
    for i, r in enumerate(_items(raw, "shopping_results")[:limit]):
        link = r.get("product_link") or r.get("link")
        image = r.get("thumbnail") or r.get("serpapi_thumbnail")
        if not link or not image or not r.get("title"):
            continue
        out.append({
            "id": f"s{r.get('position', i + 1)}",
            "title": r["title"],
            "description": r.get("snippet") or None,
            "condition": condition.infer_condition(r.get("second_hand_condition"), r["title"]),
            "price": _num(r.get("extracted_price")),
            "currency": _currency(r.get("price")),
            "rating": _rating(r.get("rating")),
            "review_count": _int(r.get("reviews")),
            "source": r.get("source") or "Unknown",
            "link": link,
            "image_url": image,
            "_urls": [r.get("thumbnail"), r.get("serpapi_thumbnail")],
            "_page_token": r.get("immersive_product_page_token"),  # for reviews (7e)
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


# Lens titles are page titles, not product names: cut off with "...", prefixed by the site
# ("Amazon.com: ..."), suffixed by a store ("... | Walmart") or padded with shop boilerplate
# ("Delivery or Pickup", "(1 each)"). Sending them as-is to Shopping gives worse results.
_ELLIPSIS = re.compile(r"\s*(?:\.{3,}|…)\s*$")
_SITE_PREFIX = re.compile(r"^\s*(?:[\w-]+\.)+(?:com|net|org|co|ca|uk|de|in|io|us)\s*[:|\-–—]\s*", re.I)
_STORE_SUFFIX = re.compile(
    r"\s+[|\-–—]\s+(?:[^|\-–—]*\.(?:com|net|org|co\.uk|ca)\b[^|\-–—]*|amazon|walmart|target|ebay|best buy|"
    r"etsy|temu|aliexpress|wayfair|kohl'?s|macy'?s|costco|newegg|home depot|lowe'?s)\s*$", re.I)
_NOISE = re.compile(
    r"\((?:\s*1\s*(?:each|ct|count)\s*)\)|\b(?:same day )?delivery or (?:pickup|drive up)\b|"
    r"\bdelivery or\b|\bfree shipping\b|\bbuy online\b|\bshop now\b|\bon sale\b|\bbest price\b", re.I)
_ARTICLE = re.compile(r"^\s*(?:the\s+)?(?:best|top\s+\d+)\b|\breview(?:s|ed)?\b|\s+vs\.?\s+|^\s*how\s+to\b|\?\s*$", re.I)
MAX_QUERY_WORDS = 12


def clean_title(title: str | None) -> str:
    """Turn a Lens page title into a Shopping query: drop the ellipsis, site prefix, store suffix and
    shop boilerplate, then keep at most MAX_QUERY_WORDS words."""
    t = " ".join(str(title or "").split())
    t = _ELLIPSIS.sub("", t)
    t = _SITE_PREFIX.sub("", t)
    for _ in range(2):  # "Product | Walmart.com | Free shipping" style chains
        t = _STORE_SUFFIX.sub("", t)
    t = _NOISE.sub(" ", t)
    t = " ".join(t.split()).strip(" -–—|:,;.")
    words = t.split()
    return " ".join(words[:MAX_QUERY_WORDS])


def shopping_query(lens_raw: dict[str, Any], text: str | None) -> str | None:
    """Cleaned title of the top Lens match (+ the user's refinement text), or the text alone if
    Lens found nothing usable. Lens's #1 is the closest visual match, so it is used unless it is
    an article ("The Best mouse for gaming...", "X vs Y", "... review"); then the next of the top 3.
    (Preferring a priced listing was tried on the 1a photos and picked worse, more generic titles.)"""
    vm = [m for m in _items(lens_raw, "visual_matches") if m.get("title")]
    best = next((m for m in vm[:3] if not _ARTICLE.search(m["title"])), vm[0] if vm else None)
    title = clean_title(best.get("title")) if best else ""
    title = title[:MAX_QUERY_CHARS].rsplit(" ", 1)[0] if len(title) > MAX_QUERY_CHARS else title
    q = " ".join(p for p in (title, " ".join((text or "").split())) if p)
    return q or None


class _Timer:
    def __init__(self) -> None:
        self.timings: dict[str, float] = {}
        self._t_all = time.perf_counter()
        self._t0 = self._t_all

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self.timings[name] = round((now - self._t0) * 1000, 1)
        self._t0 = now

    def done(self) -> dict[str, float]:
        self.timings["total"] = round((time.perf_counter() - self._t_all) * 1000, 1)
        return self.timings


def _rank(cands: list[dict[str, Any]]) -> dict[str, Any]:
    """C7 over USD candidates (the label filter lives in ranking.py; text mode has no labels),
    and write adjusted_rating onto every candidate."""
    lists = ranking.top_k_lists([c for c in cands if c["currency"] == "USD"])
    for c in cands:
        adj = lists["adjusted_rating"].get(c["id"])
        c["adjusted_rating"] = None if adj is None else min(max(adj, 0.0), 5.0)
    return lists


def _response(*, mode: str, query_id: str, cands: list[dict[str, Any]], lists: dict[str, Any],
              metas: list[dict], timer: _Timer, detections: list[Box] | None = None,
              selected: Box | None = None) -> SearchResponse:
    candidates = [Candidate(**{k: v for k, v in c.items() if not k.startswith("_")}) for c in cands]
    return SearchResponse(
        query_id=query_id,
        detections=detections or [],
        selected_box=selected,
        candidates=candidates,
        top_cheapest=lists["top_cheapest"],
        top_rated=lists["top_rated"],
        best_value=lists["best_value"],
        frontier=lists["frontier"],
        cached=bool(metas) and all(m.get("cached") for m in metas),
        timings_ms=timer.done(),
        mode=mode,
    )


def _enrich_reviews(cands: list[dict[str, Any]], lists: dict[str, Any], timer: _Timer) -> None:
    stats = reviews.enrich(cands, lists)
    timer.lap("reviews")
    if stats["skipped"]:
        log.info("reviews: %s", stats)


def run_search(req: SearchRequest) -> SearchResponse:
    """Run the live pipeline; text-only requests (no image) go to text mode."""
    if req.image_base64 is None and req.image_url is None:
        return run_text_search(req)
    return run_image_search(req)


def run_text_search(req: SearchRequest) -> SearchResponse:
    """Stage 4j: Shopping on the text only. No detection, Lens or matcher; match fields stay null."""
    s = get_settings()
    timer = _Timer()
    q = " ".join((req.text or "").split())
    if not q:
        raise ValueError("text-only search needs non-blank text")  # SearchRequest already enforces this

    meta: dict = {}
    shop_raw = serp.shopping_search(q, meta=meta)
    timer.lap("shopping")

    cands = _dedupe(parse_shopping(shop_raw, s.MAX_SHOPPING_CANDIDATES))
    for c in cands:
        c["match_label"], c["match_score"] = None, None
    lists = _rank(cands)
    timer.lap("rank")
    _enrich_reviews(cands, lists, timer)

    qid = hashlib.sha256(f"text|{q}".encode()).hexdigest()[:16]
    return _response(mode="text", query_id=qid, cands=cands, lists=lists, metas=[meta], timer=timer)


def run_image_search(req: SearchRequest) -> SearchResponse:
    s = get_settings()
    timer = _Timer()

    # 1. Image in
    raw = images.decode_base64(req.image_base64) if req.image_base64 is not None else images.fetch_bytes(req.image_url)
    img = images.load_image(raw)
    timer.lap("decode")

    # 2. Detection (always >= 1 box) + crop; the user's adjusted box overrides the detector
    detections = detect.detect(img)
    selected: Box = req.box or detections[0]
    crop = detect.crop_to_box(img, selected)
    timer.lap("detect")

    # 3. Lens: URL flow when the crop is the whole image and we were given a URL, else upload the crop
    metas: list[dict] = []
    lens_meta: dict = {}
    if detect.covers_whole_image(selected) and req.image_url is not None:
        lens_raw = serp.lens_search(image_url=req.image_url, meta=lens_meta)
        lens_key = req.image_url
    else:
        jpeg = images.to_jpeg(crop)
        lens_raw = serp.lens_search(image_bytes=jpeg, meta=lens_meta)
        lens_key = hashlib.sha256(jpeg).hexdigest()
    metas.append(lens_meta)
    timer.lap("lens")

    # 4. Shopping on the top title + refinement (4f)
    shop_raw: dict[str, Any] = {}
    q = shopping_query(lens_raw, req.text)
    if s.SHOPPING_ENABLED and q:
        shop_meta: dict = {}
        shop_raw = serp.shopping_search(q, meta=shop_meta)
        metas.append(shop_meta)
    timer.lap("shopping")

    cands = _dedupe(parse_lens(lens_raw, s.MAX_LENS_CANDIDATES)
                    + parse_shopping(shop_raw, s.MAX_SHOPPING_CANDIDATES))

    # 5. Match: fetch images in parallel, score against the crop
    scores, labels, n_failed = matcher_service.score_candidate_urls(crop, [c["_urls"] for c in cands])
    for c, sc, lab in zip(cands, scores, labels):
        c["match_score"], c["match_label"] = sc, lab
    timer.lap("match")
    if n_failed:
        log.info("%d of %d candidate images could not be fetched", n_failed, len(cands))

    # 6. Rank (C7) over USD-priced identical/similar candidates, then reviews for the top products
    lists = _rank(cands)
    timer.lap("rank")
    _enrich_reviews(cands, lists, timer)

    cands.sort(key=lambda c: (_LABEL_ORDER[c["match_label"]], -c["match_score"]))
    qid = hashlib.sha256(f"{lens_key}|{(req.text or '').strip()}".encode()).hexdigest()[:16]
    return _response(mode="image", query_id=qid, cands=cands, lists=lists, metas=metas, timer=timer,
                     detections=detections, selected=selected)
