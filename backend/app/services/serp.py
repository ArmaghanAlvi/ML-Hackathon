"""serp.py

Owner: Stream C · Roadmap: Stage 4b (due Sun 11/29; Stream B needs it Tue 12/1)
Purpose: the ONLY place that calls SerpApi (Google Lens + Google Shopping).

Rules (see CLAUDE.md quota rule):
- Every call goes through cache.py: compute cache_key, return cache.load() on a hit, otherwise
  call SerpApi (httpx, with timeouts), cache.save() the RAW response, and return it.
- Every real call logs quota use (engine, key, timestamp) to <CACHE_DIR>/quota_log.jsonl.
- With DEMO_CACHED=true, never call the network: a cache miss raises CacheMiss.
- Tests must never reach this network path (they patch _http_get / _http_upload).

Cache keys (contract C4: sha256(image_bytes + engine + text)):
- Product page (reviews, 7e): empty image bytes, engine "google_immersive_product", text = page token.
- Lens, upload flow: the image bytes you pass in (before any re-encoding), engine "google_lens".
- Lens, URL flow:    the URL's UTF-8 bytes stand in for the image bytes.
- Shopping:          empty image bytes, engine "google_shopping", text = the full query string.

Lens upload flow: POST the image to SerpApi's Image API (max 500 KB, so we re-encode to JPEG
first), get an image_id, then run google_lens with image_id. Searches per new user query:
1 Lens + 1 Shopping (+ the upload). A text refinement on the same photo re-uses the cached Lens
result, so it costs only 1 Shopping search.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.config import get_settings
from backend.app.services import cache

SEARCH_URL = "https://serpapi.com/search.json"
UPLOAD_URL = "https://serpapi.com/image"
ENGINE_LENS = "google_lens"
ENGINE_SHOPPING = "google_shopping"
ENGINE_PRODUCT = "google_immersive_product"  # product page: rating breakdown + user_reviews
UPLOAD_MAX_BYTES = 450_000  # SerpApi limit is 500 KB; keep a margin

# SerpApi puts these in the "error" field when a search simply had no results. That is a
# valid (empty) answer, so it is cached instead of raised.
_NO_RESULT_ERRORS = ("hasn't returned any results", "has not returned any results", "no results")
_QUOTA_ERRORS = ("run out of searches", "out of searches", "plan searches", "rate limit")


class SerpError(RuntimeError):
    """SerpApi failed (network, HTTP error, or an error message in the JSON)."""


class QuotaExhausted(SerpError):
    """The SerpApi account is out of searches (or rate limited)."""


class CacheMiss(SerpError):
    """DEMO_CACHED=true and this query was never cached."""


class MissingKey(SerpError):
    """SERPAPI_KEY is not set."""


# ---------------------------------------------------------------------------
# HTTP layer (patched in tests; nothing else in the codebase calls SerpApi)
# ---------------------------------------------------------------------------
def _http_get(params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    import httpx

    timeout = httpx.Timeout(get_settings().SERPAPI_TIMEOUT_S, connect=5.0)
    try:
        r = httpx.get(SEARCH_URL, params=params, timeout=timeout)
    except httpx.HTTPError as e:
        raise SerpError(f"SerpApi request failed: {e}") from e
    try:
        body = r.json()
    except ValueError:
        body = {"error": r.text[:300]}
    return r.status_code, body


def _http_upload(jpeg: bytes, api_key: str) -> tuple[int, dict[str, Any]]:
    import httpx

    timeout = httpx.Timeout(get_settings().SERPAPI_TIMEOUT_S, connect=5.0)
    try:
        r = httpx.post(
            UPLOAD_URL,
            data={"api_key": api_key},
            files={"image": ("query.jpg", jpeg, "image/jpeg")},
            timeout=timeout,
        )
    except httpx.HTTPError as e:
        raise SerpError(f"SerpApi image upload failed: {e}") from e
    try:
        body = r.json()
    except ValueError:
        body = {"error": r.text[:300]}
    return r.status_code, body


# ---------------------------------------------------------------------------
# Quota log
# ---------------------------------------------------------------------------
def _quota_log_path() -> Path:
    return Path(get_settings().CACHE_DIR) / "quota_log.jsonl"


_LOG_LOCK = threading.Lock()  # review fetches run in parallel threads


def _log_call(engine: str, key: str, ok: bool, latency_ms: float, note: str = "") -> None:
    p = _quota_log_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "engine": engine,
        "key": key,
        "ok": ok,
        "latency_ms": round(latency_ms, 1),
    }
    if note:
        row["note"] = note
    with _LOG_LOCK, p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def quota_used() -> dict[str, int]:
    """Count of logged real (non-cached) calls per engine, from the quota log."""
    p = _quota_log_path()
    counts: dict[str, int] = {}
    if not p.is_file():
        return counts
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            engine = json.loads(line)["engine"]
        except (ValueError, KeyError):
            continue
        counts[engine] = counts.get(engine, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
def _api_key() -> str:
    key = get_settings().SERPAPI_KEY
    if not key:
        raise MissingKey("SERPAPI_KEY is not set (copy .env.example to .env and fill it in)")
    return key


def _check_body(status: int, body: dict[str, Any]) -> bool:
    """Raise on failures. Returns True if the body is a cacheable answer."""
    err = str(body.get("error") or "")
    low = err.lower()
    if status == 429 or any(s in low for s in _QUOTA_ERRORS):
        raise QuotaExhausted(err or "SerpApi rate limit / quota exhausted")
    if err and any(s in low for s in _NO_RESULT_ERRORS):
        return True
    if status >= 400 or err:
        raise SerpError(err or f"SerpApi HTTP {status}")
    return True


def _cached_search(key: str, engine: str, params: dict[str, Any], meta: dict | None,
                   prepare=None) -> dict[str, Any]:
    """Cache lookup, then (if allowed) a real call. `prepare()` may add params (e.g. image_id)."""
    hit = cache.load(key)
    if hit is not None:
        if meta is not None:
            meta["cached"] = True
        return hit
    if get_settings().DEMO_CACHED:
        raise CacheMiss(f"DEMO_CACHED is on and {engine} result {key[:12]}… is not cached")

    api_key = _api_key()
    if prepare is not None:
        params = {**params, **prepare(api_key)}
    params = {**params, "engine": engine, "api_key": api_key}

    t0 = time.perf_counter()
    try:
        status, body = _http_get(params)
        _check_body(status, body)
    except SerpError as e:
        _log_call(engine, key, ok=False, latency_ms=(time.perf_counter() - t0) * 1000, note=str(e)[:200])
        raise
    _log_call(engine, key, ok=True, latency_ms=(time.perf_counter() - t0) * 1000)
    cache.save(key, body)
    if meta is not None:
        meta["cached"] = False
    return body


def _shrink_for_upload(image_bytes: bytes) -> bytes:
    if len(image_bytes) <= UPLOAD_MAX_BYTES and image_bytes[:3] == b"\xff\xd8\xff":
        return image_bytes
    from backend.app.services.images import load_image, to_jpeg

    return to_jpeg(load_image(image_bytes), max_bytes=UPLOAD_MAX_BYTES)


def _upload(image_bytes: bytes, api_key: str) -> dict[str, Any]:
    jpeg = _shrink_for_upload(image_bytes)
    t0 = time.perf_counter()
    status, body = _http_upload(jpeg, api_key)
    image_id = body.get("image_id")
    ok = status < 400 and bool(image_id)
    _log_call("image_upload", "", ok=ok, latency_ms=(time.perf_counter() - t0) * 1000,
              note="" if ok else str(body.get("error", status))[:200])
    if not ok:
        _check_body(status, body)  # raises QuotaExhausted / SerpError when there is an error
        raise SerpError("SerpApi image upload returned no image_id")
    return {"image_id": image_id}


def lens_search(image_url: str | None = None, image_bytes: bytes | None = None,
                *, meta: dict | None = None) -> dict[str, Any]:
    """Google Lens visual search by URL or uploaded bytes. Returns the raw SerpApi JSON (cached, C4).

    Pass exactly one of `image_url` / `image_bytes`. If `meta` is a dict, meta["cached"] is set.
    """
    if (image_url is None) == (image_bytes is None):
        raise ValueError("pass exactly one of image_url or image_bytes")
    s = get_settings()
    params: dict[str, Any] = {"hl": s.SERP_HL, "country": s.SERP_GL}
    if image_url is not None:
        key = cache.cache_key(image_url.encode("utf-8"), ENGINE_LENS, None)
        return _cached_search(key, ENGINE_LENS, {**params, "url": image_url}, meta)
    key = cache.cache_key(image_bytes, ENGINE_LENS, None)
    return _cached_search(key, ENGINE_LENS, params, meta,
                          prepare=lambda api_key: _upload(image_bytes, api_key))


def shopping_search(query: str, *, meta: dict | None = None) -> dict[str, Any]:
    """Google Shopping search on the top match title (+ text refinement). Raw SerpApi JSON (cached, C4)."""
    query = " ".join(query.split())
    if not query:
        raise ValueError("empty shopping query")
    s = get_settings()
    key = cache.cache_key(b"", ENGINE_SHOPPING, query)
    return _cached_search(key, ENGINE_SHOPPING, {"q": query, "gl": s.SERP_GL, "hl": s.SERP_HL}, meta)


def product_search(page_token: str, *, meta: dict | None = None) -> dict[str, Any]:
    """Google Immersive Product page for one Shopping result (1 search). Raw SerpApi JSON (cached, C4).

    `page_token` is the Shopping result's `immersive_product_page_token`; it already encodes the
    country and language. Reviews are in product_results.user_reviews (one page, no pagination).
    Cache key: empty image bytes, engine "google_immersive_product", text = the page token.
    """
    page_token = (page_token or "").strip()
    if not page_token:
        raise ValueError("empty page_token")
    key = cache.cache_key(b"", ENGINE_PRODUCT, page_token)
    return _cached_search(key, ENGINE_PRODUCT, {"page_token": page_token}, meta)
