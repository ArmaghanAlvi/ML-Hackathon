# SnapShop — 4 Parallel Streams

Companion to `docs/hackathon_roadmap.md`. Stage numbers (e.g. "Stage 3d") refer to that roadmap. Decisions locked at CP1 (Sat 11/28) are listed in the roadmap's "Decisions locked at CP1" table.

## Goal
Split the roadmap into four streams that four people can work on at the same time, each on its own git branch, in its own folders, with very little waiting on each other.
- **What keeps the streams independent:**
  - Shared contracts locked at kickoff.
  - A stub version of every component on day one.
  - A few dated handoffs, each with a fallback if it's late.
- **The end state:** by Dec 8 the streams combine into a single app and a single evaluation story.

---

## How AI tools change the plan
- **Faster with AI help:** writing code (UI, endpoints, scripts, training loops). That frees up time, so the review model (7), the re-ranker (8) and the filter menu (5h) move from "maybe" to planned. The Suggestions tab (9f) and live camera (9d) stay stretch goals.
- **Not faster:** downloading data, training runs, hand labeling, API quota (free tier: 250 searches/month), testing on real phones, debugging integration, and rehearsal. The schedule is built around these.
- **New risks:**
  - **Leakage introduced by AI-written code.** Examples: fitting TF-IDF or a scaler before splitting, splitting by image instead of product, splitting real photos by photo instead of by physical object, or picking cutoffs on test data. The ML owners must check every data and evaluation script themselves.
  - **"Explain your own code."** Each person must read and understand everything AI wrote in their stream. Keep `docs/notes/stream-X.md` with plain-language "how it works" bullets, which become your Q&A prep.
  - **Agents breaking contracts.** `CLAUDE.md` (Claude Code) and `AGENTS.md` (Codex) at the repo root point every agent to `docs/contracts.md`. Keep the two files identical. Agents should never change a contract file without the team agreeing.
  - **Agents spending quota.** All SerpApi calls go through `serp.py` and its cache. Tests never call the network, and nothing in the UI searches automatically.

---

## The four streams at a glance

| Stream | Member | Mission | Roadmap stages | Main deliverable |
|---|---|---|---|---|
| **A: Vision ML** | Member 1 | Build and evaluate the product matcher | 1c, 2, 3, 8, 9c (model side) | `ml/inference/matcher.py` + weights + offline results |
| **B: Evaluation & Language ML** | Member 2 | Real-photo test set, live evaluation, review model | 6, 7 (7a–7d), evidence charts | `labels.csv`, `docs/evaluation.md`, `ml/inference/reviews.py` |
| **C: Backend & Data Plumbing** | Member 3 | Turn everything into one reliable API | 1a, 1b, 4 (incl. 4i, 4j), 7e, 9a, 9b | `/api/search` on the tunnel, plus cached mode |
| **D: Frontend & Demo Experience** | Member 4 | Everything judges see | 5 (incl. 5h, 5i), 9c (UI side), 9d, 9e, 9f, 10a, 10d | The PWA, filters, slides, backup video |

**Shared by everyone:**
- Stage 0 (kickoff).
- The CP1 decisions and contract PR (Sat 11/28 – Sun 11/29).
- Labeling (about 1–1.5 hours each, Tue 12/1 evening – Wed 12/2).
- The code freeze, and rehearsals.

**Suggested fit:**
- **A:** the strongest ML person.
- **B:** someone who's ML-minded and good at analysis and writing.
- **C:** the strongest Python and backend person.
- **D:** the strongest frontend and design person.

Two of the four streams are mostly ML, which matches the rubric's 55% weight on ML.

---

## Git & ownership rules
- **Branches:** `stream/a-vision`, `stream/b-eval`, `stream/c-backend`, `stream/d-frontend`. Merge into `main` through small PRs at least every other day. `main` must always run. Merge work to `main` instead of keeping it local, so the rest of the team can see it.
- **Folder ownership** (only the owner edits these without asking):

