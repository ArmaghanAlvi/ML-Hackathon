"""reviews.py: contract C3 (see docs/contracts.md).

Owner: Stream B · Roadmap: Stage 7 (Stream B plan: 4e)
Purpose: probability that each review is helpful, in [0, 1].

`score_reviews` uses the first of these that works, chosen at the first call (`active_tier()` says which):
1. "shipped": the fine-tuned DistilBERT, only if REVIEWS_BACKEND=distilbert is set. Needs torch, transformers and the
   weights (in $REVIEWS_MODEL_DIR, else the folder named in reviews_model.json).
2. "length_lr" (default): logistic regression on the review's length, from reviews_model.json. No dependencies.
3. "stub": `length_score`, if reviews_model.json can't be read.
"""
from __future__ import annotations

import json
import logging
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = Path(__file__).with_name("reviews_model.json")
BATCH_SIZE = 32

Scorer = Callable[[list[str]], list[float]]


def length_score(texts: list[str]) -> list[float]:
    """Length heuristic: min(1, word_count / 100) per review, same length and order as `texts`.

    Stream B's Stage 4b-i baseline, and the Stage 4e fallback when the trained model can't load.
    `reviews_prepare.py scan` counts words the same way (`len((text or "").split())`).
    """
    return [min(1.0, len((t or "").split()) / 100) for t in texts]


def score_reviews(texts: list[str]) -> list[float]:
    """Return P(helpful) per review, same length and order as `texts`, each in [0, 1]."""
    return _load()[1](texts) if texts else []


def active_tier() -> str:
    """Which scorer is in use: "shipped", "length_lr" or "stub"."""
    return _load()[0]


def _word_count(text: str | None) -> int:
    """Same count as `word_count` in the training data (`reviews_prepare.py prepare`)."""
    return len((text or "").split())


@lru_cache(maxsize=1)
def _load() -> tuple[str, Scorer]:
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        length_lr = _length_lr(**config["length_lr"])
    except Exception as exc:
        logger.warning("reviews: using the length stub, %s can't be read (%r)", CONFIG_PATH.name, exc)
        return "stub", length_score
    if os.environ.get("REVIEWS_BACKEND") != "distilbert":
        logger.info("reviews: using length_lr (REVIEWS_BACKEND=distilbert isn't set)")
        return "length_lr", length_lr
    try:
        return "shipped", _distilbert(config, length_lr)
    except Exception as exc:
        logger.warning("reviews: using length_lr, DistilBERT can't load (%r)", exc)
        return "length_lr", length_lr


def _length_lr(intercept: float, coef: float) -> Scorer:
    def score(texts: list[str]) -> list[float]:
        return [1 / (1 + math.exp(-(intercept + coef * math.log1p(_word_count(t))))) for t in texts]

    score(["check the numbers"])
    return score


def _distilbert(config: dict, length_lr: Scorer) -> Scorer:
    folder = ROOT / (os.environ.get("REVIEWS_MODEL_DIR") or config["distilbert_dir_default"])
    if not folder.is_dir():
        raise FileNotFoundError(folder)

    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(folder, local_files_only=True).eval()

    def score(texts: list[str]) -> list[float]:
        out = length_lr(texts)  # stays in place for empty reviews
        rows = [i for i, t in enumerate(texts) if _word_count(t)]
        for start in range(0, len(rows), BATCH_SIZE):
            batch = rows[start:start + BATCH_SIZE]
            inputs = tokenizer([texts[i] for i in batch], truncation=True, max_length=config["max_length"], padding=True,
                               return_tensors="pt")
            with torch.no_grad():
                probs = model(**inputs).logits.softmax(dim=-1)[:, 1].tolist()
            for i, p in zip(batch, probs):
                out[i] = p
        return out

    score(["check that the model runs"])
    return score
