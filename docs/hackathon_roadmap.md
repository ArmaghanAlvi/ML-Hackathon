# SnapShop — Project Roadmap (Image → Product Comparison App)

**Demo day:** Tuesday, Dec 8, 7pm, Phy 4221. 5 minutes per team.
**Team:** 4 people, split into Streams A–D (see `docs/hackathon_streams.md`).

## Goal
Build **SnapShop**, a phone-friendly web app that helps budget-conscious shoppers (especially students) find the best deal on a product in an oversaturated, overpriced market.
- **Input:** a photo, screenshot or image URL. The app boxes the product automatically, the user can adjust the box, and it pulls matching products from the internet.
- **Labels:** a model the team trains sorts those results into **Identical**, **Similar**, or **Not a match**.
- **Ranking:** the app ranks the matches into **Cheapest**, **Top rated** (adjusted for review count) and **Best value** (price-vs-rating frontier). Shoppers can then filter and sort the results.
- **Text-only search:** a secondary mode for people who know a product name but have no picture.
- **Evidence:** a trained product-matching model, compared against two baselines on held-out data and on a test set of real photos the team labels by hand.
- **Planned extras:** a review-helpfulness model and an XGBoost re-ranker.
- **Close-out:** a rehearsed 5-minute demo, with cached and video backups.

---

## Decisions locked at CP1 (Sat 11/28)
These go into `docs/decisions.md` (and the contract files where marked) through **one** PR approved by everyone. Stage text below already reflects them.

| # | Decision | Locked choice | Main effects |
|---|---|---|---|
| 1 | Target user & problem | Budget-conscious shoppers (especially students) who see a product in person or online and want the same item at the best price. Problem: an oversaturated, overpriced market where Lens mixes look-alikes with exact matches and doesn't rank by price or trustworthy ratings. | Problem & impact slide (10a), Q&A |
| 2 | Categories | **Home & Kitchen, Cell Phones & Accessories, Sports & Outdoors, Office Products.** Fallback: drop Office Products if A's data test (1c) is slow. | A's catalog (2a), B's review data (7a) and photo set (6a), demo objects |
| 3 | Demo objects | **3–5 items the team owns** from those categories (e.g. phone case, spatula, pen, water bottle), plus **2–3 online images of branded products** used through the image-URL input. Online images are demo-only and stay out of the real-photo evaluation. | 6a, 9a, 10b |
| 4 | Name | **SnapShop** | README, API title, PWA manifest, slides |
| 5 | SerpApi | **Free tier** (250 searches/month, 50/hour), used conservatively under the budget in 0b. Switch to Starter ($25, 1,000/month) only if the reserve runs out. | 1a, 4b, 6b, 7e, 9a |
| 6 | HF matcher repo | **Public** (no token needed on the demo laptop or HF Space) | 3d, 4d |
| 7 | Detection | The app **always shows an automatic box that the user can move and resize**; if nothing is detected, a whole-image box. 1b only picks which detector (YOLO26 vs. YOLOE). Crop padding 5%. | 1b, 4c, 5c; 6b uses the hand-drawn `query_box` with the same padding |
| 8 | Stream A tripwire | If the catalog and split files aren't on GitHub by **Sun 11/29 evening**, C takes over 2a–2c and A focuses on Stage 3. | Stages 2–3 |
| 9 | Stream C's patch | A Claude Code pass cleans up `backend/stream-c-backend.patch` and applies it as real files on `stream/c-backend` (run by C, or with C's agreement); the `.patch` file is deleted. | 4b–4g, B's 6b |
| 10 | Stub matcher | **Zero-shot SigLIP 2** behind `Matcher.score`, selected with `MATCHER_BACKEND=histogram\|siglip` (default `histogram`). Only the serving machine and the HF Space install torch now; imports stay lazy and CI stays torch-free. | 3a, 4d, 6e baselines, `CLAUDE.md` / `AGENTS.md` §5 |
| 11 | Ranking test vectors | Stream C's 12 proposed cases and their interpretation rules are approved and copied into `shared/ranking_test_vectors.json`; the rules are added to C7. m = pool median review count (min 1), C = pool mean rating, w = 0.5. | 4e, 5e, 5h |
| 12 | Price-outlier rule | **Deferred.** Decide at CP2 after seeing real results for the demo objects. | 4e, 5h |
| 13 | Error codes | Adopted into C1: `400 bad_image`, `503 cache_miss`, `503 quota_exhausted`, `503 no_api_key`, `502 upstream_error`; body `{"detail": {"code", "message"}}` (plus `422` invalid body, `501` not implemented). | 4a, 5f |
| 14 | Results UX (Stream D) | Docked, editable inputs with an explicit "Search again"; Items tab; client-side filter & sort menu; Suggestions tab as a stretch. "Reviews scanned" is a fixed server setting, not a user control; no per-page selector. | 5b–5i, 9f |
| 15 | `trust_rating` | Draft formula with a prior: `(Σ hᵢ·rᵢ + k·adjusted_rating) / (Σ hᵢ + k)`, k = 3. Fallback: the review model only picks the reviews shown on cards. | 7e |
| 16 | "Identical" definition | Same model, any color/size/pack (same `parent_asin`). Agreed with Stream A. | 6c, 2d |
| + | Text-only search | Supplementary mode, built after CP2: text and no image → Shopping only, no matcher, results marked "not visually verified". | 4j, 5i, C1 |

