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
