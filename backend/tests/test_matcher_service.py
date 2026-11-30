"""Matcher service wiring (MATCHER_BACKEND -> Matcher.load) and the no-torch guard for the default path."""
import sys

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.services import matcher as matcher_service
from ml.inference.matcher import ALLOWED_LABELS


def _img(seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype=np.uint8))


@pytest.fixture(autouse=True)
def _fresh_caches():
    get_settings.cache_clear()
    matcher_service.get_matcher.cache_clear()
    yield
    get_settings.cache_clear()
    matcher_service.get_matcher.cache_clear()


def test_default_pipeline_scores_without_torch(monkeypatch):
    """Fails if the default matcher path ever imports torch (CI has no torch)."""
    monkeypatch.setitem(sys.modules, "torch", None)  # any `import torch` now raises ImportError
    assert Settings.model_fields["MATCHER_BACKEND"].default == "histogram"
    query = _img(0)
    scores, labels = matcher_service.score_candidates(query, [query.copy(), _img(1)])
    assert len(scores) == 2 and all(0.0 <= s <= 1.0 for s in scores)
    assert len(labels) == 2 and set(labels) <= set(ALLOWED_LABELS)
    assert matcher_service.get_matcher().backend == "histogram"


def test_setting_reaches_the_matcher(monkeypatch):
    monkeypatch.setenv("MATCHER_BACKEND", "siglip")
    assert matcher_service.get_matcher().backend == "siglip"  # wiring only; nothing is scored


def test_invalid_backend_setting_fails_at_startup(monkeypatch):
    monkeypatch.setenv("MATCHER_BACKEND", "resnet")
    with pytest.raises(ValidationError):
        get_settings()
