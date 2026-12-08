# Evaluation

## Offline (Stream A)

We evaluated the two frozen backbones once on the held-out catalog split of 1,500 images from 750 products. Each query ranked all other images in the split. Recall@K measures the share of queries with another image of the same product among the first K results.

| Model | Recall@1 | Recall@5 |
|---|---:|---:|
| ResNet-50 | 39.0% | 51.9% |
| Frozen SigLIP 2 | **73.8%** | **83.5%** |

Frozen SigLIP 2 retrieved the correct product in the top five for 1,253 of 1,500 queries, compared with 779 for ResNet-50. That is a gain of 31.6 percentage points in Recall@5. The trained projection head reached 50.5% Recall@1 and 64.8% Recall@5 on [catalog validation](../ml/artifacts/metrics/train_head.json). We selected frozen SigLIP 2 on validation and evaluated the two frozen backbones on the held-out catalog.

Across all 1,124,250 unordered catalog test pairs, 750 shared a product ID. For this binary same-product task, frozen SigLIP 2 achieved 0.496 average precision and 0.975 ROC-AUC. At the shipped `identical` cutoff of 0.875, precision was 9.4% and recall was 76.0%. These pairwise results describe the full catalog gallery. The real-photo results below use candidates prefiltered by Lens.

## Real-photo (live) evaluation

**Result (test run 1, ours = zero-shot SigLIP 2):** we searched 34 photos of 17 objects from the four team categories with Google Lens: 10 calibration photos (5 objects) and 24 test photos (12 objects). Lens's top 20 contained an identical product for every test photo, so the retrieval ceiling is 100%. On the test photos, re-ranking Lens's results with ours gave NDCG@3 0.867 vs. 0.844 for Lens order (difference +0.023 [−0.031, +0.083]) and Hit@1 0.667 vs. 0.750 (difference −0.083 [−0.250, +0.083]): no clear difference on either. At the cutoffs the app ships, 59.0% of the candidates ours calls identical really are, while 58.3% of all test candidates are identical (280 of 480), so the badge is shown as ranking plus filtering, not as a precise label.

This measures how well our matcher ranks Google Lens results for photos we took ourselves. The plan was fixed before any results, in `docs/decisions.md`. The code is `ml/src/eval_live.py`.

### Results: test run 1, ours = zero-shot SigLIP 2
**"Ours" in this section is zero-shot SigLIP 2**, the frozen backbone the demo runs (Log, 2026-12-06 03:20). The trained projection head is evaluated offline by Stream A; it was never run on these real photos. In `live.json`, `matcher` and `siglip_zeroshot` are the same model, so their rows are identical.

Every test photo had at least one identical candidate in Lens's top 20, and so at least one identical-or-similar one: the retrieval ceiling is 100% [100%, 100%] for both. So this table measures ordering only: Lens always found the product, and the question is which method puts it on top. All numbers below come from `ml/artifacts/metrics/live_table.md` and `live.json` unless another file is named.

#### The set
| Split | Objects | Photos | Cell Phones & Acc. | Home & Kitchen | Office Products | Sports & Outdoors |
|---|---|---|---|---|---|---|
| Calibration | 5 | 10 | 2 | 4 | 2 | 2 |
| Test | 12 | 24 | 4 | 6 | 8 | 6 |

*Photos per category. Source: `labeling/queries/manifest.csv`, split from `labeling/queries/split_lock.json`.*

- **Two photos per object.** The split is by object, with seed 42, and was locked on 2026-12-06 before any Lens search.
- **Conditions** (`labeling/queries/photo_meta.csv`):
  - Test: 12 clean, 4 cluttered, 3 occluded, 2 in hand, 2 low light and 1 at an angle.
  - Calibration: 5 clean, 2 at an angle, 2 in hand and 1 low light.
- **Demo objects:** 6 (iPhone 17 case, Pentel GraphGear 1000 pencil, Pentel Hi-Polymer eraser, TI-84 Plus CE, Apple 20W USB-C charger, Iron Flask water bottle). All 12 of their photos are in test, as the plan requires.
- **Searches:** one Lens search per photo, 34 in total, on 2026-12-06 (`labeling/lens_cache/collection_log.csv`). Each search used the hand-drawn query box with 5% padding, the same crop the app sends. Each returned 59 or 60 visual matches, and the top 20 became the candidate pool.
- **Candidates:** 680, all with an image (671 full-size, 9 thumbnail-only). None had to be left out (`labeling/candidates.csv`).

