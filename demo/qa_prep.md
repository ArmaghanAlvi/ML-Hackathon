# Q&A prep (Stream D, Stage 10e)

Each person answers questions about their own stream's code.

## Why not Google Lens?
(Answer: Stream D, with Stream A for the numbers)

Lens is actually part of our pipeline: it finds candidate products. What it doesn't do is tell you which results are the exact item, which are lookalikes, or which listing is the best deal you can trust. We add that second step: an image-match label (identical, similar, none), rankings by price and adjusted rating, review-trust scores and filters.

We have not yet measured whether our ordering beats Lens's ordering on real photos. That comparison is still pending, so we are not claiming it.

**Stream B:** We have now measured it. On 24 real test photos of 12 objects, Lens had the exact product in its top 20 every time. Re-ranking those results with ours (zero-shot SigLIP 2) gave NDCG@3 0.867 vs. 0.844 for Lens's own order, a difference of +0.023 [−0.031, +0.083]: no clear difference. So we don't claim to beat Lens's ordering. What we add is the layer on top of it: the match label, price and rating ranking, and review trust. Source: `docs/evaluation.md`.

## How did you prevent leakage?
(Answer: Stream A for the matcher, Stream B for labels and evaluation)

Our evaluation plan was written down before we saw any results, so we could not pick metrics after the fact. [Confirm with A/B that each of these was actually done:] training data was deduplicated before splitting, products were split by product ID and not by image, real photos were split by physical object, and cutoffs were chosen on validation data only. The test set is used once.

The matcher numbers on our slides are validation results, not test results, and we label them that way.

**Stream B:** For the review model:
- **Split by product:** reviews are split by product (`parent_asin`), so no product is in two splits. Exact duplicate texts were removed first, so no text is in two splits either.
- **Chosen on validation:** the rule for choosing the model was written down before any DistilBERT result. The choice was made on validation, and the test set was opened once afterwards, with timestamps in the Log.

For the real photos:
- **Split by object:** each physical object, with all its photos, was locked into calibration or test before any Lens search.
- **Calibration-only cutoffs:** the cutoffs were tuned on calibration photos only.
- **Blind labels:** labelers didn't see Lens's position, the price or the split.
- **One test run:** the test photos were scored once, by a frozen model, and the run is logged.

## What's pretrained vs. trained by you?
(Answer: Stream A for the matcher, Stream B for the review model, Stream C for the pipeline)

Pretrained, not trained by us: the SigLIP 2 image model that powers the matcher, [the object detector: confirm which one shipped], and the product data from Google Lens and Shopping through SerpApi.

Trained or built by us: a projection head on top of SigLIP 2, which we evaluated but did not ship (see below); [the review-helpfulness model: confirm what shipped, a TF-IDF baseline or DistilBERT]; the ranking formulas (adjusted rating, price-vs-rating frontier), which are written, not trained; and the cutoffs, which are still provisional.

**Stream B:** In the review model, DistilBERT is pretrained, and we fine-tuned it to predict helpfulness on our training reviews from Amazon: 60,000 reviews, minus 10% of the products, which were held back to combine its score with length. The two simpler models are trained entirely by us on the same reviews: a length model and TF-IDF with logistic regression. In the real-photo evaluation, nothing is trained by Stream B. Zero-shot SigLIP 2 and ResNet-50 are used as pretrained, and only the two label cutoffs (0.84 / 0.875) were tuned, on calibration photos.

## Show a failure case
(Answer: Stream D, with a live example)

[Fill in after the first live run. Candidates: the Pentel Hi-Polymer eraser (small, little detail) or the metal water bottle (many lookalikes). Describe what the search returned, which label it got, and why that was wrong or uncertain.]

**Stream B:** `ml/artifacts/figures/live_examples.png`, photo `farberware_measuring_cups_02`.
- **The failure:** a towel covers part of the measuring cups. Ours (zero-shot SigLIP 2) puts a different, multicolored set first, and the identical set second. Lens had it right.
- **The pattern:** all 8 of our test failures look like this. A look-alike comes first, and the identical product is usually at #2 or #3. Hidden parts (occlusion) are the most common cause.
- **The opposite case,** in the same figure, is `silicone_spatula_01`: Lens's first result is a different spatula, and our top 3 are all the identical one.

## Why this metric?
(Answer: Stream B)

For picking the matcher, we use Recall@1 and Recall@5, which measure whether the right product is at the top or in the top five. For real photos, our pre-registered main metric is NDCG@3, because users mostly look at the first few results and ranking order matters. We chose metrics before seeing results so we couldn't pick the ones that flattered us.

**Stream B:**
- **PR-AUC for reviews:** only about 6% of reviews are helpful, so accuracy would reward always saying "not helpful". PR-AUC measures how well helpful reviews are ranked first, and random order scores 0.062.
- **NDCG@3 for photos:** the user sees the top few product cards. NDCG@3 scores those 3, with an identical product worth 2 and a similar one 1.
- **Hit@1:** says how often the first card is the exact product.
- **Cohen's kappa:** tells us how far to trust our own labels, because it measures how much two labelers agree beyond chance.

## Did training help?
(Answer: Stream A)

No. On 1,500 catalog validation queries, our trained projection head reached 50.5% Recall@1 and 64.8% Recall@5, while the frozen SigLIP 2 model reached 73.2% and 82.9%. So we shipped the frozen model. [Add the cause if Stream A has evidence. Otherwise say we haven't isolated why.]

## Why SigLIP 2 instead of a standard CNN?
(Answer: Stream A)

On the same 1,500 catalog validation queries, frozen SigLIP 2 scored 73.2% Recall@1 and 82.9% Recall@5, against 38.8% and 51.5% for ResNet-50.

## What is still provisional?
(Answer: Stream A and Stream D)

The cutoffs for identical (0.80) and similar (0.60) are provisional and still need calibrating on real photos. Real-photo NDCG@3 and the comparison with Lens ordering are pending. All matcher numbers so far are on catalog photos, not real phone photos, so labels in the demo may be wrong on some objects.

**Stream B:** Update: the cutoffs are no longer provisional. The app ships similar 0.84 / identical 0.875, tuned on the 10 calibration photos only (`docs/decisions.md`, Cutoff ownership). The real-photo comparison with Lens is done (see "Why not Google Lens?"). The identical/similar label is still not precise: of the test candidates ours calls identical, 59.0% are, against a 58.3% base rate, so we present it as ranking plus filtering, not a guarantee.

## Why is text-only search less trustworthy?
(Answer: Stream D, with Stream C)

With no image, nothing checks that a listing is the product you meant. It skips detection, Lens and the matcher, so results have no identical or similar labels and the page says "Text search, not visually verified." It's a convenience for when you know the product name.