| Path | Owner |
|---|---|
| `ml/src/` (matcher scripts), `ml/inference/matcher.py`, `ml/notebooks/01–04, 07` | A |
| `labeling/`, `ml/src/{eval_live,reviews_prepare,train_reviews}.py`, `ml/inference/reviews.py`, `ml/notebooks/05, 06`, `docs/evaluation.md` | B |
| `backend/` | C |
| `frontend/`, `demo/` | D |
| `docs/contracts.md`, `backend/app/schemas.py`, `frontend/src/types/api.ts`, `shared/mocks/search_response.json`, `shared/ranking_test_vectors.json` (C maintains), `docs/decisions.md`, `CLAUDE.md`, `AGENTS.md` | **Shared:** changes need a PR approved by everyone affected |

---

## Shared contracts (in `docs/contracts.md`; updated by the CP1 contract PR)
These are what let everyone work independently. Each one has a stub on day one, so nobody waits for the real version.

- **C1. Search API.** `POST /api/search` request and response shape, as in roadmap 0d. It lives in `backend/app/schemas.py` (mirrored in `frontend/src/types/api.ts`), with a single canonical example in `shared/mocks/search_response.json` that both the backend and the frontend read.
  - **CP1 changes:**
    - **Request:** at most one image, and text is required when there is no image (text-only mode).
    - **Response:** gains `mode: "image" | "text"`; `match_label` / `match_score` are null in text mode only.
    - **Candidate:** gains `condition: "new" | "used" | "refurbished" | null` and `reviews_scanned: int | null`.
    - **Error codes:** `400 bad_image`, `503 cache_miss`, `503 quota_exhausted`, `503 no_api_key`, `502 upstream_error`, `422` invalid body, `501` not implemented; body `{"detail": {"code", "message"}}`.
  - Producer: C. Consumer: D.
- **C2. Matcher interface.** `ml/inference/matcher.py` provides:
  - `Matcher.load(weights_dir, thresholds_path)`
  - `Matcher.score(query: PIL.Image, candidates: list[PIL.Image]) -> list[float]` (each in [0, 1])
  - `Matcher.label(scores) -> list["identical" | "similar" | "none"]`
  - Stretch: `Matcher.heatmap(query, candidate) -> np.ndarray`
  - **Day-one stub:** zero-shot SigLIP 2 cosine mapped to [0, 1] by (s + 1) / 2, with placeholder cutoffs (never tuned on demo or test photos). Selected with `MATCHER_BACKEND=siglip`. The colour-histogram placeholder stays as the lightweight default (`histogram`) for laptops and CI.
  - Producer: A. Consumers: C and B.
- **C3. Reviews interface.** `ml/inference/reviews.py` provides `score_reviews(texts: list[str]) -> list[float]`, the probability each review is helpful.
  - **Day-one stub:** a review-length heuristic (`length_score`, on `main`).
  - Producer: B. Consumer: C.
- **C4. Cache format.** `backend/app/cache/<sha256>.json` holds the raw SerpApi response, keyed by image hash + engine + text. `labeling/lens_cache/<photo_id>.json` uses the same format.
  - Producer: C. Consumers: B and D (cached mode).
- **C5. Artifacts.** Matcher weights go in a **public** HF Hub repo (name in `docs/decisions.md`). `ml/artifacts/thresholds.json` holds `{"identical": float, "similar": float}`. Metrics go in `ml/artifacts/metrics/*.json`.
  - Producers: A and B. Consumers: C, plus D for charts.
- **C6. Labels.** `labeling/labels.csv` has the columns `photo_id, candidate_pos, candidate_link, candidate_image, label, labeler`.
  - Producer: B. Consumer: A (for the re-ranker).
  - Companion file (B-owned, not a contract): `labeling/candidates.csv` holds candidate metadata and local image paths, and joins on `photo_id, candidate_pos`. Consumer: A (re-ranker features).
- **C7. Ranking spec.** The Bayesian average and weighted value formulas, written in `docs/contracts.md` and `docs/decisions.md`, plus `shared/ranking_test_vectors.json` (inputs → expected outputs). C implements the backend version and D implements the browser version in `frontend/src/lib/ranking.ts` (used by the slider and the filter menu). Both must pass the same test vectors.
  - **CP1 changes:**
    - **Vectors:** C's 12 proposed cases are approved.
    - **Added rules:**
      - C and m are computed over rated candidates.
      - Unrated candidates appear only in Cheapest.
      - Prices ≤ 0 are excluded.
      - Ties fall back to input order.
      - Only USD prices enter the pool (pipeline filter).
      - In text mode, the pool is every USD-priced candidate.
    - **Defaults:** m = pool median review count (min 1), C = pool mean rating, w = 0.5.
    - **Deferred:** the price-outlier rule, decided at CP2.