#### Labels and agreement
Two people labeled the candidates blind: B and A (Sid). D was meant to be the second labeler but was unavailable, so A replaced D before any label existed (Log, 2026-12-06 18:15). Each person labeled their own photos, and both labeled the same 100 candidates.

| Agreement on the 100 overlap items | Value |
|---|---|
| Cohen's kappa, unweighted | 0.377 |
| Cohen's kappa, linear-weighted | 0.413 |
| Same label | 67% |
| Disagreements, settled by discussion | 33 |

*Source: `ml/artifacts/metrics/agreement.json`, measured before any discussion; settled labels from `labeling/labels_summary.json`.*

- **The disagreements:** 27 of the 33 were identical vs. similar, and 6 were similar vs. none. No item was labeled identical by one person and none by the other (confusion matrix in `agreement.json`). `disagreements.csv` has no notes, so we can't say which guideline rule caused them.
- **A different line between identical and similar:** on the items each person labeled alone, B called 53% identical and A 67% (Log, 2026-12-06 20:45). So the two labelers drew the identical/similar line in different places. The Robustness paragraph below checks whether this changes the main comparison.

| Labels | Identical | Similar | None | Total |
|---|---|---|---|---|
| Calibration | 118 | 70 | 12 | 200 |
| Test | 280 | 185 | 15 | 480 |
| All | 398 | 255 | 27 | 680 |

*Source: `labeling/labels_summary.json`.*

#### Ranking
*Test photos, 24 of them, all ranked. Ours = zero-shot SigLIP 2; the trained projection head is evaluated offline by Stream A.*

| Method | NDCG@3 [95%] | Hit@1 [95%] | P@3 identical [95%] |
|---|---|---|---|
| Lens order | 0.844 [0.754, 0.929] | 0.750 [0.542, 0.958] | 0.681 [0.514, 0.833] |
| ResNet-50 | 0.853 [0.760, 0.938] | 0.750 [0.542, 0.958] | 0.694 [0.528, 0.861] |
| SigLIP 2, zero-shot | 0.867 [0.799, 0.930] | 0.667 [0.458, 0.875] | 0.722 [0.583, 0.861] |
| **Ours (= zero-shot SigLIP 2)** | 0.867 [0.799, 0.930] | 0.667 [0.458, 0.875] | 0.722 [0.583, 0.861] |

*Paired differences on the same redraws of objects. Ours = zero-shot SigLIP 2.*

| Comparison | NDCG@3 difference [95%] | Hit@1 difference [95%] | Result |
|---|---|---|---|
| Ours vs. Lens order | +0.023 [−0.031, +0.083] | −0.083 [−0.250, +0.083] | no clear difference |
| Ours vs. SigLIP 2, zero-shot | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | same model, so no difference by construction |
| ResNet-50 vs. Lens order (secondary) | +0.008 [−0.054, +0.083] | +0.000 [−0.208, +0.250] | no clear difference |

- **Ours vs. Lens order:** no clear difference on NDCG@3, and no clear difference on Hit@1. Both intervals include 0.
- **What this means:** re-ranking with zero-shot SigLIP 2 keeps the top 3 about as good as Google's own order, which is already strong when the product is in the pool. With 24 photos of 12 objects the intervals are wide, so only a large difference could show up.
- **Hit@1's best possible value is 1.000**, because every ranked photo has an identical candidate.

![NDCG@3 and Hit@1 on the 24 test photos, with 95% intervals](../ml/artifacts/figures/live_comparison.png)

*"Our matcher" in the figure is zero-shot SigLIP 2.*

**Robustness: per-labeler check.** We decided before the test run (Log, 2026-12-06 20:45) to repeat the main comparison separately on the 12 test photos labeled by B and the 12 labeled by A, because the two drew the identical/similar line differently. The script was written before the test run but committed after it, unchanged. The ordering note in the Log (2026-12-06 21:30) records this. The check only regroups the per-photo results; it changes no score, cutoff or label (`ml/artifacts/metrics/live_by_labeler.md`).