**Contract changes in that one PR:**
- **C1:**
  - `SearchRequest` accepts at most one image, and needs text if there's no image.
  - The response gains `mode: "image" | "text"`.
  - `match_label` / `match_score` become nullable (null only in text mode).
  - `Candidate` gains optional `condition: "new" | "used" | "refurbished" | null` and `reviews_scanned: int | null`.
  - The error codes above are added.
- **C2:** the day-one stub is zero-shot SigLIP behind `MATCHER_BACKEND`; scores are mapped to [0, 1] with (s + 1) / 2.
- **C7:** the approved vectors and rules, plus the text-mode pool rule (4j).
- **`CLAUDE.md` and `AGENTS.md` §5:** the backend may import torch/transformers/ultralytics **lazily** when `MATCHER_BACKEND=siglip` or `DETECTOR=yolo`. Tests and CI never need them.

---

## Timeline at a glance

| Dates | Stages | Checkpoint |
|---|---|---|
| Wed 11/25 – Thu 11/26 (Thanksgiving) | 0 Kickoff & setup | — |
| Fri 11/27 – Sat 11/28 | 1 Feasibility tests. Start 2 and 5. Lock decisions and open the contract PR | **CP1:** APIs, detector and data confirmed, or a fallback chosen; decisions above locked |
| Sat 11/28 – Mon 11/30 | 2 Matching dataset | **Sun 11/29 evening tripwire:** catalog and split files on GitHub, or C takes over 2a–2c |
| Sun 11/29 – Wed 12/2 | 3 Matcher training, 4 Backend, 5 Frontend, 7 Reviews (start) | **CP2 (Wed 12/2):** an end-to-end pipeline that works, however rough; decide the price-outlier rule and which stretch goal D starts |
| Sat 11/28 – Fri 12/4 | 6 Real-photo evaluation (photos early, labeling later) | **CP3 (Fri 12/4):** real-photo evaluation numbers in, stretch goals decided |
| Thu 12/3 – Sat 12/5 | 8 Re-ranker (optional), 9 Integration & polish, text-only search (4j, 5i) | — |
| Sat 12/5 – Mon 12/7 | 10 Demo prep | **CP4 (Sun 12/6 evening):** code freeze |
| Tue 12/8 | Demo, 7pm | — |

**Dependency chain:**
- Stage 0d (API contract) → Stages 4 and 5 can run in parallel.
- Stage 2 → 3 → 6e.
- Stage 6a (photos + locked split) → 6b.
- Stage 1a → 4b → 6b.
- Stage 6c labels → 6e and 8.
- Stage 4i (`condition` field) → 5h (condition filter).

---

## Proposed repo layout (referenced throughout)

```
README.md
CLAUDE.md, AGENTS.md          # agent rules (Claude Code / Codex); keep the two in sync
.env.example                  # SERPAPI_KEY, DEMO_CACHED, MATCHER_BACKEND, DETECTOR, etc.
docs/
  decisions.md                # every locked decision + fallback chosen
  contracts.md                # C1–C7
  rubric_checklist.md         # rubric line → deliverable → owner
  data_card.md                # dataset counts, splits, known issues
  evaluation.md               # all results, charts, error analysis
  notes/stream-{a,b,c,d}.md   # plain-language "how it works" + Q&A notes
shared/
  mocks/search_response.json  # canonical C1 example (backend and frontend both read it)
  ranking_test_vectors.json   # C7 test vectors
ml/
  data/                       # gitignored: raw metadata, images, embeddings
  artifacts/                  # thresholds.json, metrics/*.json, figures/*.png (weights on HF Hub)
  inference/                  # matcher.py (C2), reviews.py (C3)
  notebooks/                  # 01_explore … 07_reranker
  src/                        # build_catalog.py, dedupe.py, make_splits.py, make_pairs.py,
                              # embed.py, train_head.py, thresholds.py, eval_offline.py,
                              # eval_live.py, reviews_prepare.py, train_reviews.py, train_reranker.py
labeling/
  queries/                    # real photos (EXIF stripped) + manifest.csv (incl. object_id, query_box)
  lens_cache/                 # raw Lens responses for labeled photos
  lens_cache/images/          # gitignored: local copies of candidate images
  candidates.csv              # one row per Lens candidate; joins labels.csv on photo_id + candidate_pos
  guidelines.md
  prepare_queries.py          # resize, strip EXIF, write manifest rows
  collect_candidates.py       # Lens via serp.py → lens_cache + candidates.csv + images
  label_tool.py               # tiny Streamlit labeler (blind, shuffled)
  labels.csv
backend/
  app/main.py                 # FastAPI app; also serves the built frontend
  app/schemas.py              # request/response models (the API contract)
  app/routes/search.py
  app/services/{detect,serp,cache,images,matcher,pipeline,ranking,reviews}.py
  app/cache/                  # disk cache of API responses (+ quota_log.jsonl)
  tests/
  requirements.txt, requirements-models.txt
frontend/
  src/{App.tsx, api/client.ts, types/api.ts}
  src/lib/{ranking.ts, filters.ts, suggestions.ts}
  src/pages/{Home,Results,Camera}.tsx
  src/components/{ImageInput,SearchBar,DetectionOverlay,PipelineAnimation,ProductCard,
                  TopThreeList,ValueScatter,FilterMenu,SuggestionsTab}.tsx
demo/
  script.md, objects.md, qa_prep.md, backup_video.mp4
```

---

## Stage 0 — Kickoff & setup (Wed 11/25 – Thu 11/26; decisions locked Sat 11/28)
**Why this stage:** Four people working in parallel need shared decisions, a shared repo, and an agreed API shape. Without those, the first few days go to rework.

