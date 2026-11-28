"""matcher.py: contract C2 (see docs/contracts.md).

Owner: Stream A · Roadmap: Stage 3 (A2 stub by Sat 11/28, A8 real matcher by Wed 12/2)
Purpose: score how well each candidate product image matches the query image, and turn
scores into "identical" / "similar" / "none" labels using thresholds from C5.

The zero-shot matcher uses cosine similarity between SigLIP 2 image embeddings.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from ml.src.embed import embed_images

DEFAULT_THRESHOLDS_PATH = "ml/artifacts/thresholds.json"
ALLOWED_LABELS = ("identical", "similar", "none")


class Matcher:
    """C2 matcher backed by zero-shot SigLIP 2."""

    def __init__(self, identical: float, similar: float, weights_dir: str | None = None) -> None:
        if not 0 <= similar <= identical <= 1:
            raise ValueError("thresholds must satisfy 0 <= similar <= identical <= 1")
        self.identical = float(identical)
        self.similar = float(similar)
        self.weights_dir = weights_dir  # Reserved for the trained matcher.

    @classmethod
    def load(cls, weights_dir: str | None = None, thresholds_path: str | None = None) -> "Matcher":
        """Load thresholds from `thresholds_path`, else $THRESHOLDS_PATH, else the default path."""
        path = Path(thresholds_path or os.environ.get("THRESHOLDS_PATH") or DEFAULT_THRESHOLDS_PATH)
        data = json.loads(path.read_text())
        return cls(identical=data["identical"], similar=data["similar"], weights_dir=weights_dir)

    def score(self, query: Image.Image, candidates: list[Image.Image]) -> list[float]:
        """One score in [0, 1] per candidate (higher = more likely the same product)."""
        if not candidates:
            return []

        embeddings = embed_images([query, *candidates], "siglip2")
        # Each row has unit length, so dot products give cosine similarities.
        similarities = embeddings[1:] @ embeddings[0]
        return similarities.clip(0.0, 1.0).tolist()

    def label(self, scores: list[float]) -> list[str]:
        """Map scores to "identical" | "similar" | "none" using the loaded thresholds."""
        labels: list[str] = []
        for s in scores:
            if s >= self.identical:
                labels.append("identical")
            elif s >= self.similar:
                labels.append("similar")
            else:
                labels.append("none")
        return labels

    def heatmap(self, query: Image.Image, candidate: Image.Image) -> np.ndarray:
        """Stretch goal (Stage 9c): patch-similarity heatmap. STUB."""
        raise NotImplementedError("TODO: Stage 9c (Matcher.heatmap)")
