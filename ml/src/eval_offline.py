"""eval_offline.py

Owner: Stream A · Roadmap: Stage 3f
Purpose: Compare retrieval on validation or run the one-time test after calibration.

Inputs:  Catalog split Parquet, frozen backbones, optional projection head weights, and test cutoffs
Outputs: ml/artifacts/metrics/offline.json, ml/artifacts/figures/{recall_at_k,pr_curve,roc}.png
Validation uses separate *_validation output filenames.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKBONES = ("resnet50", "siglip2")
MODEL_NAMES = {
    "resnet50": "ResNet-50",
    "siglip2": "Frozen SigLIP 2",
    "siglip2_projection_head": "SigLIP 2 + head",
}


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
    parser.add_argument("--split", choices=("val", "test"), default="test", help="Split to evaluate")
    parser.add_argument("--splits-dir", type=Path, default=REPO_ROOT / "ml/data/splits_full")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "ml/artifacts", help="Artifacts dir")
    parser.add_argument("--thresholds", type=Path, default=REPO_ROOT / "ml/artifacts/thresholds.json")
    parser.add_argument("--head-weights", type=Path, help="Optional saved projection-head state dict")
    parser.add_argument("--batch-size", type=int, default=16)
    return parser.parse_args(argv)


def embed_split(rows: pd.DataFrame, batch_size: int, head_weights: Path | None) -> dict[str, np.ndarray]:
    import torch
    from PIL import Image
    from torch.nn import functional as F

    from ml.src.embed import embed_images
    from ml.src.train_head import build_projection_head

    batches = {name: [] for name in BACKBONES}
    head = None
    if head_weights is not None:
        head = build_projection_head().eval()
        head.load_state_dict(torch.load(head_weights, map_location="cpu", weights_only=True))
        batches["siglip2_projection_head"] = []

    with torch.inference_mode():
        for start in range(0, len(rows), batch_size):
            images = []
            for path in rows["path"].iloc[start : start + batch_size]:
                with Image.open(REPO_ROOT / path) as image:
                    images.append(image.convert("RGB"))
            for name in BACKBONES:
                vectors = embed_images(images, name)
                batches[name].append(vectors.cpu().numpy())
                if name == "siglip2" and head is not None:
                    projected = F.normalize(head(vectors), dim=1)
                    batches["siglip2_projection_head"].append(projected.cpu().numpy())
    return {name: np.concatenate(vectors) for name, vectors in batches.items()}


def write_figures_and_pair_metrics(
    embeddings: np.ndarray, products: np.ndarray, recall: dict, figures: Path, suffix: str,
    identical_cutoff: float | None,
) -> dict[str, float | int]:
    import matplotlib
    from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score, roc_curve

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    left, right = np.triu_indices(len(products), k=1)
    labels = products[left] == products[right]
    cosine = (embeddings @ embeddings.T)[left, right]
    # Apply the same C2 score mapping as Matcher._score_siglip before using its cutoffs.
    scores = ((cosine + 1) / 2).clip(0.0, 1.0)
    precision, recall_curve, _ = precision_recall_curve(labels, scores)
    fpr, tpr, _ = roc_curve(labels, scores)
    metrics = {
        "pairs": len(labels),
        "same_product_pairs": int(labels.sum()),
        "average_precision": float(average_precision_score(labels, scores)),
        "roc_auc": float(roc_auc_score(labels, scores)),
    }
    if identical_cutoff is not None:
        predicted = scores >= identical_cutoff
        true_positives = int((predicted & labels).sum())
        metrics["identical_precision"] = true_positives / max(int(predicted.sum()), 1)
        metrics["identical_recall"] = true_positives / int(labels.sum())

    figures.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(layout="constrained")
    names = list(recall)
    positions = np.arange(len(names))
    ax.bar(positions - 0.18, [recall[name]["recall_at_1"] for name in names], 0.36, label="Recall@1")
    ax.bar(positions + 0.18, [recall[name]["recall_at_5"] for name in names], 0.36, label="Recall@5")
    ax.set(xticks=positions, xticklabels=[MODEL_NAMES[name] for name in names], ylabel="Recall", ylim=(0, 1))
    ax.legend()
    fig.savefig(figures / f"recall_at_k{suffix}.png", dpi=160)
    plt.close(fig)

    curves = (
        ("pr_curve", recall_curve, precision, "Recall", "Precision", f"AP = {metrics['average_precision']:.3f}"),
        ("roc", fpr, tpr, "False positive rate", "True positive rate", f"AUC = {metrics['roc_auc']:.3f}"),
    )
    for filename, x, y, xlabel, ylabel, label in curves:
        fig, ax = plt.subplots(layout="constrained")
        ax.plot(x, y, label=label)
        ax.set(xlabel=xlabel, ylabel=ylabel, title="Frozen SigLIP 2 · same-product pairs")
        ax.legend()
        fig.savefig(figures / f"{filename}{suffix}.png", dpi=160)
        plt.close(fig)
    return metrics


def main(argv: list[str] | None = None) -> None:
    import pandas as pd

    args = parse_args(argv)
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be at least 1")
    suffix = "_validation" if args.split == "val" else ""
    report_path = args.out_dir / "metrics" / f"offline{suffix}.json"
    cutoffs = None
    if args.split == "test":
        if report_path.exists():
            raise SystemExit(f"Held-out test results already exist at {report_path}")
        cutoffs = json.loads(args.thresholds.read_text())
        if "placeholder" in str(cutoffs.get("_note", "")).lower():
            raise SystemExit("Run cutoff calibration before evaluating the held-out test. Use --split val to verify the evaluator.")
        if not 0 <= cutoffs["similar"] <= cutoffs["identical"] <= 1:
            raise SystemExit("Cutoffs must satisfy 0 <= similar <= identical <= 1")

    split_path = args.splits_dir / f"{args.split}.parquet"
    rows = pd.read_parquet(split_path, columns=["path", "parent_asin"])
    products = rows["parent_asin"].to_numpy()
    if rows.isna().any().any() or rows["parent_asin"].nunique() < 2 or rows["parent_asin"].is_unique:
        raise SystemExit("Evaluation needs valid paths, multiple products, and at least one same-product pair")
    print(f"Embedding {len(rows):,} images from {split_path}", flush=True)
    embeddings = embed_split(rows, args.batch_size, args.head_weights)
    recall = {name: recall_at_1_and_5(vectors, products) for name, vectors in embeddings.items()}
    pair_metrics = write_figures_and_pair_metrics(
        embeddings["siglip2"], products, recall, args.out_dir / "figures", suffix,
        cutoffs["identical"] if cutoffs else None,
    )
    report = {
        "split": args.split,
        "images": len(rows),
        "products": int(rows["parent_asin"].nunique()),
        "selected_matcher": "siglip2",
        "retrieval": recall,
        "same_product_pair_classification": pair_metrics,
    }
    if cutoffs is not None:
        report["cutoffs"] = cutoffs
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Saved metrics to {report_path}")


if __name__ == "__main__":
    main()
