"""matcher.py: contract C2 (see docs/contracts.md).

Owner: Stream A · Roadmap: Stage 3 (A2 stub by Sat 11/28, A8 real matcher by Wed 12/2)
Purpose: score how well each candidate product image matches the query image, and turn
scores into "identical" / "similar" / "none" labels using thresholds from C5.

Two scoring backends (`Matcher.load(backend=...)`, else $MATCHER_BACKEND, else "histogram"):
- "histogram" (default): cosine similarity of normalized 8x8x8 RGB colour histograms. Pillow +
  NumPy only, no torch, so laptops and CI run without the model dependencies. A placeholder,
  not a real matcher.
- "siglip": the zero-shot matcher uses cosine similarity between SigLIP 2 image embeddings,
  mapped to [0, 1] by (s + 1) / 2. Needs `backend/requirements-models.txt` (torch, transformers>=5).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

from ml.src.embed import embed_images  # torch is imported lazily inside embed_images

DEFAULT_THRESHOLDS_PATH = "ml/artifacts/thresholds.json"
ALLOWED_LABELS = ("identical", "similar", "none")
MATCHER_BACKENDS = ("histogram", "siglip")
_BINS = 8


def _histogram(img: Image.Image) -> np.ndarray:
    """L2-normalized 8x8x8 RGB colour histogram (512-dim)."""
    arr = np.asarray(img.convert("RGB").resize((128, 128)), dtype=np.uint8)
    idx = (arr // (256 // _BINS)).reshape(-1, 3).astype(np.int64)
    flat = idx[:, 0] * _BINS * _BINS + idx[:, 1] * _BINS + idx[:, 2]
    hist = np.bincount(flat, minlength=_BINS**3).astype(np.float64)
    norm = np.linalg.norm(hist)
    return hist / norm if norm > 0 else hist


class Matcher:
    """C2 matcher backed by zero-shot SigLIP 2 ("siglip") or the torch-free colour histogram ("histogram")."""

    def __init__(self, identical: float, similar: float, weights_dir: str | None = None,
                 backend: str = "histogram") -> None:
        if backend not in MATCHER_BACKENDS:
            raise ValueError(f"backend must be one of {MATCHER_BACKENDS}, got {backend!r}")
        if not 0 <= similar <= identical <= 1:
            raise ValueError("thresholds must satisfy 0 <= similar <= identical <= 1")
        self.identical = float(identical)
        self.similar = float(similar)
        self.weights_dir = weights_dir  # Reserved for the trained matcher.
        self.backend = backend

    @classmethod
    def load(cls, weights_dir: str | None = None, thresholds_path: str | None = None,
             backend: str | None = None) -> "Matcher":
        """Load thresholds from `thresholds_path`, else $THRESHOLDS_PATH, else the default path.

        `backend` falls back to $MATCHER_BACKEND, then "histogram".
        """
        backend = backend or os.environ.get("MATCHER_BACKEND") or "histogram"
        path = Path(thresholds_path or os.environ.get("THRESHOLDS_PATH") or DEFAULT_THRESHOLDS_PATH)
        data = json.loads(path.read_text())
        return cls(identical=data["identical"], similar=data["similar"], weights_dir=weights_dir,
                   backend=backend)

    def score(self, query: Image.Image, candidates: list[Image.Image]) -> list[float]:
        """One score in [0, 1] per candidate (higher = more likely the same product)."""
        if not candidates:
            return []
        if self.backend == "siglip":
            return self._score_siglip(query, candidates)
        return self._score_histogram(query, candidates)

    def _score_histogram(self, query: Image.Image, candidates: list[Image.Image]) -> list[float]:
        """Cosine similarity of colour histograms, clipped to [0, 1]. Pillow + NumPy only (no torch)."""
        q = _histogram(query)
        out: list[float] = []
        for cand in candidates:
            sim = float(np.dot(q, _histogram(cand)))
            out.append(float(np.clip(sim, 0.0, 1.0)))
        return out

    def _score_siglip(self, query: Image.Image, candidates: list[Image.Image]) -> list[float]:
        """Zero-shot SigLIP 2 cosine similarity, mapped to [0, 1] by (s + 1) / 2 (C2)."""
        embeddings = embed_images([query, *candidates], "siglip2")
        # Each row has unit length, so dot products give cosine similarities.
        similarities = embeddings[1:] @ embeddings[0]
        return ((similarities + 1) / 2).clip(0.0, 1.0).tolist()  # C2 mapping; clip only guards float error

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
