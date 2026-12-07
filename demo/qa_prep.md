# Q&A prep (Stream D, Stage 10e)

Each person answers questions about their own stream's code.

## Why not Google Lens?
(Answer: Stream D, with Stream A for the numbers)

Lens is actually part of our pipeline: it finds candidate products. What it doesn't do is tell you which results are the exact item, which are lookalikes, or which listing is the best deal you can trust. We add that second step: an image-match label (identical, similar, none), rankings by price and adjusted rating, review-trust scores and filters.

We have not yet measured whether our ordering beats Lens's ordering on real photos. That comparison is still pending, so we are not claiming it.

## How did you prevent leakage?
(Answer: Stream A for the matcher, Stream B for labels and evaluation)

Our evaluation plan was written down before we saw any results, so we could not pick metrics after the fact. [Confirm with A/B that each of these was actually done:] training data was deduplicated before splitting, products were split by product ID and not by image, real photos were split by physical object, and cutoffs were chosen on validation data only. The test set is used once.

The matcher numbers on our slides are validation results, not test results, and we label them that way.

## What's pretrained vs. trained by you?
(Answer: Stream A for the matcher, Stream B for the review model, Stream C for the pipeline)

Pretrained, not trained by us: the SigLIP 2 image model that powers the matcher, [the object detector: confirm which one shipped], and the product data from Google Lens and Shopping through SerpApi.

Trained or built by us: a projection head on top of SigLIP 2, which we evaluated but did not ship (see below); [the review-helpfulness model: confirm what shipped, a TF-IDF baseline or DistilBERT]; the ranking formulas (adjusted rating, price-vs-rating frontier), which are written, not trained; and the cutoffs, which are still provisional.

## Show a failure case
(Answer: Stream D, with a live example)

[Fill in after the first live run. Candidates: the Pentel Hi-Polymer eraser (small, little detail) or the metal water bottle (many lookalikes). Describe what the search returned, which label it got, and why that was wrong or uncertain.]

## Why this metric?
(Answer: Stream B)

For picking the matcher, we use Recall@1 and Recall@5, which measure whether the right product is at the top or in the top five. For real photos, our pre-registered main metric is NDCG@3, because users mostly look at the first few results and ranking order matters. We chose metrics before seeing results so we couldn't pick the ones that flattered us.

## Did training help?
(Answer: Stream A)

No. On 1,500 catalog validation queries, our trained projection head reached 50.5% Recall@1 and 64.8% Recall@5, while the frozen SigLIP 2 model reached 73.2% and 82.9%. So we shipped the frozen model. [Add the cause if Stream A has evidence. Otherwise say we haven't isolated why.]

## Why SigLIP 2 instead of a standard CNN?
(Answer: Stream A)

On the same 1,500 catalog validation queries, frozen SigLIP 2 scored 73.2% Recall@1 and 82.9% Recall@5, against 38.8% and 51.5% for ResNet-50.

## What is still provisional?
(Answer: Stream A and Stream D)

The cutoffs for identical (0.80) and similar (0.60) are provisional and still need calibrating on real photos. Real-photo NDCG@3 and the comparison with Lens ordering are pending. All matcher numbers so far are on catalog photos, not real phone photos, so labels in the demo may be wrong on some objects.

## Why is text-only search less trustworthy?
(Answer: Stream D, with Stream C)

With no image, nothing checks that a listing is the product you meant. It skips detection, Lens and the matcher, so results have no identical or similar labels and the page says "Text search, not visually verified." It's a convenience for when you know the product name.