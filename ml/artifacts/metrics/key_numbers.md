# Key numbers

Written by `ml/src/live_examples.py pack` on 2026-12-07. Brackets are 95% intervals. "Better" or "worse" means the whole interval of the difference is above or below 0. Don't edit by hand: run it again.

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

- 34 photos of 17 objects (6 demo objects): 10 calibration and 24 test photos (`labeling/queries/manifest.csv`).
- 680 labels: 398 identical, 255 similar, 27 none; 33 settled by discussion (`labeling/labels_summary.json`).
- Labeler agreement on 100 overlap items: Cohen's kappa 0.377 unweighted and 0.413 linear-weighted; the same label 67% of the time (`ml/artifacts/metrics/agreement.json`).

## 3. Live ranking (real photos)

- Live test run 1, on 2026-12-07, code a949da8 (`ml/artifacts/metrics/live.json`).
- 24 test photos of 12 objects, 480 labeled candidates; 0 photos have no identical or similar candidate, so 24 are ranked (`ml/artifacts/metrics/live.json`).
- Retrieval ceiling: 100% of test photos have an identical candidate [100%, 100%], and 100% have an identical or similar one [100%, 100%] (`ml/artifacts/metrics/live.json`).
- No method can reach a Hit@1 above 1.000: that's the share of ranked photos with an identical candidate (`ml/artifacts/metrics/live.json`).
- Lens order: NDCG@3 0.844 [0.754, 0.929], Hit@1 0.750 [0.542, 0.958] (`ml/artifacts/metrics/live.json`).
- ResNet-50: NDCG@3 0.853 [0.760, 0.938], Hit@1 0.750 [0.542, 0.958] (`ml/artifacts/metrics/live.json`).
- SigLIP 2, zero-shot: NDCG@3 0.867 [0.799, 0.930], Hit@1 0.667 [0.458, 0.875] (`ml/artifacts/metrics/live.json`).
- Ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos): NDCG@3 0.867 [0.799, 0.930], Hit@1 0.667 [0.458, 0.875] (`ml/artifacts/metrics/live.json`).
- NDCG@3: no clear difference between ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos) and Lens order, difference +0.023 [−0.031, +0.083] (`ml/artifacts/metrics/live.json`).
- Hit@1: no clear difference between ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos) and Lens order, difference −0.083 [−0.250, +0.083] (`ml/artifacts/metrics/live.json`).
- NDCG@3: no clear difference between ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos) and SigLIP 2, zero-shot, difference +0.000 [+0.000, +0.000] (`ml/artifacts/metrics/live.json`).
- Hit@1: no clear difference between ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos) and SigLIP 2, zero-shot, difference +0.000 [+0.000, +0.000] (`ml/artifacts/metrics/live.json`).
- NDCG@3 (secondary): no clear difference between ResNet-50 and Lens order, difference +0.008 [−0.054, +0.083] (`ml/artifacts/metrics/live.json`).
- Hit@1 (secondary): no clear difference between ResNet-50 and Lens order, difference +0.000 [−0.208, +0.250] (`ml/artifacts/metrics/live.json`).
- NDCG@3 (secondary): no clear difference between SigLIP 2, zero-shot and Lens order, difference +0.023 [−0.031, +0.083] (`ml/artifacts/metrics/live.json`).
- Hit@1 (secondary): no clear difference between SigLIP 2, zero-shot and Lens order, difference −0.083 [−0.250, +0.083] (`ml/artifacts/metrics/live.json`).

## 4. Labeling view (identical / similar / none)

- Ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos), validation cutoffs (similar from 0.600, identical from 0.800): macro-F1 0.263; identical precision 0.588, recall 0.968 on test (`ml/artifacts/metrics/live.json`).
- Ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos), calibration cutoffs (similar from 0.840, identical from 0.875): macro-F1 0.355; identical precision 0.590, recall 0.736 on test (`ml/artifacts/metrics/live.json`).
- SigLIP 2, zero-shot, calibration cutoffs (similar from 0.840, identical from 0.875): macro-F1 0.355; identical precision 0.590, recall 0.736 on test (`ml/artifacts/metrics/live.json`).
- Calibration cutoffs were tuned on 10 calibration photos (200 candidates) on 2026-12-07, never on test photos (`ml/artifacts/metrics/calibration_thresholds.json`).
