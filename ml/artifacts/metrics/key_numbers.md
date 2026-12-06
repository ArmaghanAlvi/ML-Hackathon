# Key numbers

Written by `ml/src/live_examples.py pack` on 2026-12-05. Brackets are 95% intervals. "Better" or "worse" means the whole interval of the difference is above or below 0. Don't edit by hand: run it again.

## 1. Review model

- The review test set was scored once (1 test run), on 2026-12-03 (`ml/artifacts/metrics/reviews.json`).
- Test set: 16,000 reviews from 11,832 products; 6.2% are helpful, so random order would score PR-AUC 0.062 (`ml/artifacts/metrics/reviews.json`).
- DistilBERT + length: test PR-AUC 0.319 [0.289, 0.348] (`ml/artifacts/metrics/reviews.json`).
- DistilBERT (shipped): test PR-AUC 0.314 [0.284, 0.342] (`ml/artifacts/metrics/reviews.json`).
- TF-IDF + logistic regression: test PR-AUC 0.305 [0.274, 0.335] (`ml/artifacts/metrics/reviews.json`).
- Review length only: test PR-AUC 0.291 [0.263, 0.320] (`ml/artifacts/metrics/reviews.json`).
- Test PR-AUC: TF-IDF + logistic regression is better than Review length only, difference +0.014 [+0.002, +0.026] (`ml/artifacts/metrics/reviews.json`).
- Test PR-AUC: DistilBERT (shipped) is better than Review length only, difference +0.022 [+0.009, +0.036] (`ml/artifacts/metrics/reviews.json`).
- Test PR-AUC: DistilBERT + length is better than Review length only, difference +0.028 [+0.019, +0.036] (`ml/artifacts/metrics/reviews.json`).
- Validation PR-AUC: DistilBERT (shipped) is better than TF-IDF + logistic regression, difference +0.020 [+0.006, +0.036] (`ml/artifacts/metrics/reviews_selection.json`).
- Validation PR-AUC: no clear difference between DistilBERT + length and DistilBERT (shipped), difference +0.004 [−0.005, +0.010] (`ml/artifacts/metrics/reviews_selection.json`).
- DistilBERT (shipped) was chosen on validation by a rule written down beforehand; test was opened only after that (`ml/artifacts/metrics/reviews_selection.json`).

## 2. Real-photo set and labels

- Photos: not available yet (`labeling/queries/manifest.csv`).
- Labels: not available yet (`labeling/labels_summary.json`).
- Labeler agreement (kappa): not available yet (`ml/artifacts/metrics/agreement.json`).

## 3. Live ranking (real photos)

- Live ranking: not available yet (`ml/artifacts/metrics/live.json`).

## 4. Labeling view (identical / similar / none)

- Labels from scores: not available yet (`ml/artifacts/metrics/live.json`).
