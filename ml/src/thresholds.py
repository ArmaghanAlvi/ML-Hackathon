"""thresholds.py

Owner: Stream A · Roadmap: Stage 3e
Purpose: Pick identical/similar score cutoffs on VALIDATION (never test).

Inputs: Parquet pairs with split and label, plus either mapped SigLIP score or local image paths
Outputs: ml/artifacts/thresholds.json ({'identical': float, 'similar': float}, contract C5)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS = ("none", "similar", "identical")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pairs", default='ml/data/pairs/val.parquet', help="Labeled validation or calibration pairs")
    parser.add_argument("--out", default='ml/artifacts/thresholds.json', help="Output thresholds")
    return parser.parse_args(argv)


def score_pairs(pairs: pd.DataFrame) -> pd.Series:
    from contextlib import ExitStack

    import pandas as pd
    from PIL import Image

    from ml.inference.matcher import Matcher

    matcher = Matcher.load(
        thresholds_path=str(REPO_ROOT / "ml/artifacts/thresholds.json"), backend="siglip"
    )
    scores = pd.Series(index=pairs.index, dtype=float)
    for query_path, candidates in pairs.groupby("query_path", sort=False):
        with ExitStack() as files:
            query = files.enter_context(Image.open(REPO_ROOT / query_path))
            images = [
                files.enter_context(Image.open(REPO_ROOT / path))
                for path in candidates["candidate_path"]
            ]
            scores.loc[candidates.index] = matcher.score(query, images)
    return scores


def select_cutoffs(scores: pd.Series, labels: pd.Series) -> tuple[dict[str, float], float]:
    """Maximize macro-F1 across the three labels using ordered score cutoffs."""
    import numpy as np

    cutoffs = np.unique(np.r_[0.0, scores.to_numpy(), 1.0])
    # Each row counts true labels strictly below a possible cutoff.
    below = np.column_stack([
        np.searchsorted(np.sort(scores[labels == label]), cutoffs, side="left")
        for label in LABELS
    ])
    totals = np.array([(labels == label).sum() for label in LABELS])
    best_f1 = -1.0
    best = {}
    for index, similar in enumerate(cutoffs):
        higher = below[index:]
        predicted_totals = np.column_stack((
            np.full(len(higher), below[index].sum()),
            (higher - below[index]).sum(axis=1),
            (totals - higher).sum(axis=1),
        ))
        true_positives = np.column_stack((
            np.full(len(higher), below[index, 0]),
            higher[:, 1] - below[index, 1],
            totals[2] - higher[:, 2],
        ))
        macro_f1 = (2 * true_positives / (predicted_totals + totals)).mean(axis=1)
        position = int(macro_f1.argmax())
        if macro_f1[position] > best_f1:
            best_f1 = float(macro_f1[position])
            best = {"identical": float(cutoffs[index + position]), "similar": float(similar)}
    return best, best_f1


def main(argv: list[str] | None = None) -> None:
    import pandas as pd

    args = parse_args(argv)
    try:
        pairs = pd.read_parquet(args.pairs).reset_index(drop=True)
    except FileNotFoundError:
        raise SystemExit(
            f"Calibration pairs file missing: {args.pairs}. "
            "Provide a labeled validation or calibration Parquet with --pairs."
        ) from None
    if pairs.empty or not {"split", "label"}.issubset(pairs.columns):
        raise ValueError("Provide nonempty calibration pairs with split and label columns")
    if not pairs["split"].isin({"val", "validation", "calibration"}).all():
        raise ValueError("Use only validation or calibration rows when choosing cutoffs")
    if set(pairs["label"]) != set(LABELS):
        raise ValueError("Calibration pairs must include identical, similar, and none labels")
    if "score" in pairs:
        scores = pd.to_numeric(pairs["score"], errors="raise")
    else:
        path_columns = ["query_path", "candidate_path"]
        if not set(path_columns).issubset(pairs.columns) or pairs[path_columns].isna().any().any():
            raise ValueError("Provide score or both query_path and candidate_path for every pair")
        scores = score_pairs(pairs)
    if not scores.between(0, 1).all():
        raise ValueError("Matcher scores must be finite and between 0 and 1")

    cutoffs, macro_f1 = select_cutoffs(scores, pairs["label"])
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cutoffs, indent=2) + "\n", encoding="utf-8")
    print(f"Saved cutoffs to {out} (calibration macro-F1 {macro_f1:.3f}, {len(pairs)} pairs)")


if __name__ == "__main__":
    main()
