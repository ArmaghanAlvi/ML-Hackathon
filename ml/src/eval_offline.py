"""eval_offline.py

Owner: Stream A · Roadmap: Stage 3f
Purpose: One-time TEST evaluation after the model is frozen: Recall@K for ResNet / zero-shot SigLIP / trained head, PR curve, ROC-AUC.

Inputs:  ml/data/splits/test.parquet, ml/data/embeddings/, frozen head weights, ml/artifacts/thresholds.json
Outputs: ml/artifacts/metrics/offline.json, ml/artifacts/figures/{recall_at_k,pr_curve,roc}.png

STUB: held-out evaluation CLI is pending.
"""
from __future__ import annotations

import argparse

import numpy as np


def rank_candidates(embeddings: np.ndarray, query_index: int) -> np.ndarray:
    image_indices = np.arange(len(embeddings))
    candidate_indices = image_indices[image_indices != query_index]
    similarities = embeddings @ embeddings[query_index]
    order = np.argsort(-similarities[candidate_indices], kind="stable")
    return candidate_indices[order]


def recall_at_1_and_5(
    embeddings: np.ndarray, parent_asins: np.ndarray
) -> dict[str, float | int]:
    if len(embeddings) != len(parent_asins):
        raise ValueError("Each embedding needs a corresponding product ID")

    hits_at_1 = 0
    hits_at_5 = 0
    eligible_queries = 0

    for query_index, product_id in enumerate(parent_asins):
        same_product = parent_asins == product_id
        same_product[query_index] = False
        if not same_product.any():
            continue

        eligible_queries += 1
        ranking = rank_candidates(embeddings, query_index)
        hits_at_1 += int(same_product[ranking[:1]].any())
        hits_at_5 += int(same_product[ranking[:5]].any())

    if eligible_queries == 0:
        raise ValueError("Recall requires at least one product with two images")

    return {
        "recall_at_1": hits_at_1 / eligible_queries,
        "recall_at_5": hits_at_5 / eligible_queries,
        "eligible_queries": eligible_queries,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", default='test', help="Split to evaluate (test runs ONCE)")
    parser.add_argument("--out-dir", default='ml/artifacts', help="Artifacts dir")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    parse_args(argv)
    raise NotImplementedError("TODO: Stage 3f (eval_offline)")


if __name__ == "__main__":
    main()
