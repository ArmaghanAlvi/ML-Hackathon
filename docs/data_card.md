# Data card (Stream A, Stage 2e)

## Sources

The catalog contains **5,000 products and 10,000 listing images** from Amazon Reviews 2023 product metadata. The catalog builder streams metadata in source order and fills the same quota for each category. A product needs a title, a `parent_asin`, and two downloadable images with different saved JPEG contents. Images are stored as RGB JPEGs with a maximum edge of 384 pixels. [Amazon Reviews 2023](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023) · [Catalog builder](../ml/src/build_catalog.py)

Each catalog row records the product ID, image ID, title, category, and local image path. The full catalog and split Parquet files are stored locally under `ml/data/`.

## Categories

Counts below are products. Every product has two images.

| Category | Train | Validation | Test | Total |
|---|---:|---:|---:|---:|
| Cell Phones & Accessories | 863 | 189 | 198 | 1,250 |
| Home & Kitchen | 841 | 213 | 196 | 1,250 |
| Office Products | 891 | 164 | 195 | 1,250 |
| Sports & Outdoors | 905 | 184 | 161 | 1,250 |
| **Total** | **3,500** | **750** | **750** | **5,000** |

## Counts per split

The split uses `parent_asin` and seed 42. Products connected by a duplicate group are assigned together. Positive pairs share a `parent_asin`. Negative pairs have different `parent_asin` values. Pair counts describe all possible unordered pairs within each split, with self-pairs excluded.

| Split | Products (`parent_asin`) | Images | Possible positive pairs | Possible negative pairs |
|---|---:|---:|---:|---:|
| Train (70%) | 3,500 | 7,000 | 3,500 | 24,493,000 |
| Validation (15%) | 750 | 1,500 | 750 | 1,123,500 |
| Test (15%) | 750 | 1,500 | 750 | 1,123,500 |

The projection-head experiment used **7,000 training triplets**, one per training image. Each triplet pairs the anchor with the other image of its product and a hard negative from a different training product. Validation was used for model selection. The held-out test is reserved for the frozen configuration. [Training and validation metrics](../ml/artifacts/metrics/train_head.json)

## Duplicate handling

The catalog builder rejects identical saved JPEGs when choosing the two views of a product. Before splitting, 64-bit perceptual hashes were compared at a Hamming distance of at most **4**. The grouping pass found **74 groups with more than one image**, covering **158 images**. **30** of those groups span multiple product IDs. The grouping pass retained all 10,000 catalog images. The split check verified **zero product or duplicate-group overlap** across train, validation, and test. [Deduplication metrics](../ml/artifacts/metrics/dedupe.json) · [Split builder](../ml/src/make_splits.py)

## Known issues

- Listing photos often use studio lighting, staged scenes, or white backgrounds. Real phone photos can include clutter, poor lighting, and occlusion. The real-photo evaluation uses a separate dataset.
- Product identity is based on `parent_asin`. Different IDs can still point to visually near-identical listings, so some hard negatives may be ambiguous.
- Each product has two catalog views, and the four chosen categories are sampled to equal quotas. The dataset therefore covers a limited range of product types and viewpoints.

## Stream B datasets

### Review helpfulness data
Source: the review files of [Amazon Reviews 2023](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023) for the four team categories. [Prep script](../ml/src/reviews_prepare.py) · [Split report](../ml/artifacts/metrics/reviews_split.json)

- **Date window:** reviews dated 2015-01 to 2021-12. Later reviews haven't had time to collect votes.
- **Label:** helpful = 3 or more helpful votes, not helpful = 0. Reviews with 1–2 votes are dropped.
  - The label rule was set from the data, before any model existed (`docs/decisions.md`, Labeling definitions).
  - Across the four categories, 6.5% of reviews in the window are helpful.
