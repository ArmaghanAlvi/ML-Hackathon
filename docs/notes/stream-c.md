# Stream C notes

## How it works (plain language)
- **One request, one pipeline.** `POST /api/search` → `backend/app/services/pipeline.py::run_search`.
  No image + text → **text mode** (below). Otherwise **image mode**:
  1. Read the photo (base64 or a URL), fix phone rotation (EXIF).
  2. `detect.py` always returns at least one box: YOLO boxes if `DETECTOR=yolo` finds any, else one
     "whole image" box. The user's adjusted box overrides it. We crop with 5% padding.
  3. `serp.py` sends the crop to **Google Lens** (upload flow: we shrink it under SerpApi's 500 KB limit, upload, get an `image_id`, then search).
  4. We take Lens's top title, add the user's refinement text ("yellow version"), and search **Google Shopping**.
  5. Candidates from both lists are merged and de-duplicated by link.
  6. `images.py` downloads every candidate image **in parallel** (full-size first, thumbnail if that fails).
  7. Stream A's matcher scores each image against our crop → `identical / similar / none`.
  8. `ranking.py` (contract C7) builds the three top-3 lists from identical/similar USD-priced items.
  9. Reviews (if `REVIEWS_ENABLED`): for the top 3 products, fetch one page of reviews, score each review's
     helpfulness with B's model, and set `trust_rating`, `reviews_scanned` and `top_reviews`.
- **Text mode (4j).** Text with no photo → one Shopping search on the text. No detector, Lens or matcher, so
  `match_label`/`match_score` are null and `mode` is `"text"`. Ranking uses every USD-priced result. Reviews work the same.
- **Condition (4i).** `condition.py`: a structured SerpApi field first (Shopping `second_hand_condition`), then title
  keywords (Renewed/Refurbished → refurbished; Used/Pre-owned/Open box/Like new → used), else null. We never guess
  "new" from a title ("New Balance"), and "can be used for hiking" doesn't count as used.
- **Reviews (7e).** `reviews.py`: candidates = the #1 of best value, top rated and cheapest first, then the rest of
  those lists; only Shopping results have the product-page token. Each product page = 1 search (`google_immersive_product`),
  cached. trust = (Σ hᵢ·rᵢ + 1·adjusted_rating) / (Σ hᵢ + 1) (k = 1 from decisions.md). Cards show the 3 most helpful reviews.
  Safety: off by default, cached pages are free, new fetches stop after `REVIEWS_BUDGET` (20) logged product searches,
  and any review failure just leaves those fields empty (the search still works).
- **Caching protects our quota.** Every SerpApi answer is saved raw to `backend/app/cache/<sha256>.json`
  (contract C4). Asking the same thing twice costs 0 searches. Candidate images are cached on disk too.
- **Cached demo mode.** `DEMO_CACHED=true` → never touch the network. If a query or image wasn't cached,
  the API returns `503 cache_miss` instead of hanging. Run every demo object once live, then flip it on.
- **Refinements are cheap.** Same photo + new text reuses the cached Lens result; only Shopping is re-run (1 search).
- **Quota log.** Every real call is appended to `backend/app/cache/quota_log.jsonl`; `GET /api/quota` shows the counts.
- **Safe URL fetching.** Only http(s); private/local addresses are blocked (re-checked on redirects);
  5 s timeout and an 8 MB cap per image, so a user-supplied URL can't make the server read internal services.

## Key decisions
- Cache keys: Lens upload = sha256(crop JPEG bytes + "google_lens"); Lens URL = the URL's bytes stand in for
  image bytes; Shopping = sha256("" + "google_shopping" + query text).
- Searches per new query: 1 Lens + 1 Shopping (+ 1 upload, which may or may not count; check on the SerpApi dashboard).
- Only USD prices enter the ranking pool. Other currencies are shown but not ranked.
- A candidate whose image can't be downloaded gets score 0 / `none` (shown, never ranked).
- `condition` is its own field now (C12); `description` holds the Shopping snippet only.
- `reviews_scanned` is set only when `trust_rating` is (the contract says "reviews fed to trust_rating").
- Ranking interpretations (ties, null ratings, median) are listed in `_interpretations` at the top of
  `shared/ranking_test_vectors.json` (and in `docs/contracts.md` C7).
- Matcher backend comes from settings (`MATCHER_BACKEND`), passed explicitly to `Matcher.load` because pydantic-settings doesn't export `.env` to `os.environ`.

## Decided at CP1 (Sat 11/28)
1. **Ranking test vectors** approved and moved to `shared/ranking_test_vectors.json` (12 cases; D matches them in `ranking.ts`).
2. **Error codes** added to `docs/contracts.md` C1: `400 bad_image`, `501 not_implemented`, `502 upstream_error`,
   `503 cache_miss` / `quota_exhausted` / `no_api_key`; body `{"detail": {"code", "message"}}`.
3. **Detection:** the app always shows an automatic, adjustable box; the detector is picked by the Stage 1b test; 5% crop padding.
4. **Price-outlier rule** deferred to CP2.
5. **`condition` and `reviews_scanned`** added to C1 (suggestions are computed in the browser, so no field for them).

## Done Fri 12/4
- C5 always-a-box, C12 `condition`, C13 text-only search, C9 reviews integration (k = 1). Tests in
  `test_condition.py`, `test_reviews_service.py`, `test_pipeline.py`, `test_detect.py`, `test_search_mock.py`.

## Tell the team
- `docs/contracts.md` C1 still lists `501 not_implemented` for text-only search. The backend no longer returns it;
  the row can be deleted in the next contract PR (doc only, no shape change).
- Shrihan: the fallback box has label "whole image" and score 1.0. The overlay may want to hide the % for it.
- The mock's c1 `trust_rating` 4.48 was computed with k = 3; the live app uses k = 1.

## Not done yet (later Stream C work)
- Stage 1a/1b runs: need your SerpApi key and photos (see "How to run" below). Put the numbers in decisions.md.
- 4h hosting: `make serve` already serves the built frontend; tunnel: `cloudflared tunnel --url http://localhost:8000`.
  HF Space backup still to do.
- 9a: run every demo object (and planned refinements / text queries) once live with `REVIEWS_ENABLED=true`, then
  flip `DEMO_CACHED=true` and run them again to prove they work offline.

## How to run
```bash
cp .env.example .env          # put SERPAPI_KEY in .env
make test                      # all offline
python backend/scripts/spike_serp.py --image-file photo1.jpg --image-file photo2.jpg --out backend/scripts/spike_results.json
USE_MOCK_RESPONSE=false make dev-backend
curl -s localhost:8000/api/search -H 'content-type: application/json' \
  -d "{\"image_base64\": \"$(base64 -w0 photo1.jpg)\"}" | head -c 600
```

## What I'd say if a judge asks…
- *"How do you avoid burning your API quota?"* Every response is cached by image hash + engine + text; repeats are free,
  refinements reuse the Lens result, and we log every real call.
- *"What if the Wi-Fi dies?"* `DEMO_CACHED=true` serves everything from disk, including candidate images.
- *"Why not just trust Google Lens's order?"* Lens returns look-alikes. Our matcher re-scores each candidate's
  full-size image against the user's crop and labels it identical/similar/none, and only those feed the rankings.
- *"Why is a 4.6 ranked below a 4.4?"* Bayesian average: a 4.6 from 5 reviews is pulled toward the pool mean more than
  a 4.4 from 5,000 reviews.
- *"What does trust rating add?"* It weights each review's stars by how helpful our review model thinks it is, then
  blends in the Bayesian rating (k = 1) so a product with two reviews can't swing wildly.
- *"How do you know an item is refurbished?"* Google's structured condition field first, then title keywords; we leave
  it blank rather than guess "new".
- *"Is it safe to fetch arbitrary URLs?"* http(s) only, private/local IPs blocked on every redirect, timeouts and size caps.