| Test photos labeled by | Photos | Ours vs. Lens order, NDCG@3 [95%] | Ours vs. Lens order, Hit@1 [95%] |
|---|---|---|---|
| B | 12 | +0.076 [−0.004, +0.198], no clear difference | +0.000 [−0.214, +0.231], no clear difference |
| A | 12 | −0.031 [−0.104, +0.040], no clear difference | −0.167 [−0.556, +0.143], no clear difference |

*Ours = zero-shot SigLIP 2. A photo's labeler is whoever labeled most of its candidates.*

There's no clear difference in either half. The NDCG@3 point estimates go in opposite directions (+0.076 for B's photos, −0.031 for A's). With 12 photos per half (9 objects each, partly the same ones), we can't separate an effect of the labeler from an effect of the photos.

#### Labeling view (identical / similar / none)
*All 480 test candidates. Ours = zero-shot SigLIP 2; the trained projection head is evaluated offline by Stream A.*

| Cutoffs | Similar from / identical from | Macro-F1 | Identical: precision | Identical: recall |
|---|---|---|---|---|
| Placeholder in `thresholds.json` (the "validation cutoffs" row) | 0.600 / 0.800 | 0.263 | 0.588 | 0.968 |
| **Calibration cutoffs (shipped)** | 0.840 / 0.875 | 0.355 | 0.590 | 0.736 |

- **The "validation cutoffs" row isn't a real result.** `thresholds.json` still held the 0.80/0.60 placeholder at test run 1, and it was never tuned, so `live.json` warns that this row means nothing.
- **The app ships the calibration cutoffs.** They are similar 0.84 and identical 0.875, tuned on the 10 calibration photos only. The team's choice is logged under Cutoff ownership in `docs/decisions.md`.
- **The baseline for this view,** zero-shot SigLIP 2 at the same calibration cutoffs, is the same model, so its row is identical (`live_table.md`).
- **The identical badge is barely more precise than chance:** 0.590 of the candidates ours calls identical are identical. Of all 480 test candidates, 280 (0.583) are identical (`labeling/labels_summary.json`).
  - So the matcher barely separates identical from similar.
  - The app presents the badge as ranking plus filtering out non-matches, not as a precise label (`docs/decisions.md`).
  - Of the 15 candidates people labeled none, the calibration cutoffs label 5 none and 9 identical. And 27 identical candidates get labeled none (confusion matrix below).

![Confusion matrices on the 480 test candidates, at the placeholder (left) and calibration (right) cutoffs](../ml/artifacts/figures/confusion_matrix.png)

*Rows: people's label; columns: ours (zero-shot SigLIP 2). The left panel, titled "validation cutoffs", uses the untuned placeholder.*

#### Subgroups (descriptive only)
*Mean over the photos in each group, no intervals and no "better" claims. Ours = zero-shot SigLIP 2.*

| Group | Photos | Lens order: NDCG@3 / Hit@1 | ResNet-50: NDCG@3 / Hit@1 | Ours: NDCG@3 / Hit@1 |
|---|---|---|---|---|
| Demo objects | 12 | 0.885 / 0.833 | 0.956 / 1.000 | 0.895 / 0.833 |
| Other objects | 12 | 0.804 / 0.667 | 0.750 / 0.500 | 0.840 / 0.500 |
| Clean photos | 12 | 0.809 / 0.750 | 0.850 / 0.833 | 0.897 / 0.750 |
| Hard photos (any other condition) | 12 | 0.880 / 0.750 | 0.856 / 0.667 | 0.837 / 0.583 |
| Cell Phones and Accessories | 4 | 0.941 / 1.000 | 0.934 / 1.000 | 0.904 / 1.000 |
| Home and Kitchen | 6 | 0.809 / 0.833 | 0.769 / 0.500 | 0.914 / 0.667 |
| Office Products | 8 | 0.890 / 0.750 | 0.886 / 0.875 | 0.908 / 0.875 |
| Sports and Outdoors | 6 | 0.755 / 0.500 | 0.839 / 0.667 | 0.741 / 0.167 |

Each group has 4 to 12 photos, so these are only descriptions. Ours had its lowest Hit@1 on Sports and Outdoors (0.167). Five of the eight failures in the Error analysis below are Sports and Outdoors photos: the dumbbell, both foam roller photos and both water bottle photos (`ml/artifacts/metrics/error_analysis.csv`).

