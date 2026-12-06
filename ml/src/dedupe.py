"""dedupe.py

Owner: Stream A · Roadmap: Stage 2c
Purpose: Find duplicate/near-duplicate images across products with perceptual hashes (imagehash) and group them. Runs BEFORE splitting.

Inputs:  Catalog parquet with image_id and path columns
Outputs: ml/data/dedupe_groups.parquet (image_id -> dup_group_id), ml/artifacts/metrics/dedupe.json (counts)
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
METRICS_PATH = REPO_ROOT / "ml/artifacts/metrics/dedupe.json"
HASH_BITS = 64


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--catalog", default='ml/data/catalog.parquet', help="Catalog")
    parser.add_argument("--hamming", type=int, default=4, help="Max pHash Hamming distance for a duplicate")
    parser.add_argument("--out", default='ml/data/dedupe_groups.parquet', help="Output groups")
    args = parser.parse_args(argv)
    if not 0 <= args.hamming <= HASH_BITS:
        parser.error(f"--hamming must be between 0 and {HASH_BITS}")
    return args


def group_duplicates(hashes: dict[str, int], max_distance: int) -> dict[str, str]:
    """Group transitively linked images under the smallest image ID in each group."""
    parents = {image_id: image_id for image_id in hashes}

    def find(image_id: str) -> str:
        while parents[image_id] != image_id:
            parents[image_id] = parents[parents[image_id]]
            image_id = parents[image_id]
        return image_id

    for (left_id, left_hash), (right_id, right_hash) in combinations(hashes.items(), 2):
        # XOR marks differing bits, then bit_count gives the Hamming distance.
        if (left_hash ^ right_hash).bit_count() <= max_distance:
            left_root, right_root = sorted((find(left_id), find(right_id)))
            parents[right_root] = left_root

    return {image_id: find(image_id) for image_id in hashes}


def main(argv: list[str] | None = None) -> None:
    import imagehash
    import pandas as pd
    from PIL import Image

    args = parse_args(argv)
    catalog = pd.read_parquet(args.catalog, columns=["image_id", "path"])
    if catalog.empty:
        raise ValueError("The catalog contains no images")
    if catalog["image_id"].isna().any() or not catalog["image_id"].is_unique:
        raise ValueError("The catalog must have one distinct image_id per row")

    hashes = {}
    for image_id, path in catalog.itertuples(index=False, name=None):
        with Image.open(REPO_ROOT / path) as image:
            hashes[image_id] = int(str(imagehash.phash(image)), 16)

    print(f"Hashed {len(hashes)} images. Comparing hashes at distance <= {args.hamming}.", flush=True)
    groups = group_duplicates(hashes, args.hamming)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(list(groups.items()), columns=["image_id", "dup_group_id"]).to_parquet(output, index=False)

    sizes = Counter(groups.values())
    metrics = {
        "images": len(groups),
        "groups": len(sizes),
        "duplicate_groups": sum(size > 1 for size in sizes.values()),
        "images_in_duplicate_groups": sum(size for size in sizes.values() if size > 1),
        "hamming_cutoff": args.hamming,
    }
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    METRICS_PATH.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(groups)} images in {len(sizes)} groups to {output}")


if __name__ == "__main__":
    main()
