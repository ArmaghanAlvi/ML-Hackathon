"""matcher.py (service)

Owner: Stream C · Roadmap: Stage 4d
Purpose: thin wrapper around ml.inference.matcher.Matcher (contract C2). The matcher is loaded
once (at app startup via main.py's lifespan, or on first use) and reused for every request.
Swapping in Stream A's real model must not require changes here: Stream A edits
ml/inference/matcher.py and keeps the C2 interface; this file stays the same.

Candidate images are fetched in parallel (images.fetch_many), preferring Lens's full-size `image`
over `thumbnail`, because small thumbnails hurt accuracy. A candidate whose image cannot be
fetched gets score 0.0 and label "none" (it is still shown, just never ranked).

MATCHER_BACKEND (histogram | siglip) is passed to Matcher.load explicitly: pydantic-settings reads
.env without putting values into os.environ, so the matcher's own env fallback wouldn't see it.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image

from backend.app.config import get_settings
from backend.app.services import images
from ml.inference.matcher import Matcher


@lru_cache(maxsize=1)
def get_matcher() -> Matcher:
    """Load the matcher once using THRESHOLDS_PATH and MATCHER_BACKEND from settings."""
    s = get_settings()
    return Matcher.load(thresholds_path=s.THRESHOLDS_PATH, backend=s.MATCHER_BACKEND)


def score_candidates(query: Image.Image, candidates: list[Image.Image]) -> tuple[list[float], list[str]]:
    """Score and label candidate images against the query crop. Returns (scores, labels)."""
    m = get_matcher()
    scores = m.score(query, candidates)
    return scores, m.label(scores)


def score_candidate_urls(query: Image.Image, url_lists: list[list[str | None]]
                         ) -> tuple[list[float], list[str], int]:
    """Fetch each candidate's image (first URL that works, in parallel) and score it.

    Returns (scores, labels, n_failed), aligned with `url_lists`.
    """
    fetched = images.fetch_many(url_lists)
    ok_idx = [i for i, im in enumerate(fetched) if im is not None]
    scores = [0.0] * len(url_lists)
    labels = ["none"] * len(url_lists)
    if ok_idx:
        s, lab = score_candidates(query, [fetched[i] for i in ok_idx])
        for j, i in enumerate(ok_idx):
            scores[i] = float(min(max(s[j], 0.0), 1.0))
            labels[i] = lab[j]
    return scores, labels, len(url_lists) - len(ok_idx)