- **0a. Lock decisions.** Target user, categories, demo objects and project name (see the CP1 table). Record them in `docs/decisions.md`, together with the evaluation plan (the metrics and split rules in 6d, 6e and 7d) written before any results exist.
  - **Demo objects:** 3–5 owned items from the four categories, plus 2–3 online images of branded products.
  - *Why:* the categories decide which data you download, and the demo objects decide what you test against all week.
- **0b. Accounts & keys.** SerpApi on the **free tier** (250 searches/month, 50/hour), Colab/Kaggle, a GitHub repo, and a **public** Hugging Face repo for weights. Create `.env.example`.
  - **Search budget (free tier):**

    | Use | Searches |
    |---|---|
    | Stage 1a test (5 objects) | ~15 |
    | Real-photo candidates (6b, Lens only) | ~50, spread over at least 2 sittings (50/hour cap) |
    | Demo caching (9a) | ~40 |
    | Development & integration | ~80 |
    | Review fetching (7e) | ~20, only if quota remains |
    | Reserve | ~45 (about 18%) |

  - **Rules:**
    - Develop on mocks and the cache, with `SHOPPING_ENABLED=false` while developing (halves the cost of a query).
    - Never auto-search from the UI.
    - C posts the remaining count from the quota log at each daily check-in.
    - Check the monthly reset date on the SerpApi dashboard. If the reserve is gone before CP3, switch to Starter ($25, 1,000/month) for the final week.
  - *Why:* every later stage needs these, and quota decisions affect how carefully you cache.
- **0c. Repo skeleton & conventions.** Create the layout above, plus a `.gitignore` covering `ml/data/`, large artifacts and `.env`. Agree on a branch and PR habit and write a README with setup steps. Keep the agent rules in `CLAUDE.md` and `AGENTS.md` identical.
  *Why:* this avoids merge chaos and keeps large binaries out of git.
- **0d. API contract + mocks.** Define `POST /api/search` in `backend/app/schemas.py`, mirrored in `frontend/src/types/api.ts`, with a canonical example in `shared/mocks/search_response.json`.
  - **Request:** image (base64 or URL) and/or text, optional selected box. At most one image; text is required when there is no image (text-only mode, 4j).
  - **Response:**
    - Search info: `mode`, detections.
    - Candidates: title, price, rating, review count, adjusted rating, trust rating, `reviews_scanned`, `condition`, source, link, image, match label, match score.
    - Lists: the three top-3 lists and the frontier.
    - Errors: C1 error codes.
  - The CP1 changes land in one contract PR (see above).
  *Why:* the frontend can then be built and polished before the backend works. This is the main thing that lets four people work in parallel.
- **0e. Rubric checklist.** In `docs/rubric_checklist.md`, map each rubric line to a concrete deliverable.
  *Why:* it keeps the 55 points for rigor and results visible all week, not just the 10 for the app.

**Done when:** everyone can clone, install and run an empty backend and frontend, the mock JSON is agreed, and the CP1 decisions and contract PR are merged.

---

## Stage 1 — Feasibility tests (Fri 11/27 – Sat 11/28)
**Why this stage:** Test the three biggest unknowns with throwaway scripts before building on them.

- **1a. SerpApi test.** In `backend/scripts/spike_serp.py`, run Google Lens on 5 demo-object images, using both an image URL and the upload flow (Image API → `image_id`, which expires after 10 minutes). Then run Google Shopping on the top match's title.
  - Record latency, how often rating, review count and **condition** (new/used/refurbished) are present, how many results come back, and how many searches one user query costs.
  - Save the raw JSON to the cache.
  - Budget: about 15 searches.
  *Why:* the product depends on this. It also tells you how many searches each query costs, whether Shopping is needed for ratings, and whether the condition filter (5h) has data to work with.
- **1b. Detector test.** Run YOLO26 (COCO classes) and YOLOE (open-vocabulary, e.g. the prompt "product") on 10 demo photos, and pick the one that boxes the product most reliably.
  - The UX is fixed either way: an automatic box the user can adjust, falling back to a whole-image box when nothing is detected.
  *Why:* many products aren't in COCO's classes, so the open-vocabulary model may box them better.
- **1c. Amazon data test.** Load the metadata for one of the four categories from Amazon Reviews 2023 and check images per product, price coverage, and image download speed.
  *Why:* this tells you how big a dataset you can realistically build, and whether to drop Office Products.
- **1d. Go/no-go (CP1).** Record outcomes and fallbacks in `docs/decisions.md`.
  - **Fallbacks:** eBay `search_by_image` if SerpApi results are poor, the whole-image box if the detector is poor, three categories if downloads are slow.
  *Why:* this is the last cheap moment to change direction.

**Done when:** you have saved API responses for 5 objects, a chosen detector, and a confirmed data plan.

---

## Stage 2 — Matching dataset (Sat 11/28 – Mon 11/30)
**Why this stage:** The trained model is only as clean as its data, and most leakage risk lives here.

**Tripwire (Sun 11/29 evening):** if the catalog and split files aren't on GitHub, C takes over 2a–2c and A moves to Stage 3.

- **2a. Build the catalog.** `ml/src/build_catalog.py` filters Home & Kitchen, Cell Phones & Accessories, Sports & Outdoors and Office Products to products with at least 2 images and a title. It then samples about 5–10k products, spread evenly across the categories (about 1.2–2.5k each).
  *Why:* products with several images give you positive pairs, and an even spread keeps enough near-duplicates in each category for hard-negative mining.
- **2b. Download images.** Resize to about 384px, download in parallel at a polite rate, and make the script able to resume.
  *Why:* this is fast to train on and won't get blocked or lose progress.
