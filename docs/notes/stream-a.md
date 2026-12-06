# Stream A notes

## How it works (plain language)

The shopper selects a product in their photo. Google Lens supplies candidate listings. Frozen SigLIP 2 compares the selected crop with the candidate images, and the matcher applies score cutoffs to label each listing `identical`, `similar`, or `none`. The app uses those labels when it ranks shopping options. [Matcher code](../../ml/inference/matcher.py)

## Key decisions

- **Data split.** The catalog contains 10,000 images from 5,000 products. We split by product ID into 70% train, 15% validation, and 15% test. Products linked by near-duplicate images stay together. We verified zero product or duplicate-group overlap. [Data card](../data_card.md)
- **Training experiment.** We froze SigLIP 2 and trained a small projection head on 7,000 triplets. Each triplet used an anchor, another view of that product, and a visually close image from a different product ID. The head maps 768 features to 128 features. [Training code](../../ml/src/train_head.py)
- **Model choice.** On the same 1,500 catalog validation queries, Recall@5 was 51.5% for ResNet-50, 64.8% for the trained head, and 82.9% for frozen SigLIP 2. We selected frozen SigLIP 2, which also reached 73.2% Recall@1. [Validation results](../../ml/artifacts/metrics/train_head.json)
- **Cutoffs and final evaluation.** The current `0.80` identical and `0.60` similar cutoffs are provisional. Fit them on human-labeled calibration pairs, then run the held-out catalog evaluation after the matcher and cutoffs are fixed. Catalog retrieval and real-photo Lens evaluation are reported separately. [Current cutoffs](../../ml/artifacts/thresholds.json) · [Evaluation plan](../evaluation.md)

## What I'd say if a judge asks…

**What does SnapShop add to Google Lens?** Lens gives us the candidate listings. SnapShop compares each candidate with the selected product crop, labels the match, and lets shoppers compare the resulting listings by price and rating.

**What did you train?** The SigLIP 2 backbone came pretrained. We trained a projection head to see whether a product-specific embedding would improve matching. The head had lower recall on validation, so we selected the frozen backbone for the demo. The backend enables it with `MATCHER_BACKEND=siglip`. [Backend settings](../../backend/app/config.py)

**What does 82.9% mean?** Another image of the same product appeared in the top five for 1,244 of 1,500 catalog validation queries. Recall@1 tells us how often the correct product ranked first. The real-photo evaluation measures ranking on the Lens candidate pool.

**How did you prevent leakage?** We assigned all images of each product to the same split and kept near-duplicate groups together. We picked the matcher using validation and reserved the test split for the final evaluation.

**Can you show a failure?** A pink checkered bedding set was photographed on a bed, while its matching image showed it folded on a white background. The matcher put a different staged bed photo first and ranked the correct match 12th. In a local check of the same example, the correct match scored 0.885 and the look-alike scored 0.929. Both cleared the provisional identical cutoff. The scene and framing may have made the wrong listing look closer to the query.
