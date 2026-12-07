# Decisions

Every locked decision and every fallback used. **Contract file:** changes need team approval.

## Product
- **Target user:** budget-conscious shoppers, especially students, who see a product in person or online and want the same item at the best price. Problem: an oversaturated, overpriced market where visual search mixes look-alikes with exact matches and doesn't rank by price or trustworthy ratings.
- **Categories (4):** Home & Kitchen, Cell Phones & Accessories, Sports & Outdoors, Office Products. Fallback: drop Office Products if the Stage 1c data test is slow.
- **Demo objects:** 3–5 items the team owns from these categories (e.g. phone case, spatula, pen, water bottle), plus 2–3 online images of branded products used through the image-URL input. Online images are demo-only and are not part of the real-photo evaluation. List in `demo/objects.md`.
- **Project name:** SnapShop.
- **Results UX (Stream D):**
  - Inputs dock into an editable search bar after a search; "Search again" is explicit (never automatic).
  - Items tab (identical / similar / none).
  - Client-side filter & sort menu: price, retailer, minimum reviews, minimum rating, condition, identical-only.
  - Suggestions tab as a stretch goal, built from candidate titles in the browser.
  - "Reviews scanned" is a fixed server setting, not a user control.
- **Text-only search (supplementary, after CP2):**
  - Text with no image → Shopping only, no matcher.
  - `mode: "text"`, match fields null, results labelled "not visually verified".
  - Not part of any evaluation.

## Accounts & infrastructure
- **SerpApi plan:** free tier (250 searches/month, 50/hour), used conservatively. Switch to Starter ($25, 1,000/month) only if the reserve runs out.
  - **Budget:** Stage 1a ~15 · real-photo candidates ~50 (Lens only, at least 2 sittings because of the 50/hour cap) · demo caching ~40 · development ~80 · review fetching ~20 (only if quota remains) · reserve ~45.
  - **Rules:** develop on mocks/cache with `SHOPPING_ENABLED=false`; the UI never searches automatically; C reports the remaining quota at daily check-ins. Every call goes through `serp.py`'s quota log.
- **HF matcher repo:** public; name TBD (Stream A).