- **2c. Remove duplicates and split.** `ml/src/dedupe.py` uses perceptual hashes to find duplicate images across products, and `ml/src/make_splits.py` splits by `parent_asin` into 70/15/15. Duplicate groups must not cross splits.
  *Why:* this is the core no-leakage guarantee. Sellers reuse the same stock photos, which would otherwise leak test answers into training.
- **2d. Pair generation.** `ml/src/make_pairs.py` builds positives (same `parent_asin`, so color variants count as the same product, matching the labeling guidelines) and random negatives now. Hard negatives get added after 3c.
  *Why:* random negatives are too easy on their own. Hard ones are what teach the model.
- **2e. Data card.** In `docs/data_card.md`, record counts per split and category, how many duplicates were removed, and known issues (studio photos vs. real photos).
  *Why:* rigor evidence, and it gives you something to point to when judges ask about the data.

**Done when:** you have split files, a pairs file, a local image folder and the data card, with a verified zero overlap of products and duplicate groups between splits.

---

## Stage 3 — Baselines & matcher training (Sun 11/29 – Wed 12/2)
**Why this stage:** This is the main model, and it's what the 35 rigor points rest on.

- **3a. Embeddings and the stub matcher.** `ml/src/embed.py` computes ResNet-50 and SigLIP 2 embeddings for every image, plus 2–4 augmented versions of each training image (crops, color jitter, blur, busy backgrounds). Save them as `.npy`.
  - **`embed_images(images, backbone)`:** expose it as an importable function, L2-normalized, that loads each backbone **once** and reuses it. The live evaluation (6e) calls it per photo.
  - **Stub matcher (by Sun 11/29):** put zero-shot SigLIP 2 behind `Matcher.score`, with scores mapped to [0, 1] by (s + 1) / 2. Selected with `MATCHER_BACKEND=siglip`.
  - **Placeholder cutoffs:** they are never tuned on demo objects or real-photo test images.
  *Why:* with a frozen backbone, training only touches these vectors, so it takes minutes. The augmentations simulate messy real photos. The SigLIP stub gives the live app realistic results days before CP2.
- **3b. Baselines.** `ml/notebooks/02_baselines.ipynb` reports Recall@1 and Recall@5 on validation for ResNet-50 and zero-shot SigLIP, saved to `ml/artifacts/metrics/baselines.json`.
  *Why:* these are the numbers your model has to beat.
- **3c. Hard-negative mining.** Use zero-shot SigLIP nearest neighbors within the training split to find similar-looking but different products, and add them to the pairs.
  *Why:* the model learns the fine distinctions that matter for spotting identical items.
- **3d. Train the head.** `ml/src/train_head.py` trains an MLP projection head with InfoNCE or triplet loss, plus an optional pair classifier. Run a small grid search on validation and save the weights to the public HF repo (name in `docs/decisions.md`).
  *Why:* this is the trained component that's clearly your own work.
- **3e. Cutoffs.** `ml/src/thresholds.py` picks the Identical and Similar score cutoffs on validation and writes them to `ml/artifacts/thresholds.json`.
  - `thresholds.json` has one owner (Stream A). Stage 6 may propose cutoffs tuned on calibration photos only; the team picks which pair ships at CP3.
  *Why:* setting cutoffs on test data would be leakage.
- **3f. One-time test evaluation.** `ml/src/eval_offline.py` runs only after the model is frozen. It produces Recall@K bars, a precision-recall curve and ROC-AUC, saved to `ml/artifacts/figures/`.
  *Why:* using the test set once keeps the result honest.

**Done when:** you have a metrics table comparing ResNet, zero-shot SigLIP and your model on the test split, plus saved weights, cutoffs and figures.

---

## Stage 4 — Backend (Sat 11/28 – Thu 12/3)
**Why this stage:** It connects the detector, web search, your model and the ranking math into one endpoint. The product track (10 points) depends on it, and so does the demo.

**First (Sat 11/28):** the Claude Code pass applies Stream C's patch as real files (`serp.py`, `cache.py`, `images.py`, `detect.py`, `matcher.py`, `pipeline.py`, `ranking.py`, `reviews.py` and their tests) and deletes `backend/stream-c-backend.patch`.

- **4a. FastAPI skeleton.** `backend/app/main.py` with `/health`, and `/api/search` returning the mock first. Errors follow C1's error codes.
  *Why:* the frontend can connect to a real server from day one, and can show the right message for each failure.
- **4b. Search client.** `backend/app/services/serp.py` wraps Lens (URL and upload flows) and Shopping (search on the match title plus any text refinement).
  - It caches responses to disk keyed by image hash and text, logs every real call to the quota log, and has timeouts.
  - A text refinement on the same photo reuses the cached Lens result (1 search).
  *Why:* caching protects the free-tier quota and powers cached mode on demo day.
- **4c. Detection service.** `backend/app/services/detect.py` always returns at least one box: the detector chosen in 1b, or a whole-image box if nothing is found.
  - The user's adjusted box (from the request) overrides it.
  - The detector loads lazily behind `DETECTOR=yolo`.
  - The matcher scores the crop with 5% padding, in both the app and the real-photo evaluation (6b, 6e).
  *Why:* it supplies the boxes the UI draws and gives web search a cleaner query.
