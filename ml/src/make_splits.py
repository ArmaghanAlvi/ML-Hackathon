"""make_splits.py

Owner: Stream A · Roadmap: Stage 2c
Purpose: Split 70/15/15 by parent_asin so no product and no duplicate group crosses splits; verify zero overlap.

Inputs:  ml/data/catalog.parquet, ml/data/dedupe_groups.parquet
Outputs: ml/data/splits/{train,val,test}.parquet (split by parent_asin)

"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

SPLIT_FRACTIONS = {"train": 0.70, "val": 0.15, "test": 0.15}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--catalog", default='ml/data/catalog.parquet', help="Catalog")
    parser.add_argument("--groups", default='ml/data/dedupe_groups.parquet', help="Dedupe groups")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--out-dir", default='ml/data/splits', help="Output dir")
    return parser.parse_args(argv)


def assign_products(images: pd.DataFrame, seed: int) -> dict[str, str]:
    """Assign whole sets of products linked by duplicate images to one split."""
    parents = {product: product for product in sorted(images["parent_asin"].unique())}

    def find(product: str) -> str:
        while parents[product] != product:
            parents[product] = parents[parents[product]]
            product = parents[product]
        return product

    for products in images.groupby("dup_group_id")["parent_asin"].unique():
        first, *others = products
        for product in others:
            left, right = sorted((find(first), find(product)))
            parents[right] = left

    components = defaultdict(list)
    for product in parents:
        components[find(product)].append(product)
    blocks = list(components.values())
    if len(blocks) < len(SPLIT_FRACTIONS):
        raise ValueError("At least three independent product groups are needed for train, val, and test")

    Random(seed).shuffle(blocks)
    blocks.sort(key=len, reverse=True)
    targets = {split: len(parents) * fraction for split, fraction in SPLIT_FRACTIONS.items()}
    counts = dict.fromkeys(targets, 0)
    assignments = {}
    for index, products in enumerate(blocks):
        empty = [split for split, count in counts.items() if count == 0]
        # Reserve one group for each empty split when there are just enough left.
        choices = empty if len(blocks) - index == len(empty) else targets
        split = max(choices, key=lambda name: targets[name] - counts[name])
        counts[split] += len(products)
        assignments.update(dict.fromkeys(products, split))
    return assignments


def main(argv: list[str] | None = None) -> None:
    import pandas as pd

    args = parse_args(argv)

    catalog = pd.read_parquet(args.catalog)
    groups = pd.read_parquet(args.groups)

    images = catalog.merge(groups, on="image_id", how="left", validate="one_to_one")

    if images["dup_group_id"].isna().any():
        raise ValueError("Some catalog images are missing a duplicate group")
    if images["parent_asin"].isna().any():
        raise ValueError("Some catalog images are missing a product ID")

    assignments = assign_products(images, args.seed)
    images["split"] = images["parent_asin"].map(assignments)
    for column in ("parent_asin", "dup_group_id"):
        if images.groupby(column)["split"].nunique().gt(1).any():
            raise RuntimeError(f"Split overlap detected for {column}")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_dir) as staging:
        staging_dir = Path(staging)
        for split in SPLIT_FRACTIONS:
            rows = images.loc[images["split"] == split].drop(columns="split")
            rows.to_parquet(staging_dir / f"{split}.parquet", index=False)
            print(f"{split}: {rows['parent_asin'].nunique():,} products, {len(rows):,} images")
        for split in SPLIT_FRACTIONS:
            filename = f"{split}.parquet"
            (staging_dir / filename).replace(out_dir / filename)
    print(f"Saved splits to {out_dir} with zero product or duplicate-group overlap")


if __name__ == "__main__":
    main()
