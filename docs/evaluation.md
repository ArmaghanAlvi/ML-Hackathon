# Evaluation

## Offline (Stream A)
TBD: Recall@1/@5 on test for ResNet-50, zero-shot SigLIP 2, trained head; PR curve, ROC-AUC.

## Real-photo (live) evaluation

**Results:** none yet. They go here after the test run on labeled photos.

This measures how well our matcher ranks Google Lens results for photos we took ourselves. The plan was fixed before any results, in `docs/decisions.md`. The code is `ml/src/eval_live.py`.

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
- The model learned from Amazon votes, but the app scores reviews found through Google. We haven't measured how well it transfers.
- Training had 25% helpful reviews instead of the real 6.2%, so the scores run too high as probabilities. Their order is what counts.
- DistilBERT reads only the first 256 tokens of a review.
- Votes also depend on how many people saw a review, so "0 votes" doesn't always mean "not helpful".
- DistilBERT's checkpoint was also picked on validation, so its validation score is slightly optimistic. The test score isn't.

## Re-ranker (Stream A)
TBD: grouped CV, NDCG@3 and precision@3 vs. Lens order and matcher alone.

## Error analysis
TBD: 5–10 categorized failures.

## Limitations
TBD