- **4d. Matcher service.** `backend/app/services/matcher.py` loads the matcher and cutoffs once at startup.
  - **`MATCHER_BACKEND`:**
    - `histogram`: the lightweight default, for laptops and CI.
    - `siglip`: on the serving machine and the HF Space from Sun 11/29.
    - The trained head arrives Wed 12/2 with no change to this file.
  - **Lazy imports:** torch and transformers are imported only when `siglip` is selected.
  - **Candidate images:** fetched concurrently, preferring Lens's full-size `image` over `thumbnail`, then scored and labeled.
  *Why:* this is where your model runs in the live app. Small thumbnails hurt accuracy, and installing torch now surfaces memory and speed problems before CP2 instead of at it.
- **4e. Ranking.** `backend/app/services/ranking.py` implements C7 and passes the approved `shared/ranking_test_vectors.json`:
  - **Price:** parse it from `extracted_price`. Only USD prices enter the pool (filtered in the pipeline); prices ≤ 0 are excluded.
  - **Top rated:** Bayesian average `(v/(v+m))·R + (m/(v+m))·C`, with C and m computed over rated candidates in the pool (C = mean rating, m = median review count, min 1).
  - **Cheapest:** the lowest prices among Identical and Similar results (unrated candidates included).
  - **Best value:** the Pareto frontier, and a weighted score `w·norm(adj_rating) + (1−w)·(1 − norm(log price))`, w = 0.5.
  - **Ties:** broken as in the vectors' interpretation rules.
  - **Price-outlier rule:** deferred to CP2, decided after seeing real results.
  *Why:* this is the logic behind the three top-3 lists, and the easiest part to get subtly wrong.
- **4f. Text refinement.** Add the user's text to the Shopping query. As a stretch, blend in SigLIP's text embedding when scoring.
  *Why:* this is the "yellow version" feature.
- **4g. Cached mode.** With `DEMO_CACHED=1` (or a request flag), serve only cached responses; a miss returns `503 cache_miss`.
  *Why:* the demo still works if the API or venue Wi-Fi fails.
- **4h. Serving & hosting.** FastAPI serves the built frontend from the same address, and a Cloudflare quick tunnel gives phones HTTPS. Keep a Hugging Face Space as a backup.
  *Why:* one address avoids cross-origin (CORS) and mixed-content problems, and phone cameras require HTTPS.
- **4i. Condition & review fields (by Mon 11/30).** Fill `condition` (`new | used | refurbished | null`) from Shopping fields where present and from title keywords ("Renewed", "Refurbished", "Used", "Open box"), otherwise null. Fill `reviews_scanned` when 7e fetched reviews.
  *Why:* the condition filter (5h) needs structured data. Free text in `description` can't be filtered reliably.
- **4j. Text-only search (supplementary, Thu 12/3, after CP2).** A request with text and no image skips detection, Lens and the matcher, and runs Shopping on the text (1 search).
  - **Response:** `mode: "text"`, with `match_label` and `match_score` null.
  - **Ranking:** C7 runs on every USD-priced candidate (no match-label filter).
  - **Stretch:** score candidate images against the text with SigLIP's text embedding to drop off-topic results.
  *Why:* it helps someone who knows a product name but has no picture, and it costs half an image search. It doesn't use the trained matcher, so it stays out of the evaluation and is labeled "not visually verified".

**Done when:**
- A curl request with a demo image returns real labeled candidates and the three lists, and a second identical request is served from the cache.
- After 4j, a text-only request returns ranked Shopping results.

---

## Stage 5 — Frontend (Fri 11/27 – Fri 12/4)
**Why this stage:** This is what judges see. It's built against the mock data first, so it doesn't have to wait for the backend.

- **5a. Scaffold.** React + Vite + TypeScript + Tailwind + a PWA plugin, mobile-first. App name **SnapShop** in the header and the manifest.
  *Why:* one codebase covers phones and laptops.
- **5b. Image input & docked search bar.** The home page has `ImageInput.tsx` and a text-refinement field.
  - **Image input options:** camera capture via `<input type="file" accept="image/*" capture="environment">`, upload, pasting a screenshot (desktop), and an image URL.
  - **After a search:** both inputs dock into a compact `SearchBar.tsx` in a corner of the results page and stay editable.
  - **Re-searching:** changing the image, box or text and pressing **"Search again"** re-runs the search. **Never re-search automatically on edit.** On the free tier an image search costs 2 searches, and a text change on the same photo costs 1.
  *Why:* the `capture` input opens the phone camera with no live-stream code, and the docked bar lets users refine without starting over.
- **5c. Detection overlay.** `DetectionOverlay.tsx` draws the automatic box(es) with a short animation. The user taps to pick a box and drags its handles to move or resize it. When nothing is detected it shows a whole-image box the user can shrink. An adjusted box is sent with the next "Search again".
  *Why:* this is the "draws boxes" visual, and adjusting the box fixes a bad detection without a new photo.
- **5d. Results: Items tab.** `Results.tsx`, `ProductCard.tsx` and `TopThreeList.tsx`:
  - **Items tab:** Identical and Similar sections, with None collapsed.
  - **Top-3 tabs:** Cheapest, Top rated and Best value.
  - **Cards show:**
    - The listed rating and the adjusted rating.
    - The trust rating with "from N reviews" when present.
    - A condition badge.
    - A link out to the store.
  - **Wording:** labels come from the **visual** matcher. Say "matched by image", not "by brand and function".
  *Why:* this is the core product output.
- **5e. Value scatter.** `ValueScatter.tsx` plots price vs. adjusted rating, highlights the frontier, and has a slider. The slider re-ranks on the client with `frontend/src/lib/ranking.ts`, which passes the approved test vectors.
  *Why:* the result updates instantly, and non-ML viewers grasp it right away.