---

## Stream A: Vision ML (Member 1)
**Mission:** build the main model, prove it beats the baselines, and hand C a reliable inference module.

- **A1. Data test & catalog (1c, 2a–2b).** Category check for Home & Kitchen, Cell Phones & Accessories, Sports & Outdoors and Office Products, then `build_catalog.py` (even spread, about 1.2–2.5k products each) and image download. Drop Office Products if the data test is slow.
- **A2. Stub matcher by Sun 11/29 (C2, slipped from Sat).** Zero-shot SigLIP behind the final interface and `MATCHER_BACKEND=siglip`, pushed to `main`.
  *Why:* C and B can integrate realistic scores now instead of on day 8, and the backend surfaces torch problems before CP2.
- **A3. Remove duplicates, split, pairs (2c–2e).** Includes `docs/data_card.md`.
  - **Tripwire:** if the catalog and split files aren't on GitHub by **Sun 11/29 evening**, C takes over A1/A3 and A focuses on A4–A7.
- **A4. Embeddings & baselines (3a–3b).** ResNet-50 and zero-shot SigLIP, Recall@K on validation.
  - **`embed_images(images, backbone)`:** expose it so B's live evaluation uses the same preprocessing. ResNet-50 is done (Sat 11/28). SigLIP and a loaded-once model cache are due by Sun 11/29.