#### Test-run record
- **Run:** `run_number` 1, on 2026-12-06 at 21:21 EST (`created_at` 2026-12-07 02:21 UTC in `live.json`). Code `a949da8`.
- **Ours:** zero-shot SigLIP 2 (`MATCHER_BACKEND=siglip`, no weights), as decided before collection (Log, 2026-12-06 03:20).
- **Reason:** "first real-photo test run; ours = zero-shot SigLIP 2 (frozen backbone, as the demo runs); cutoffs tuned on calibration photos".
- **Ordering note** (Log, 2026-12-06 21:30): the calibration outputs and the per-labeler script were committed after the run. The run used the calibration cutoffs recorded in `live.json`, and nothing was re-run.
- **No second run is expected,** because Stream A is keeping frozen SigLIP 2 for the demo. Every test run is listed in the [Log](notes/stream-b.md#log).

### Method
- **Task:** each method ranks the same labeled Lens candidates (up to 20) for the same photo, using the same crop of the product. Candidates whose image couldn't be downloaded are left out for every method.
- **Methods:** Lens order, ResNet-50, zero-shot SigLIP 2, and our matcher.
- **Main metric:** NDCG@3, which scores the top 3 results (identical counts 2, similar 1). Also Hit@1 (the top result is identical) and Precision@3 for identical.
- **Photos with no identical or similar candidate** can't be ranked. They count in the retrieval ceiling, the share of photos where Lens found the product at all.
- **Labels:** our matcher also labels each candidate identical, similar or none. We report this at Stream A's cutoffs (`thresholds.json`) and at cutoffs tuned on the calibration photos. These numbers cover all test photos.
- **Labeler agreement:** Cohen's kappa (unweighted and linear-weighted) between the two people who label the same 100 candidates. `labeling/agreement.py` computes it, and it's reported here with the results.
- **Uncertainty:** 95% intervals from redrawing the objects 1,000 times; all photos of an object move together. One method is called better than another only if the whole interval of the difference is above 0. Label results and subgroups have no intervals.

### Details
- **Tied scores:** tied candidates share the average of their values, as in sklearn's `ndcg_score`. Scores are rounded to 6 decimals first, so the same image twice is a tie.
- **Calibration cutoffs:** every pair from 0 to 1 in steps of 0.005, with similar ≤ identical. The pair with the highest macro-F1 over all calibration candidates wins. If several are equally good, we take the one closest (Euclidean distance) to the mean of all the best pairs.
- **Skipped redraws:** if none of the photos in a redraw can be ranked, it's skipped. `live.json` says how many were.
- **Line in the Hit@1 chart:** the best possible Hit@1 on the ranked photos. The retrieval ceiling covers all photos, so it's given below the chart instead.
- **Candidate images:** for Lens results, the app tries the full-size image first and then the thumbnail. Our collected copies were downloaded in the same order. Two differences remain:
  - Our copies were saved again as JPEG (quality 95).
  - The app also scores Google Shopping results, which only have thumbnails. They aren't part of this evaluation.

### Running it
Set up `.venv-models` first (commands in `docs/notes/stream-b.md`), and replace `DIR` with the folder of the trained matcher's weights.

Tune the cutoffs on the calibration photos:
```bash
.venv-models/bin/python ml/src/eval_live.py --split calibration --matcher-weights DIR
```
Check that everything is ready for the test run. This scores nothing, writes nothing and doesn't use up a test run:
```bash
.venv-models/bin/python ml/src/eval_live.py --split test --matcher-weights DIR --check
```
Run the test. This adds a line to the Log in `docs/notes/stream-b.md`:
```bash
.venv-models/bin/python ml/src/eval_live.py --split test --matcher-weights DIR --reason "final matcher"
```

**More than one test run is allowed only for a newly frozen model**, for example Stream A's trained matcher. Changing the backend, cutoffs or methods because of test numbers isn't allowed. `run_number` in `live.json` says which run the results come from.

### Synthetic data
We tested the code on generated pictures (`labeling/synthetic.py --for-eval`). **Those results only check that the code works. They say nothing about real accuracy.**

## Review helpfulness model

**Result:** on the test set, DistilBERT finds helpful reviews a little better than review length alone (PR-AUC 0.314 vs. 0.291; random order would score 0.062). The gain is small but clearly above zero.

**Task and data.** Predict whether a review is helpful (3 or more votes) or not (0 votes), from its text. The data is Amazon Reviews 2023, four categories, dated 2015–2021. Splits are by product, so no product is in two of them. Training has 60,000 reviews, 25% of them helpful. Validation and test have 16,000 each, with the real share of helpful reviews (6.2%).

**Candidates**
- `length_lr`: logistic regression on the review's word count.
- `tfidf_lr`: TF-IDF words and word pairs, with logistic regression.
- `distilbert`: fine-tuned DistilBERT.
- `distilbert_len`: DistilBERT's score combined with the word count, fit on products DistilBERT never trained on.

**Ship rule, written down on 2026-12-02 at 22:10 EST, before any DistilBERT result:** the highest validation PR-AUC wins, but a text model must beat `length_lr` with a 95% interval above 0. If two text models tie, the simpler one ships. Intervals come from resampling whole products 1,000 times.

### Validation (used to choose)
| Model | PR-AUC [95% interval] | Minus `length_lr` [95% interval] | ROC-AUC | Macro-F1 |
|---|---|---|---|---|
| `length_lr` | 0.300 [0.272, 0.332] | – | 0.804 | 0.654 |
| `tfidf_lr` | 0.299 [0.270, 0.331] | −0.002 [−0.013, +0.011] | 0.796 | 0.660 |
| **`distilbert`** (shipped) | 0.319 [0.288, 0.354] | +0.019 [+0.006, +0.033] | 0.816 | 0.665 |
| `distilbert_len` | 0.322 [0.293, 0.357] | +0.022 [+0.014, +0.030] | 0.818 | 0.666 |

**Decision:** `distilbert` and `distilbert_len` both beat length, but tied with each other (difference −0.005 to +0.010), so the simpler `distilbert` ships.

### Test (opened once, after the choice)
| Model | PR-AUC [95% interval] | Minus `length_lr` [95% interval] | ROC-AUC | Macro-F1 |
|---|---|---|---|---|
| `length_lr` | 0.291 [0.263, 0.320] | – | 0.804 | 0.647 |
| `tfidf_lr` | 0.305 [0.274, 0.335] | +0.014 [+0.002, +0.026] | 0.803 | 0.649 |
| **`distilbert`** (shipped) | 0.314 [0.284, 0.342] | +0.022 [+0.009, +0.036] | 0.820 | 0.658 |
| `distilbert_len` | 0.319 [0.289, 0.348] | +0.028 [+0.019, +0.036] | 0.821 | 0.659 |

Macro-F1 uses the cutoffs chosen on validation. At its cutoff, `distilbert` flags 955 test reviews; 36% of them are helpful, and they cover 35% of all helpful reviews.

![PR curves on the test set](../ml/artifacts/figures/reviews_pr_curves.png)

**PR-AUC per category (test)**

| Category | Helpful reviews | `length_lr` | `tfidf_lr` | `distilbert` | `distilbert_len` |
|---|---|---|---|---|---|
| Cell Phones and Accessories | 3.8% | 0.215 | 0.234 | 0.248 | 0.242 |
| Home and Kitchen | 7.3% | 0.278 | 0.305 | 0.297 | 0.307 |
| Office Products | 5.9% | 0.319 | 0.315 | 0.323 | 0.329 |
| Sports and Outdoors | 7.7% | 0.363 | 0.359 | 0.374 | 0.384 |

Cell phone accessories are hardest, partly because the fewest reviews there are helpful. `distilbert` beats `length_lr` in all four categories.

### In the product
- **Default:** `length_lr`. It needs no extra packages and takes well under a millisecond.
- **DistilBERT** runs only if `REVIEWS_BACKEND=distilbert` is set and torch and the weights are installed. It scores 30 reviews in 0.15 s on a laptop CPU (Apple silicon), after a 2 s load. If it can't load, `length_lr` takes over.
- **`trust_rating` uses k = 1** (confirmed 2026-12-03). At the scores above, 5 reviews then count about as much as the prior rating.

### Limitations
Moved to [Limitations → Stream B](#stream-b-1) at the end of this file.

## Re-ranker (Stream A)
TBD: grouped CV, NDCG@3 and precision@3 vs. Lens order and matcher alone.

## Error analysis
TBD: 5–10 categorized failures.

### Stream B
Failures of ours (zero-shot SigLIP 2) on the 24 test photos of live test run 1. A failure is a photo where ours' top result isn't identical (Hit@1 = 0). The kind of failure is set automatically, and the cause and note were written by B. Source: `ml/artifacts/metrics/error_analysis.csv`.

| Kind of failure | Photos |
|---|---|
| `ceiling_none`: Lens found nothing identical or similar | 0 |
| `ceiling_no_identical`: Lens found only similar products | 0 |
| `ranking`: an identical candidate was in the pool, but ours didn't put it first | 8 |

| Cause (`category_human`) | Photos |
|---|---|
| Occlusion (towel, cloth, hand) | 3 |
| Clutter | 1 |
| Lighting | 1 |
| Angle | 1 |
| Near-identical model | 1 |
| Label ambiguous (possible labeling miss) | 1 |

- **All 8 are near misses in ranking.** Ours' #1 was similar in all 8, never none. An identical candidate was in ours' top 3 in 7 of 8. The exception is `foam_roller_02`, taken in low light, where neither ours nor Lens had an identical candidate in its top 3.
- **Half the time Lens got it right:** Lens had an identical candidate at #1 on 4 of the 8. On the other 4, Lens missed too.
- **Occlusion is the most common cause (3 of 8):** a towel, a cloth or a hand hides part of the product.
- **Two misses involve close look-alikes:** a closely related Dr. Grip model (labeled similar), and the same water bottle design in a brighter blue. The guidelines count a different color of the same model as identical, so the bottle candidate may be a labeling miss rather than a model miss. No label was changed after the test run.
- **Demo object:** both water bottle photos were missed by ours and by Lens.

![Two test examples: a success and a failure](../ml/artifacts/figures/live_examples.png)

*Ours = zero-shot SigLIP 2. Border colors are the people's labels, and #n is the Lens position.*
- **Success, `silicone_spatula_01` (clean):** Lens's #1 is a different spatula, labeled none. Ours' top 3 are all identical, so re-ranking fixed Google's first result.
- **Failure, `farberware_measuring_cups_02` (occluded):** a towel covers the cups. Ours' #1 is a different, multicolored set (similar), and the identical set is ours' #2. Lens had it right at #1.

## Limitations
TBD

### Stream B
**Real-photo evaluation**
- **Small set:** 24 test photos of 12 objects. The intervals are wide; for example, ours minus Lens order on NDCG@3 runs from −0.031 to +0.083. Only a large difference could have shown up.
- **Small calibration set:** the cutoffs were tuned on only 10 photos of 5 objects. Those photos have just 12 candidates labeled none.
- **Labels made by the team:** kappa is 0.377 (0.413 linear-weighted) on 100 overlap items. The two labelers also drew the identical/similar line differently: alone, B called 53% of items identical and A 67%. The per-labeler check found no clear difference vs. Lens order in either half, but each half has only 12 photos. The guidelines count a different color or size of the same model as identical; at least one test candidate (the water bottle in a brighter blue) looks labeled similar against that rule.
- **The error causes are one person's judgment** (B's, in `error_analysis.csv`).
- **Lens's top 20 only:**
  - Each Lens search returned 59 or 60 visual matches. The plan, set beforehand, evaluates only the top 20.
  - The app also shows Google Shopping results, which only have thumbnails. Those aren't evaluated.
- **Hand-drawn query boxes:** every query is a box drawn by hand around the product. Whole-image queries, which a user gets by not adjusting the box, weren't evaluated.
- **Photos from the team's own homes:** a few rooms, lighting setups and backgrounds.
- **One test run:** each frozen model gets one test run. Run 1 is the only one.
- **"Ours" is zero-shot SigLIP 2.** The trained projection head is evaluated offline by Stream A and was never run on these real photos. The labeling view shows that ours barely separates identical from similar: identical precision is 0.590, against 280 of 480 (0.583) test candidates being identical.
- **The "validation cutoffs" row means nothing:** it uses the untuned 0.80/0.60 placeholder that `thresholds.json` held at run 1.

**Review helpfulness model** (moved here from the review section; unchanged in meaning)
- The model learned from Amazon votes, but the app scores reviews found through Google. We haven't measured how well it transfers.
- Training had 25% helpful reviews instead of the real 6.2%, so the scores run too high as probabilities. Their order is what counts.
- DistilBERT reads only the first 256 tokens of a review.
- Votes also depend on how many people saw a review, so "0 votes" doesn't always mean "not helpful".
- DistilBERT's checkpoint was also picked on validation, so its validation score is slightly optimistic. The test score isn't.