- **5f. Pipeline animation & states.** `PipelineAnimation.tsx` runs box → crop zoom → "Searching the web…" → non-matches fading out. It also adds loading and empty states, and error states mapped to C1's codes (e.g. `cache_miss` → "This item isn't cached yet").
  *Why:* it hides the API wait and makes the ML visible.
- **5g. Switch to the live API.** Switch `api/client.ts` from the mocks to the live API, keeping a toggle. The dev sample data (`dev/mergeStandIns.ts`) runs only in mock mode, or is removed, so it never adds fake products to live results.
  *Why:* this completes the core feature set.
- **5h. Filter & sort menu (Wed 12/2 – Thu 12/3).** `FilterMenu.tsx` with `lib/filters.ts` filters and sorts the at most ~30 candidates in the browser, with no extra searches.
  - **Filters:**
    - Price/budget range.
    - Retailer (store names normalized, e.g. "Amazon.com - Seller" → "Amazon").
    - Minimum review count and minimum rating.
    - Condition (new/used/refurbished; hidden if `condition` is all null).
    - An "identical only" toggle.
  - **Sorting:** by price, adjusted rating or match score.
  - **Long lists:** a "show more" button instead of pages.
  - **Ranking stays consistent:** filtering re-runs C7 on the filtered set with `ranking.ts`, so the top-3 lists and the scatter match what's shown.
  - **Not included:** a user control for "reviews scanned" (a fixed server setting, 7e) and a per-page selector.
  *Why:* this answers "show me the best deal under $20 from a store I trust" instantly, without spending quota.
- **5i. Text-only search UI (Thu 12/3, after CP2).** Allow submitting with text and no image. Results in text mode show a "Text search, not visually verified" note and no Identical/Similar grouping. Filters, top-3 lists and the scatter still work.
  *Why:* the matching backend mode (4j); it reuses the existing results UI.

**Done when:** you can take a photo on a phone through the tunnel, adjust the box, and see the animation, cards, the three lists, the scatter and working filters, using live data.

---

## Stage 6 — Real-photo evaluation (photos Sat 11/28 →, labeling Tue 12/1 – Fri 12/4)
**Why this stage:** This is the strongest evidence you'll have. It measures your model on the kind of data the app actually sees.

- **6a. Capture photos.** Photograph 25–30 distinct items from the four categories, 1–2 photos each (about 40–50 total).
  - **Conditions:** clean and cluttered backgrounds, low light, odd angles, partly blocked, held in hand.
  - **Demo objects:** include every **owned** demo object. The 2–3 online demo images are **not** part of this set.
  - **Preparation:** `labeling/prepare_queries.py` resizes to about 1024px, strips EXIF, renames each file to its `photo_id`, and writes `labeling/queries/manifest.csv` with `photo_id, object_id, filename, description, category, split, query_box, is_demo_object`.
  *Why:*
  - The photos don't depend on the model, so this can start right away.
  - `object_id` ties together every photo of the same physical item.
  - Varied conditions make the error analysis meaningful.
  - Stripping EXIF removes GPS location before photos are committed.
  - Online stock images are often the exact picture Lens or Amazon already has, so they would be trivially easy and possibly in the training catalog.
