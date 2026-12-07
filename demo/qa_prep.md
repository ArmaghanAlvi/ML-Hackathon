# Q&A prep (Stream D, Stage 10e)

Each person answers questions about their own stream's code.

## Why not Google Lens?
TBD

## How did you prevent leakage?
TBD

**Stream B:** For the review model:
- **Split by product:** reviews are split by product (`parent_asin`), so no product is in two splits. Exact duplicate texts were removed first, so no text is in two splits either.
- **Chosen on validation:** the rule for choosing the model was written down before any DistilBERT result. The choice was made on validation, and the test set was opened once afterwards, with timestamps in the Log.

For the real photos:
- **Split by object:** each physical object, with all its photos, was locked into calibration or test before any Lens search.
- **Calibration-only cutoffs:** the cutoffs were tuned on calibration photos only.
- **Blind labels:** labelers didn't see Lens's position, the price or the split.
- **One test run:** the test photos were scored once, by a frozen model, and the run is logged.

## What's pretrained vs. trained by you?
TBD

**Stream B:** In the review model, DistilBERT is pretrained, and we fine-tuned it to predict helpfulness on our training reviews from Amazon: 60,000 reviews, minus 10% of the products, which were held back to combine its score with length. The two simpler models are trained entirely by us on the same reviews: a length model and TF-IDF with logistic regression. In the real-photo evaluation, nothing is trained by Stream B. Zero-shot SigLIP 2 and ResNet-50 are used as pretrained, and only the two label cutoffs (0.84 / 0.875) were tuned, on calibration photos.

## Show a failure case
TBD

**Stream B:** `ml/artifacts/figures/live_examples.png`, photo `farberware_measuring_cups_02`.
- **The failure:** a towel covers part of the measuring cups. Ours (zero-shot SigLIP 2) puts a different, multicolored set first, and the identical set second. Lens had it right.
- **The pattern:** all 8 of our test failures look like this. A look-alike comes first, and the identical product is usually at #2 or #3. Hidden parts (occlusion) are the most common cause.
- **The opposite case,** in the same figure, is `silicone_spatula_01`: Lens's first result is a different spatula, and our top 3 are all the identical one.

## Why this metric?
TBD

**Stream B:**
- **PR-AUC for reviews:** only about 6% of reviews are helpful, so accuracy would reward always saying "not helpful". PR-AUC measures how well helpful reviews are ranked first, and random order scores 0.062.
- **NDCG@3 for photos:** the user sees the top few product cards. NDCG@3 scores those 3, with an identical product worth 2 and a similar one 1.
- **Hit@1:** says how often the first card is the exact product.
- **Cohen's kappa:** tells us how far to trust our own labels, because it measures how much two labelers agree beyond chance.