- **Sampling:** the scan kept a seeded random sample of up to 100,000 reviews per category from each of two groups: 2 or more votes, and 0 votes. That's 200,000 reviews per category.
- **Rows dropped:** reviews outside the date window, with 1–2 votes, with empty text, or with duplicate text.
- **Duplicates:** after normalizing case and spaces, every copy of a repeated text was removed, across all categories. That's 7,555 (Home & Kitchen), 10,175 (Cell Phones), 8,599 (Sports) and 9,671 (Office) reviews.
- **Split by product:** a hash of `parent_asin` sends 70% of products to train, 15% to validation and 15% to test. Each split was then sampled to the sizes below. No product and no text is in two splits; both overlap checks are 0.

| Split | Reviews | Helpful | Share helpful |
|---|---:|---:|---:|
| Train | 60,000 | 15,000 | 25% (enriched on purpose) |
| Validation | 16,000 | 989 | 6.2% |
| Test | 16,000 | 989 | 6.2% |

- **Equal size per category:** each split has the same number of reviews from each category: 15,000 in train, and 4,000 in validation and in test.
- **Real share of helpful reviews in validation and test,** per category: Cell Phones 3.8%, Home & Kitchen 7.3%, Office 5.9% and Sports 7.7%.
- **Test products:** the test set covers 11,832 products (`ml/artifacts/metrics/reviews.json`).
- **Not in git:** the review texts stay local, under `ml/data/reviews/`.

**Known issues**
- **Votes depend on exposure:** a review nobody saw has 0 votes, whatever its quality.
- **Too many helpful reviews in training:** 25% instead of the real 6.2%. So the scores are useful for ordering reviews, not as probabilities.
- **Amazon only:** the app scores reviews found through Google, and we haven't measured how well the model transfers.

### Real-photo evaluation set
Photos of products the team owns, taken on phones at home, with Google Lens results for each photo. File formats are in [`labeling/SCHEMA.md`](../labeling/SCHEMA.md).

- **Objects and photos:** 17 objects from the four team categories, 2 photos each, so 34 photos. 6 are demo objects (`labeling/queries/manifest.csv`).
- **Conditions** (`labeling/queries/photo_meta.csv`): 17 clean, 4 cluttered, 3 occluded, 4 in hand, 3 low light and 3 at an angle.
- **Split by object** (`labeling/queries/split_lock.json`, seed 42): every photo of an object stays in one split.
  - Demo objects always go to test.
  - Calibration has 5 non-demo objects (10 photos), spread over the categories. Test has the other 12 objects (24 photos).
  - The split was locked on 2026-12-06, before any Lens search.
- **Privacy:**
  - `prepare_queries.py` turns each photo upright, shrinks it to at most 2048 px, and rebuilds it from its pixels alone. So EXIF data, including location, can't survive.
  - Only a hash of each original photo is kept.
- **Not in git:** the repo is public, so all images stay out of it: the photos and the Lens candidate images. They're shared as a zip (`collect_candidates.py --zip`). The CSV and JSON files are in git.
- **Candidates:**
  - One Lens search per photo, 34 in total, on 2026-12-06 (`labeling/lens_cache/collection_log.csv`).
  - Each search used the photo's hand-drawn query box with 5% padding, the same crop the app sends.
  - The top 20 results of each search make 680 candidates (`labeling/candidates.csv`).
  - Every candidate has a local image: 671 full-size, and 9 where only the thumbnail could be downloaded. The copies are saved again as JPEG at quality 95.
- **Labels** (`labeling/labels_summary.json`):
  - 680 labels: 398 identical, 255 similar and 27 none. Calibration has 118 / 70 / 12, and test has 280 / 185 / 15.
  - Labels follow `labeling/guidelines.md` (v1.1). They judge product identity, so a different color or size of the same model counts as identical.
  - B and A labeled in a blind tool, which doesn't show the Lens position, price or split.
  - Both labeled the same 100 candidates. Kappa is 0.377, or 0.413 linear-weighted (`ml/artifacts/metrics/agreement.json`), and the 33 disagreements were settled by discussion.

**Known issues**
- **Small:** 17 objects, from a few homes, with their lighting and backgrounds.
- **Labeled by the team:** agreement is fair (kappa 0.377), and the two labelers drew the identical/similar line differently.
- **Lens's top 20 only:** each search returned 59 or 60 visual matches, but only the top 20 are labeled. Google Shopping results aren't part of the set.