- **6b. Collect candidates.** `labeling/collect_candidates.py` runs Lens once per photo through `serp.py`, using the same query crop the app sends (from `query_box`, 5% padding, via C's crop helper).
  - It saves raw JSON to `labeling/lens_cache/`.
  - It writes the top 20 to `labeling/candidates.csv` (`photo_id, candidate_pos, title, link, source, price, rating, review_count, image_url, thumbnail_url, local_image_path, image_kind`).
  - It downloads every candidate image to `labeling/lens_cache/images/` (gitignored, shared as a zip).
  - **Budget:** about 50 Lens searches, run in at least 2 sittings because of the free tier's 50/hour cap. The script must resume from cache.
  *Why:* every model is then compared on exactly the same candidates, and local copies survive store image links breaking before evaluation.
- **6c. Label.** `labeling/guidelines.md` defines identical (same model, any color/size/pack, matching the training positives; agreed with Stream A on Sat 11/28), similar and none, with edge cases.
  - **Label tool:** `labeling/label_tool.py` hides the Lens position and all model scores and shuffles candidate order.
  - **Warm-up:** 10 items everyone labels and discusses (excluded from agreement).
  - **Agreement:** two people label the same 100 items. Report Cohen's kappa, unweighted and linear-weighted, and settle disagreements on the overlap set by discussion.
  - **Who:** the two double-labelers are B and D, so A isn't double-labeling on the day the real matcher ships. Labeling can open Tue 12/1 evening once candidates are collected.
  *Why:* blind labeling keeps the Lens baseline honest, weighted kappa suits ordered labels (none < similar < identical), and agreement is cheap evidence of rigor.
- **6d. Calibration vs. test split.** Split by `object_id` with a fixed seed, stratified by category.
  - About 10–15 photos go to calibration (optionally re-tuning cutoffs for real photos); the rest are the live test set.
  - Every owned demo object goes to test.
  - Do this right after 6a and lock it before 6b.
  *Why:* the same no-leakage rule applies to your own data. Splitting by photo would let another photo of a test item into calibration.
- **6e. Live evaluation.** `ml/src/eval_live.py` ranks each photo's candidates by Lens order, ResNet, zero-shot SigLIP and your model (same crop, same candidates, same local images, embeddings from `embed_images` in batches).
  - **Metrics on the test photos:** NDCG@3 (identical = 2, similar = 1) as the primary metric, plus Precision@3 for Identical and Hit@1, each with bootstrap 95% confidence intervals over test objects.
  - **Confusion matrices:** 3-class, at validation cutoffs and again at cutoffs tuned on calibration photos only.
  - **Retrieval ceiling:** the share of test photos with at least one identical candidate in Lens's top 20.
  - Write results and 5–10 categorized failures in `docs/evaluation.md`. Text-only search is out of scope.
  *Why:* this is the headline result and chart for the Results & evidence criterion. With about 30–35 test photos, the intervals show which differences are real, and the ceiling separates Lens misses from matcher misses.

**Done when:** you have the comparison table with confidence intervals, the agreement score, figures and error analysis for the live test set (CP3).

---

## Stage 7 — Review-helpfulness model (second model, Mon 11/30 – Fri 12/4; first to cut)
**Why this stage:** A second trained model with its own baseline strengthens the ML core, and it feeds the trust-adjusted rating.

- **7a. Prepare data.** `ml/src/reviews_prepare.py` samples about 50k reviews from the four categories, dated 2015-01 … 2021-12 (old enough to have collected votes).
  - **Labels:** helpful = 3 or more votes, not helpful = 0 votes; drop reviews with 1–2.
  - **Split:** remove exact duplicate review texts, then split by product (`parent_asin`) 70/15/15, keeping the natural class ratio in validation and test.
  *Why:* the labels already exist in the dataset, and splitting by product after removing duplicate texts avoids leakage.
- **7b. Baselines.**
  - (i) The length heuristic, which is the C3 stub (`min(1, word_count / 100)`).
  - (ii) TF-IDF + logistic regression (`ml/notebooks/06_review_model.ipynb`), adapted from the course NLP notebook: vectorizer fit on train only, C tuned on validation, balanced class weights.
  *Why:* helpful votes track review length strongly, so the model has to beat a length rule to show it adds anything.
- **7c. Model.** Fine-tune DistilBERT for 1–2 epochs on Colab (T4, max length 256, fp16) with `ml/src/train_reviews.py`, choose the checkpoint by validation PR-AUC, and save it to the HF Hub.
- **7d. Evaluate.** Report PR-AUC (primary), macro-F1 at a cutoff chosen on validation, a confusion matrix, and PR curves for all three models, once on test, in `docs/evaluation.md`. Report per category, since Cell Phones has the lowest helpful rate. Also check 10–20 Google reviews from the backend cache by eye.
  *Why:* the classes are imbalanced, so accuracy would be misleading. The Google check shows how big the Amazon → Google gap is.
- **7e. Integrate.** `backend/app/services/reviews.py` fetches reviews for the **top 2–3 products only, one page each**. This is a fixed server setting, not a user control, and runs only if the quota budget allows. It scores the reviews, computes `trust_rating`, sets `reviews_scanned`, and picks the 2–3 most informative reviews per card. Cache everything. `ml/inference/reviews.py` falls back to the length stub if the weights fail to load.
  - **Formula (locked Sat 11/28):** `trust = (Σ hᵢ·rᵢ + k·adjusted_rating) / (Σ hᵢ + k)`, k = 3, where hᵢ is review helpfulness and rᵢ its stars; null when no reviews were fetched. Stream B confirms it in `docs/decisions.md` by Tue 12/1, and Stream C implements it.
  - **Fallback:** if fetching costs too much quota, or the Google check looks poor, skip `trust_rating`; the model only picks which reviews to show.
  *Why:* each product's reviews cost extra searches. Note that Google reviews differ from the Amazon training reviews, and list that as a limitation.

**Done when:** you have the three-model metrics comparison, and cards show a trust-adjusted rating (or chosen reviews) from the model.
- If DistilBERT is late, TF-IDF + logistic regression ships behind the same interface.
- If the stage gets cut, the Bayesian average stays as the adjusted rating.

---

## Stage 8 — XGBoost re-ranker (optional, Thu 12/3 – Sat 12/5)
**Why this stage:** It adds a third trained model that uses the rubric's own example (XGBoost), trained on data you labeled yourselves. Only attempt it if Stage 6 reaches about 50 labeled photos.

- **8a. Features.** For each candidate: model score, ResNet score, zero-shot score, Lens position, title-text similarity, and price relative to the median. Candidate metadata comes from `labeling/candidates.csv` and images from `labeling/lens_cache/images/`.
- **8b. Train.** `ml/src/train_reranker.py` uses `rank:pairwise`, with cross-validation grouped by `object_id`.
  *Why:* grouping keeps all results for one photo in the same fold, so the model is never tested on a photo, or another photo of the same item, that it trained on.
- **8c. Evaluate & integrate.** Compare NDCG@3 and precision@3 against Lens order and against your model alone. If it wins, use it behind a flag in `matcher.py`. Re-ranker numbers come only from out-of-fold predictions in grouped cross-validation; it never appears as a row in the 6e held-out table.

**Done when:** you have a grouped cross-validation table, plus a decision on whether to use it in the app.

---

## Stage 9 — Integration, polish & stretch goals (Thu 12/3 – Sat 12/5)
**Why this stage:** Make the full flow reliable on the exact objects you'll demo, then add the visual extras.

**Stretch priority (D starts the top one at CP2 if the core is solid; CP3 decides what stays):** 9f Suggestions → 9d live camera → 9c heatmap → 9e product map.

- **9a. End-to-end run on every demo object.** Run all owned demo objects and all online demo images, fix failures, and make sure every demo query (including any planned refinements) is cached.
  *Why:* this guarantees cached mode covers the whole demo, and caching once saves quota.
- **9b. Speed.** Warm up the models at startup, fetch images in parallel, and set a latency target (e.g. under 6 seconds with a live API call, under 1 second from cache).
  *Why:* long silent waits hurt a 5-minute demo.
- **9c. Heatmap (stretch).** Use SigLIP patch similarity to show which parts of the image drove the match, as an overlay in the UI.
  *Why:* this is the meaningful version of the "colored grid" idea.
- **9d. Live camera mode (stretch).** `Camera.tsx` uses `getUserMedia` with the MediaPipe Object Detector in the browser. When the box holds steady for about 1 second it locks, sends one request, and a bottom sheet of results slides up.
  *Why:* it's a strong visual moment, but only after the core flow is solid. Each lock costs a search, so it runs against the cache in the demo.
- **9e. Visual polish.** Consistent styling, transitions, and a product map (2D projection of embeddings) if time allows.
- **9f. Suggestions tab (stretch, Stream D's vision).** `SuggestionsTab.tsx` with `lib/suggestions.ts` extracts attribute keywords in the browser from the titles of identical and similar candidates. These are frequent words or phrases such as "insulated", "straw lid", "40 oz", or "MagSafe".
  - Tapping a keyword shows the matching candidates already loaded.
  - A **"Search"** button runs it as a text refinement (1 Shopping search).
  - Never search automatically per suggestion.
  - No contract change needed.
  *Why:* it helps shoppers discover a better variant without spending quota, but it adds no rubric points, so it comes after the core flow and filters.

**Done when:** all demo objects work live and from cache, and the stretch goals are either finished or deliberately dropped.

---

## Stage 10 — Demo prep (Sat 12/5 – Mon 12/7)
**Why this stage:** Demo and communication is worth 10 points, and strong ML is wasted if the 5 minutes go badly.

- **10a. Slides (3–4).** Cover:
  - The problem and user: budget shoppers in an oversaturated, overpriced market.
  - A "how it works" diagram.
  - The evidence charts: the live comparison table and Recall@K.
  - Limitations.
  *Why:* the slides support the live demo and don't replace it.
- **10b. Script.** `demo/script.md`: 0:00–0:30 problem, 0:30–2:30 live demo, 2:30–4:00 evidence, 4:00–4:30 limitations, plus about 30 seconds of buffer. Assign who speaks when.
  - **Live demo order:** lead with an owned object (photo → adjust box → results → filter), then a branded product through an online image URL.
  - Text-only search gets at most a 10-second mention.
- **10c. Code freeze (CP4, Sun 12/6 evening).** Tag `v1.0`. After that, only demo-breaking bugs get fixed.
- **10d. Backups.** Record `demo/backup_video.mp4` and verify cached mode on the demo laptop, including the online-image demos. Bring a hotspot and chargers. Test the phone over HTTPS on the hotspot, and visit Phy 4221 beforehand if you can.
- **10e. Q&A prep.** `demo/qa_prep.md` covers likely questions:
  - "Why not Lens?"
  - Leakage.
  - Which parts are pretrained.
  - Failure cases.
  - "Are the labels judged by image or by brand?"
  - "What happens in text search?"

  Each person explains their own code out loud.
  *Why:* explaining your own code is part of the rubric.
- **10f. Rehearse at least 3 times with a timer**, including one run in cached mode and one where something "fails."

**Done when:** the team can deliver it in 4:30 or less, both backups have been tested, and everyone has answered practice questions.

---

## Recommended groupings for breakdowns
- **Breakdown 1: Stages 0 + 1.** Setup and feasibility tests are short, need everyone, and should start tonight or tomorrow.
- **Breakdown 2: Stages 2 + 3.** The matching data and training form one continuous ML pipeline.
- **Breakdown 3: Stage 4 alone.** The backend has many moving parts and sits on the critical path.
- **Breakdown 4: Stage 5 + 9c/9d/9f.** All frontend work, including the filters, Suggestions and live camera.
- **Breakdown 5: Stages 6 + 8.** Both run on the labeled real-photo data.
- **Breakdown 6: Stage 7 alone.** It's self-contained, and keeping it separate makes it easy to cut.
- **Breakdown 7: Stage 9 (9a, 9b, 9e) + 10.** Integration and demo prep happen together at the end.

These groupings also line up with how four people could split the work later.

---

## Changelog
- **2026-11-26 (TICKET-B01):** Stream B plan sync: object-based photo split, `candidates.csv` and local candidate images, blind labeling, new real-photo metrics with confidence intervals, three-tier review-model baselines. Cross-stream items X1–X9 were approved by the team, so none are marked "Proposed".
- **2026-11-28 (CP1 decisions):** added the "Decisions locked at CP1" table and the contract-change list.
  - **Product scope:** SnapShop name, target user, four categories, owned + online demo objects.
  - **Infrastructure:** SerpApi free tier with a search budget, public HF repo.
  - **Detection:** automatic adjustable box.
  - **Stream A:** tripwire on Sun 11/29.
  - **Stream C:** patch applied via Claude Code.
  - **Matcher:** zero-shot SigLIP stub behind `MATCHER_BACKEND`.
  - **Contracts:** approved ranking vectors, deferred price-outlier rule, C1 error codes, new `condition` and `reviews_scanned` fields.
  - **Stream D UX:** docked search bar with "Search again", adjustable box, filter & sort menu (5h), Suggestions moved to stretch 9f.
  - **Reviews:** `trust_rating` formula with fallback; review fetching limited to top 2–3 products.
  - **Text-only search:** new 4j / 5i.
  - **Repo layout:** synced with the repo (`shared/`, `types/api.ts`, `AGENTS.md`).