- **A5. Hard negatives & training (3c–3d).** Projection head with grid search on validation.
- **A6. Cutoffs & frozen model (3e).** `thresholds.json`, weights on the public HF repo.
- **A7. One-time test evaluation (3f).** Figures plus the offline section of `docs/evaluation.md`, sent to B.
- **A8. Real matcher v1 by Wed 12/2.** Same interface, real weights.
- **A9. XGBoost re-ranker (Stage 8).** Starts once labels arrive (Thu 12/3). Cross-validation grouped by `object_id`, reported only from out-of-fold predictions (never in B's held-out table), and integrated behind a flag if it wins.
- **A10. Heatmap function (9c, stretch).** `Matcher.heatmap` using patch similarity.

**Delivers:**
- Stub matcher and SigLIP `embed_images` (Sun 11/29).
- Real matcher + cutoffs (Wed 12/2).
- Offline metrics and figures (Thu 12/3).
- Re-ranker decision (Sat 12/5).

**Depends on:** `labels.csv`, `candidates.csv` and the candidate image zip from B (Thu 12/3), for the re-ranker only. **Fallback:** if labels are late, skip the re-ranker.

**Done when:** C's live endpoint uses the real matcher, and the offline comparison table is in `docs/evaluation.md`.

---

## Stream B: Evaluation & Language ML (Member 2)
**Mission:** own the evidence (the 20 points for Results), build the second model, and run the team labeling session. Detailed plan: Stream B roadmap.

- **B0. Evaluation plan (Thu 11/26, done).** Metrics and split rules in `docs/decisions.md` before any results exist:
  - NDCG@3 primary.
  - Precision@3 for Identical, Hit@1 and the confusion matrix secondary.
  - Bootstrap confidence intervals over objects.
  - Real photos split by `object_id`, reviews by `parent_asin`.

  *Why:* choosing metrics after seeing results is a quiet form of leakage.
- **B1. Review data test & stub (done Fri 11/27).** `helpful_vote` distribution and timestamp range checked, window 2015-01 … 2021-12, threshold ≥3, C3 stub on `main`.
- **B2. Real-photo set (6a, 6d, from Sat 11/28).** 25–30 distinct objects from the four categories, 1–2 photos each, varied conditions, every **owned** demo object included.
  - The 2–3 online demo images stay out of this set.
  - `labeling/prepare_queries.py` strips EXIF and writes `manifest.csv` with `object_id`, `query_box` and `is_demo_object`.
  - Lock the calibration/test split by `object_id` before collecting candidates.
  *Why:* every photo of the same item must stay in one split, or re-tuned cutoffs leak.
- **B3. Labeling setup (6c, by Mon 11/30).** `labeling/guidelines.md` (Identical = same `parent_asin`, agreed with A on Sat 11/28) and `label_tool.py` (Streamlit): blind, shuffled, resumable, with an overlap mode and a kappa helper. Dry run on C's feasibility-test cache.
- **B4. Review model (7a–7d).** `reviews_prepare.py` on the four categories, then three tiers: the length heuristic, TF-IDF + logistic regression, and DistilBERT fine-tuned on Colab. PR-AUC primary, macro-F1 secondary, results per category.
  *Why:* helpfulness tracks length, so the model has to beat a length rule to matter.
- **B5. Collect Lens candidates (6b, Tue 12/1).** `labeling/collect_candidates.py` uses C's `serp.py` and crop helper with the app's query crop (5% padding).
  - It saves raw JSON to `labeling/lens_cache/`, writes `labeling/candidates.csv`, and downloads every candidate image locally (gitignored, shared as a zip).
  - About 50 Lens searches, run in at least 2 sittings (free tier: 50/hour); the script resumes from cache.
  *Why:* image links can break before the evaluation and re-ranker work.
- **B6. Labeling session (Wed 12/2).** A 10-item warm-up, then the work split by object among four people, with 100 items double-labeled for the agreement score.
  - B and D double-label the 100 items. Labeling can open Tue 12/1 evening.
- **B7. Live evaluation (6e).** `eval_live.py` comparing Lens order, ResNet, zero-shot SigLIP and A's model on the test photos, with confidence intervals, confusion matrices at validation and calibration cutoffs, the retrieval ceiling, and error analysis. Call `embed_images` in batches per photo.
- **B8. Real reviews model by Wed 12/2.** Same C3 interface, falling back to the stub if weights fail to load. If DistilBERT is late, TF-IDF + logistic regression ships instead.
- **B8b. `trust_rating` formula (confirm by Tue 12/1).** The draft with a prior is locked: `(Σ hᵢ·rᵢ + k·adjusted_rating) / (Σ hᵢ + k)`, k = 3. Confirm it in `docs/decisions.md` for C to implement.
  - **Fallback:** if review fetching is too costly, or the Google check looks poor, the model only picks the reviews shown on cards.
- **B9. Evidence package (Fri 12/4).** `docs/evaluation.md` finished, plus 2–3 slide-ready charts sent to D.

**Delivers:**
- Reviews stub (done) and locked photo split (Sat 11/28).
- Labeling tool (Mon 11/30).
- `candidates.csv` + candidate images (Tue 12/1).
- Real reviews model (Wed 12/2).
- `labels.csv` (Thu 12/3).
- Evaluation results and charts (Fri 12/4).

**Depends on:**
- The CP1 detection decision (automatic adjustable box, 5% padding). Evaluation crops come from the hand-drawn `query_box`, so the detector choice doesn't change them.
- C's `serp.py` (applied from the patch on Sat 11/28) by Tue 12/1. **Fallback:** call SerpApi directly from a notebook using the same cache format.
- A's real matcher by Wed 12/2. **Fallback:** evaluate the SigLIP stub as "zero-shot SigLIP" and add A's model when it lands.
- A's `embed_images` (SigLIP part) by Sun 11/29, for the live baselines. **Fallback:** a minimal embedder inside `eval_live.py`.

**Done when:** the live comparison table with confidence intervals, agreement score, review-model metrics and charts are finished and handed to D.

---

## Stream C: Backend & Data Plumbing (Member 3)
**Mission:** make `/api/search` correct, fast, cached, and reachable from a phone, while protecting the free-tier quota.

- **C0. Apply the patch (Sat 11/28).** A Claude Code pass cleans up `backend/stream-c-backend.patch` and applies it as real files on `stream/c-backend` (run by C, or with C's agreement). Then `make test`, a PR to `main`, and the `.patch` file deleted.
- **C1. SerpApi + detector tests (1a–1b).** Answer the CP1 questions and record them in `docs/decisions.md`.
  - **1a:** about 15 searches. Note how often condition data is present.
  - **1b:** pick YOLO26 or YOLOE for the automatic box.
- **C2. Contract owner (0d).** Keep `schemas.py`, `types/api.ts` and the mock JSON matching. Write the CP1 contract PR (C1 and C7 changes) with the team.
- **C3. FastAPI skeleton (4a)** that serves the mock, with C1 error codes.
- **C4. `serp.py` with cache & quota log (4b).** Done in the patch. Also:
  - Post the remaining quota at each daily check-in.
  - Keep `SHOPPING_ENABLED=false` while developing.
  - Budget: about 50 Lens searches for B's real-photo set, with about 18% reserve (roadmap 0b).
- **C5. `detect.py` (4c).** Always return at least one box: the chosen detector, or a whole-image box. The user's adjusted box overrides it. Record the query crop and 5% padding in `docs/decisions.md`; the app and B's evaluation both score that crop.
- **C6. Matcher integration (4d).** `MATCHER_BACKEND=histogram|siglip` (default `histogram`). Install `requirements-models.txt` on the serving machine and the HF Space once A's SigLIP stub lands (Sun 11/29). Lazy imports only; CI stays torch-free.
- **C7. `ranking.py` + test vectors (4e, C7).** Copy the approved cases into `shared/ranking_test_vectors.json` (Sun 11/29) so D can match them. Add the USD-only pool filter in the pipeline.
- **C8. Text refinement (4f) & cached mode (4g).**
- **C9. Reviews integration (7e).** Fetch reviews for the top 2–3 products only, one page each (a fixed server setting), only if the quota budget allows. Cache them. Set `reviews_scanned`, and implement B's `trust_rating` formula from `docs/decisions.md`.
- **C10. Serving & hosting (4h).** FastAPI serves D's build, a Cloudflare tunnel provides HTTPS, and a Hugging Face Space is the backup.
- **C11. Swap in the real models (Wed 12/2), run every demo object end to end and cache it all (9a), then speed work (9b).** "Every demo object" includes the online demo images and planned refinements.
- **C12. Condition field (4i, by Mon 11/30).** Fill `condition` from Shopping fields and title keywords (Renewed / Refurbished / Used / Open box), otherwise null.
- **C13. Text-only search (4j, Thu 12/3, after CP2).** Text with no image → Shopping only, `mode: "text"`, null match fields, C7 on every USD-priced candidate.
- **C14 (only if the tripwire fires).** Take over A1/A3 (catalog, download, dedupe, split) from Sun 11/29 evening.

**Delivers:**
- Patch applied + contract PR (Sat 11/28 – Sun 11/29).
- Test results and detector choice (Sat 11/28).
- Ranking test vectors in `shared/` (Sun 11/29).
- `condition` field + live endpoint on the tunnel (Mon 11/30).
- Real models swapped in (Wed 12/2).
- Text-only search (Thu 12/3).
- Every demo query cached (Fri 12/4).

**Depends on:**
- A's SigLIP stub (Sun 11/29), then A's and B's real versions (Wed 12/2).
- **Fallback:** keep shipping with the stubs. The app works either way.

**Done when:** a phone on the hotspot gets correct results for every demo object, both live and with `DEMO_CACHED=1`.

---

## Stream D: Frontend & Demo Experience (Member 4)
**Mission:** make the ML visible and the demo hard to break.

**Core (by CP2, Wed 12/2):**
- **D1. Scaffold (5a).** React + Vite + TypeScript + Tailwind + PWA, built against the C1 mocks. Rename to **SnapShop** in the header and manifest.
- **D2. Image input & docked search bar (5b).** `capture` input, upload, pasting a screenshot, an image URL, and a text field on the home page.
  - After a search, the inputs dock into a corner `SearchBar` and stay editable.
  - **"Search again"** re-runs the search; never re-search automatically on edit.
- **D3. Adjustable detection overlay (5c).** Animated automatic box(es); tap to select, drag handles to move or resize. Whole-image box when nothing is detected. The adjusted box goes with the next search.
- **D4. Results: Items tab, cards, top-3 tabs (5d).**
  - **Groups:** Identical / Similar / None (collapsed).
  - **Cards:** listed and adjusted rating; `trust_rating` with "from N reviews" when present; a condition badge.
  - **Wording:** say "matched by image".
- **D5. Value scatter + slider (5e).** `frontend/src/lib/ranking.ts` must pass the approved test vectors.
- **D6. Pipeline animation & loading/empty/error states (5f).** Error states map C1's error codes.
- **D7. Switch to the live API (5g)**, through the tunnel, by Tue 12/1. `dev/mergeStandIns.ts` runs only in mock mode, or is removed, so it never adds fake products to live results.

**After the core:**
- **D8. Filter & sort menu (5h, Wed 12/2 – Thu 12/3).** In-browser filters, no extra searches:
  - Price/budget.
  - Retailer (normalized names).
  - Minimum review count and minimum rating.
  - Condition (hidden if no data).
  - An "identical only" toggle.
  - Sorting by price, adjusted rating or match score, and a "show more" button.
  - Filtering re-runs `ranking.ts` so the top-3 lists and scatter match.
  - **Not included:** a "reviews scanned" control (a server setting) and a per-page selector.
- **D9. Text-only search UI (5i, Thu 12/3).** Submit with text and no image. A "Text search, not visually verified" note, and no Identical/Similar grouping.
- **D10. Polish (9e)**, plus a cached-mode indicator so the team knows what the demo is using.
- **D11. Demo assets (10a, 10d).** Slide deck (filled with B's charts), the first draft of `demo/script.md` (owned object first, then an online image URL), and the backup video recorded at the freeze.
- **D12. Second labeler (Wed 12/2).** Double-label the 100 overlap items with B (about 10–15 extra minutes).

**Stretch, in priority order (start the top one at CP2 if the core is solid; CP3 decides what stays):**
- **D13. Suggestions tab (9f).** Attribute keywords pulled in the browser from identical/similar candidate titles. Tapping a keyword shows the matching loaded candidates; a "Search" button runs it as a refinement (1 search). No contract change.
- **D14. Live camera mode (9d).** MediaPipe in the browser, lock when the box is steady, and a bottom sheet of results. Demo it against the cache.
- **D15. Heatmap overlay UI (9c).** Shows A's heatmap, if A ships it.

**Delivers:**
- UI on the mocks (Sun 11/29).
- Adjustable box, scatter and docked search bar (Mon 11/30).
- UI on the live API (Tue 12/1).
- Filter menu and text-only UI (Thu 12/3).
- Slides draft (Sat 12/5).
- Backup video (Sun 12/6).

**Depends on:**
- C's live endpoint by Mon 11/30. **Fallback:** keep building on the mocks.
- The approved ranking test vectors in `shared/` (Sun 11/29). **Fallback:** build `ranking.ts` from C's proposed file.
- C's `condition` field by Mon 11/30. **Fallback:** hide the condition filter.
- B's charts by Fri 12/4. **Fallback:** use A's offline figures.

**Done when:** the full demo flow runs on a phone (photo → adjust box → results → filter), live and cached, and the slides plus video are ready.

---

## Parallel calendar

| Date | A: Vision ML | B: Eval & Language ML | C: Backend | D: Frontend & Demo |
|---|---|---|---|---|
| **Wed 11/25 – Thu 11/26** | **Everyone: kickoff (Stage 0), contracts C1–C7 locked, branches created** | | | |
| Fri 11/27 | Data test, `build_catalog.py` | Review data test, photo plan | SerpApi + detector tests | Scaffold, image input |
| **Sat 11/28 (CP1)** | Download, dedupe, splits. ResNet `embed_images` (done) | **Ship reviews stub** (done). Take photos, guidelines (done), **lock photo split** | **Claude Code pass applies the patch**, 1a/1b tests | Overlay, cards, top-3 tabs. Limit sample data to mock mode |
| | **Everyone: CP1 decisions locked; contract PR opened (C1, C2, C7, `CLAUDE.md`/`AGENTS.md` §5)** | | | |
| Sun 11/29 | **Ship SigLIP stub matcher + SigLIP `embed_images`.** Embeddings + baselines. **Tripwire (evening): catalog + splits on GitHub** | `reviews_prepare`, TF-IDF baseline, label tool | `detect.py` (automatic box), `MATCHER_BACKEND` + torch on serving machine, **vectors into `shared/`** | Adjustable box, scatter + slider, pipeline animation |
| Mon 11/30 | Hard negatives, train head | DistilBERT fine-tune, **labeling tool done** | **`condition` field**, cached mode, **tunnel live** | `ranking.ts` on vectors, docked search bar + "Search again" |
| Tue 12/1 | Tune, cutoffs, freeze model | **Collect Lens top-20s in ≥2 sittings + download images**, review-model evaluation, confirm trust_rating formula | Reviews integration (top 2–3, if quota allows), HF Space backup | **Switch to live API**, error states, phone testing |
| **Wed 12/2 (CP2)** | Test evaluation, **ship real matcher** | **Ship real reviews model.** Run labeling | **Swap in real models** | Filter & sort menu |
| | **Everyone: about 1–1.5 hours labeling (B and D double-label 100). Decide the price-outlier rule and D's first stretch goal** | | | |
| Thu 12/3 | Re-ranker features + training | `eval_live.py`, agreement score, send labels + candidates + images to A | Every demo object end to end, cache all, **text-only search** | Filter menu done, text-only UI, start Suggestions (stretch) |
| **Fri 12/4 (CP3)** | Re-ranker evaluation, heatmap function | **Evaluation package + charts** | Bug fixes, speed | Polish, cached-mode indicator, stretch in or out |
| Sat 12/5 | Re-ranker in or out, Q&A notes | Evidence slides with D, Q&A notes | Final caching, check backup host | Slides + script draft |
| **Sun 12/6 (CP4)** | **Everyone: code freeze, tag v1.0, record backup video, rehearsal #1** | | | |
| Mon 12/7 | **Everyone: rehearsals #2–3, teach-backs, venue and hotspot check** | | | |
| **Tue 12/8** | **Demo at 7pm** | | | |

---

## Sync rhythm
- **Daily 10-minute check-in** (async messages are fine). Each person covers what they shipped, what's next, any blocker, and whether a handoff is at risk. C adds the remaining SerpApi quota.
- **Checkpoints:**
  - **CP1 (Sat 11/28):** test outcomes and stubs on `main`, decisions locked, contract PR opened.
  - **Sun 11/29 evening:** Stream A tripwire (catalog + split files on GitHub).
  - **CP2 (Wed 12/2):** real models swapped in, and an end-to-end run on a phone. Price-outlier rule and D's first stretch goal decided.
  - **CP3 (Fri 12/4):** evaluation numbers in, decide stretch goals in or out.
  - **CP4 (Sun 12/6):** code freeze.
- **Contract changes:** proposed as a PR to `docs/contracts.md`, approved by everyone affected, and announced in the chat.

---

## Recommended breakdowns
1. **Stage 0 kickoff (everyone, first).** Contracts, repo, branches, decisions. All four streams depend on it.
2. **One breakdown per stream, split into two halves:**
   - **Part 1, through CP2 (Wed 12/2):** stubs, core build, real models swapped in.
   - **Part 2, CP2 → freeze:** evaluation, filters and text-only search, stretch goals, polish, demo assets.

That makes nine breakdowns in total. Each member can ask for their own stream's parts once Stage 0 is done.

---

## Changelog
- **2026-11-26 (TICKET-B01):** Stream B plan sync: object-based photo split, `candidates.csv` and local candidate images, blind labeling, new real-photo metrics with confidence intervals, three-tier review-model baselines. Cross-stream items X1–X9 were approved by the team, so none are marked "Proposed".
- **2026-11-28 (CP1 decisions):**
  - **Product scope:** renamed to SnapShop; four categories; owned + online demo objects (online images excluded from the real-photo set).
  - **Infrastructure:** free-tier quota rules; public HF repo.
  - **Contracts:** C1, C2 and C7 changes listed in each contract.
  - **Stream A:** A2 moved to Sun 11/29 with a SigLIP stub behind `MATCHER_BACKEND`; Sun-evening tripwire.
  - **Stream C:** C0 patch pass, C12 condition field, C13 text-only search, C14 tripwire takeover.
  - **Stream D:** reorganized into core / after-core / stretch, adding the docked search bar, adjustable box, filter menu and text-only UI; Suggestions is the top stretch goal and live camera moved down.
  - **Stream B:** B2/B5/B8b updates.
  - **Ownership table:** paths synced with the repo (`shared/`, `types/api.ts`, `CLAUDE.md`, `AGENTS.md`).