## Detection (CP1)
- **Detector choice:** the app always shows an automatic box the user can move and resize; YOLO26 vs. YOLOE picked by the Stage 1b test (TBD).
- **Fallback:** a whole-image box the user can resize when nothing is detected.
- **Query image for matching:** the matcher scores the crop of the selected box (or the whole image if there's no box), in the app and in every evaluation. Lens searches for evaluation candidates use the same crop. Crop padding: 5%.

## Matcher stub (C2)
- Zero-shot SigLIP 2 behind `MATCHER_BACKEND=siglip` (Stream A, by Sun 11/29); default `histogram`.
- torch/transformers are installed only on the serving machine and the HF Space, imported lazily; CI stays torch-free.
- Scores (s + 1) / 2. Placeholder cutoffs are never tuned on demo objects or real-photo test images.

## Ranking parameters (C7)
- **m, C, w:** m = median review count of the rated pool (min 1); C = mean rating of the rated pool; default w = 0.5.
- **Currency:** only USD prices are ranked.
- **Test vectors:** Stream C's 12 cases, approved Sat 11/28.
- **Price-outlier rule:** deferred to CP2.
- **trust_rating (locked Sat 11/28; Stream B confirms k by Tue 12/1; Stream C implements):** for a candidate with fetched reviews i = 1..n, stars rᵢ and helpfulness hᵢ = score_reviews(textᵢ): trust = (Σ hᵢ·rᵢ + k·adjusted_rating) / (Σ hᵢ + k), k = 1 (confirmed 2026-12-03, TICKET-B15). Null when no reviews were fetched. Fallback: if review fetching costs too much quota or the Google check looks poor, no trust_rating; the review model only picks which reviews appear on cards. Reviews are fetched for the top 2–3 products only, one page each (a fixed server setting).

## Labeling definitions
- **Real-photo labels:** identical / similar / none as defined in `labeling/guidelines.md` (v1.1). Identical = same model, any color/size/pack (same `parent_asin`), agreed with Stream A on Sat 11/28. Labels judge product identity, not whether the page is a store. File formats: `labeling/SCHEMA.md`.
- **Review helpfulness label (Stage 1a, Fri 11/27):** Amazon Reviews 2023, the four team categories (Electronics was also scanned but isn't used); reviews dated 2015-01 … 2021-12 (data ends 2023-09-14; later reviews haven't had time to collect votes). Helpful = ≥3 votes, not helpful = 0, 1–2 dropped. Natural prevalence 6.5%. Chosen from the vote-age curve and counts, not from any model result.

## Evaluation plan (pre-registered Thu 11/26, before any results)
Written before any real-photo or review-model result exists. Any later change is logged at the end of this section with its date and reason.

### Real-photo (live) evaluation (Stream B)
- **Unit:** one test photo. Its candidate pool is the top 20 Lens results for that photo (`labeling/candidates.csv`), minus candidates whose image failed to download (excluded for every method).
- **Methods** (same photos, same query crop, same candidates, same local images): Lens order · ResNet-50 cosine · zero-shot SigLIP 2 cosine · trained matcher (`Matcher.score`). The re-ranker is not in this table (see Re-ranker rule).
- **Primary metric:** NDCG@3 with linear graded gains (identical = 2, similar = 1, none = 0) and a log2 discount, the same definition as `sklearn.metrics.ndcg_score(k=3)`. The ideal ranking comes from that photo's evaluated pool. Reported as the mean over test photos.
- **Photos with no identical or similar candidate** have no defined NDCG. They're excluded from the ranking metrics and reported in the retrieval ceiling.
- **Secondary:** Hit@1 (top result is identical) · Precision@3 for identical · retrieval ceiling (share of test photos with at least one identical candidate in the pool; also with at least one identical-or-similar).
- **Primary comparisons:** matcher vs. Lens order, and matcher vs. zero-shot SigLIP.
- **Classification view:** 3-class confusion matrix, macro-F1, and identical precision/recall for the matcher at (a) the validation cutoffs in `thresholds.json` frozen at CP2 and (b) cutoffs tuned on calibration photos only. Baseline for this view: zero-shot SigLIP with cutoffs tuned on the same calibration photos.
- **Uncertainty:** bootstrap over test **objects** (all photos of a resampled object come along), 1,000 resamples, seed 0, percentile 95% intervals. Comparisons use a **paired** bootstrap of the difference (method − baseline) on the same resamples; a method is reported as better only if the 95% interval of the difference excludes 0.
- **Subgroups (descriptive only, no significance claims):** demo objects, clean vs. hard conditions, category.
- **Split:** by `object_id`, seed 42, stratified by category; every owned demo object goes to test (online demo images aren't in the real-photo set); about 10–15 photos (5–7 objects) go to calibration. Committed before any Lens candidates are collected.
- **Test discipline:** calibration photos may be used for tuning cutoffs and debugging. Test photos are only scored by frozen models. Every test run is logged in `docs/notes/stream-b.md` (date, model version, reason). No decision is tuned on test numbers.

### Label quality
- 100 candidates double-labeled by two people after a 10-item warm-up (excluded). Report Cohen's kappa, unweighted and linear-weighted (none < similar < identical). Disagreements on the overlap set are settled by discussion; settled labels are used.
  - The two double-labelers are B and D. (Amended 2026-12-06: A (Sid) replaced D, who was unavailable, before any label existed; see the Stream B Log, 2026-12-06 18:15.)

### Review-helpfulness model (Stream B)
- **Label:** helpful = at least 3 helpful votes, not helpful = 0 votes, 1–2 dropped, on reviews old enough to have collected votes. The exact threshold and date window come from the Stage 1a data check (Sat 11/28), recorded under Labeling definitions, and are not chosen from any model result.
- **Split:** exact-duplicate texts removed, then split by `parent_asin` 70/15/15; validation and test keep the natural class ratio.
- **Models:** length heuristic (the C3 stub, `length_score`) · TF-IDF + logistic regression · DistilBERT.
- **Primary metric:** PR-AUC (positive = helpful; a random model scores the positive rate). Secondary: macro-F1 at a cutoff chosen on validation, confusion matrix, PR curves. Test set used once, after the models are frozen. 95% intervals by bootstrap over test products.

### Re-ranker rule (Stream A)
The XGBoost re-ranker trains on team labels, so its results are reported **only** from out-of-fold predictions in cross-validation grouped by `object_id`. It never appears as a row in the held-out real-photo table. If it's switched on in the app, the write-up says the live table describes the matcher without the re-ranker.

### Cutoff ownership
Stream A owns `ml/artifacts/thresholds.json`. Stream B may compute cutoffs from calibration photos only and deliver them with evidence in `ml/artifacts/metrics/calibration_thresholds.json`. The team picks which pair ships at CP3 (Fri 12/4) and logs it here. The evaluation reports both pairs on the test photos.
- **2026-12-06, shipped pair:** similar = 0.84, identical = 0.875, for zero-shot SigLIP 2 (`MATCHER_BACKEND=siglip`, no trained head). Tuned by `eval_live.py --split calibration` on calibration photos only (10 photos, 5 objects, 200 candidates, query_box crops): macro-F1 0.367, vs 0.247 for labeling every candidate identical. Evidence: `ml/artifacts/metrics/calibration_thresholds.json`. It replaces the 0.80/0.60 placeholder, which was never tuned. Proposed by B, confirmed by A (Sid); committed by B with A's OK, together with a test-fixture fix. **Demo caveat:** the matcher barely separates identical from similar (calibration identical precision 0.58 vs a 59% base rate), so the badge is presented as ranking plus filtering out non-matches, not as a precise label.

### Change log for this plan
- 2026-11-28: Online demo images are demo-only and excluded from the real-photo set; the 'demo objects go to test' rule applies to owned objects. Reason: stock images are often the exact image Lens or Amazon already has, so they'd be trivially easy and possibly in the training catalog. Made before any real-photo results.

## Schedule decisions
- **Stream A tripwire:** if the catalog and split files aren't on GitHub by Sun 11/29 evening, Stream C takes over Stages 2a–2c and A focuses on Stage 3.
- **Stream C's patch:** applied as real files via TICKET-B09 (Sat 11/28).

## Fallbacks used

| Date | Area | Fallback | Why | Decided by |
|---|---|---|---|---|
| TBD | TBD | TBD | TBD | TBD |
