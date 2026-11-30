"""Offline tests for the C2 matcher (Stream A)."""
import json
import sys

import numpy as np
import pytest
from PIL import Image

from ml.inference import matcher as matcher_module
from ml.inference.matcher import ALLOWED_LABELS, MATCHER_BACKENDS, Matcher


def _img(seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (64, 64, 3), dtype=np.uint8))


@pytest.fixture
def matcher(monkeypatch) -> Matcher:
    monkeypatch.delenv("MATCHER_BACKEND", raising=False)
    return Matcher.load()  # repo default ml/artifacts/thresholds.json, histogram backend


def test_score_one_float_per_candidate_in_range(monkeypatch) -> None:
    matcher = Matcher.load(backend="siglip")
    query = _img(0)
    candidates = [_img(1), query.copy(), _img(2)]

    def fake_embed_images(images, backbone):
        assert backbone == "siglip2"
        assert images == [query, *candidates]
        return np.array([[1, 0], [0.6, 0.8], [1, 0], [-1, 0]])

    monkeypatch.setattr(matcher_module, "embed_images", fake_embed_images)
    scores = matcher.score(query, candidates)
    # Cosine similarities 0.6, 1.0, -1.0 mapped by (s + 1) / 2 (C2).
    assert scores == pytest.approx([0.8, 1.0, 0.0])
    assert all(isinstance(score, float) for score in scores)


@pytest.mark.parametrize("backend", MATCHER_BACKENDS)
def test_empty_candidates(backend: str, monkeypatch) -> None:
    matcher = Matcher.load(backend=backend)

    def unexpected_embedding(*args):
        pytest.fail("An empty candidate list should skip embedding")

    monkeypatch.setattr(matcher_module, "embed_images", unexpected_embedding)
    assert matcher.score(_img(0), []) == []


def test_label_values_and_thresholds(matcher: Matcher) -> None:
    scores = [0.0, matcher.similar - 1e-6, matcher.similar, matcher.identical - 1e-6, matcher.identical, 1.0]
    labels = matcher.label(scores)
    assert set(labels) <= set(ALLOWED_LABELS)
    assert labels == ["none", "none", "similar", "similar", "identical", "identical"]


def test_load_custom_thresholds(tmp_path) -> None:
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"identical": 0.9, "similar": 0.5}))
    m = Matcher.load(thresholds_path=str(p))
    assert m.label([0.95, 0.6, 0.1]) == ["identical", "similar", "none"]


def test_default_backend_is_histogram(monkeypatch) -> None:
    monkeypatch.delenv("MATCHER_BACKEND", raising=False)
    assert Matcher.load().backend == "histogram"


def test_backend_env_var_is_read(monkeypatch) -> None:
    monkeypatch.setenv("MATCHER_BACKEND", "siglip")
    assert Matcher.load().backend == "siglip"


def test_backend_argument_beats_env_var(monkeypatch) -> None:
    monkeypatch.setenv("MATCHER_BACKEND", "siglip")
    assert Matcher.load(backend="histogram").backend == "histogram"


def test_invalid_backend_raises() -> None:
    with pytest.raises(ValueError):
        Matcher.load(backend="resnet")


def test_histogram_scores_real_images_without_torch(matcher: Matcher, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)  # any `import torch` now raises ImportError
    assert matcher.backend == "histogram"
    query = _img(0)
    scores = matcher.score(query, [query.copy(), _img(1)])
    assert len(scores) == 2
    assert all(isinstance(s, float) and 0.0 <= s <= 1.0 for s in scores)
    assert scores[0] > scores[1]
