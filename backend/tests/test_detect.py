"""detect.py fallback + crop, and the reviews service's trust_rating."""
import pytest
from PIL import Image

from backend.app.schemas import Box
from backend.app.services import detect, reviews
from ml.inference.reviews import length_score


def test_default_detector_is_the_whole_image_fallback():
    assert detect.detect(Image.new("RGB", (100, 100))) == []


def test_yolo_failure_falls_back(monkeypatch):
    monkeypatch.setenv("DETECTOR", "yolo")
    from backend.app.config import get_settings
    get_settings.cache_clear()

    def boom(image):
        raise ImportError("ultralytics not installed")

    monkeypatch.setattr(detect, "_detect_yolo", boom)
    assert detect.detect(Image.new("RGB", (100, 100))) == []


def test_crop_none_is_whole_image():
    img = Image.new("RGB", (200, 100))
    assert detect.crop_to_box(img, None).size == (200, 100)


def test_crop_with_padding():
    img = Image.new("RGB", (200, 100))
    box = Box(x=0.25, y=0.25, w=0.5, h=0.5, label="bottle", score=0.9)
    assert detect.crop_to_box(img, box, padding=0.0).size == (100, 50)
    assert detect.crop_to_box(img, box, padding=0.1).size == (120, 60)


def test_crop_padding_is_clamped_to_the_image():
    img = Image.new("RGB", (200, 100))
    box = Box(x=0.0, y=0.0, w=1.0, h=1.0, label="all", score=1.0)
    assert detect.crop_to_box(img, box, padding=0.5).size == (200, 100)


@pytest.fixture
def stub_scores(monkeypatch):
    """Score reviews with the length stub, so these tests check the formula and not the review model."""
    monkeypatch.setattr(reviews, "score_reviews", length_score)


def test_trust_rating_weights_helpful_reviews_more(stub_scores):
    long_review = "word " * 100   # stub helpfulness 1.0
    short_review = "meh"          # stub helpfulness 0.01
    t = reviews.trust_rating([5.0, 1.0], [long_review, short_review], adjusted_rating=4.0)
    assert reviews.TRUST_K == 3.0
    assert t == pytest.approx((1.0 * 5 + 0.01 * 1 + 3 * 4.0) / (1.01 + 3))  # 17.01 / 4.01
    assert t == pytest.approx(4.241895261845387)


def test_trust_rating_null_cases():
    assert reviews.trust_rating([], [], adjusted_rating=4.0) is None
    assert reviews.trust_rating([5.0], ["word " * 50], adjusted_rating=None) is None


def test_trust_rating_all_zero_helpfulness_returns_adjusted_rating(stub_scores):
    assert reviews.trust_rating([1.0, 5.0], ["", ""], adjusted_rating=4.2) == pytest.approx(4.2)


def test_trust_rating_mock_c1_inputs(stub_scores):
    """The 12 made-up reviews behind trust_rating 4.48 for c1 in shared/mocks/search_response.json."""
    ratings = [5, 5, 5, 5, 5, 5, 5, 4, 4, 4, 3, 1]
    word_counts = [140, 95, 60, 30, 12, 8, 150, 80, 40, 20, 110, 25]
    texts = ["word " * n for n in word_counts]
    assert round(reviews.trust_rating(ratings, texts, adjusted_rating=4.784), 3) == 4.48
