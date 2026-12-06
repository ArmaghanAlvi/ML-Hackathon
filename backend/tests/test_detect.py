"""detect.py fallback + crop, and the reviews service's trust_rating."""
import pytest
from PIL import Image

from backend.app.schemas import Box
from backend.app.services import detect, reviews
from ml.inference.reviews import length_score


WHOLE = detect.whole_image_box()


def _yolo(monkeypatch, fn):
    from backend.app.config import get_settings
    monkeypatch.setenv("DETECTOR", "yolo")
    get_settings.cache_clear()
    monkeypatch.setattr(detect, "_detect_yolo", fn)


def test_default_detector_returns_one_whole_image_box():
    boxes = detect.detect(Image.new("RGB", (100, 100)))
    assert boxes == [WHOLE]
    assert (WHOLE.x, WHOLE.y, WHOLE.w, WHOLE.h, WHOLE.label) == (0.0, 0.0, 1.0, 1.0, "whole image")


def test_yolo_failure_falls_back_to_whole_image(monkeypatch):
    def boom(image):
        raise ImportError("ultralytics not installed")

    _yolo(monkeypatch, boom)
    assert detect.detect(Image.new("RGB", (100, 100))) == [WHOLE]


def test_yolo_finding_nothing_falls_back_to_whole_image(monkeypatch):
    _yolo(monkeypatch, lambda image: [])
    assert detect.detect(Image.new("RGB", (100, 100))) == [WHOLE]


def test_yolo_boxes_sorted_by_score(monkeypatch):
    a = Box(x=0.1, y=0.1, w=0.2, h=0.2, label="cup", score=0.4)
    b = Box(x=0.5, y=0.5, w=0.3, h=0.3, label="bottle", score=0.9)
    _yolo(monkeypatch, lambda image: [a, b])
    assert detect.detect(Image.new("RGB", (100, 100))) == [b, a]


def test_covers_whole_image():
    assert detect.covers_whole_image(None) and detect.covers_whole_image(WHOLE)
    assert not detect.covers_whole_image(Box(x=0.0, y=0.0, w=0.9, h=1.0, label="x", score=1.0))


def test_crop_whole_image_box_is_a_no_op():
    img = Image.new("RGB", (200, 100))
    assert detect.crop_to_box(img, WHOLE) is img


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
    assert reviews.TRUST_K == 1.0  # docs/decisions.md: k = 1 (confirmed 2026-12-03, TICKET-B15)
    assert t == pytest.approx((1.0 * 5 + 0.01 * 1 + 1 * 4.0) / (1.01 + 1))  # 9.01 / 2.01


def test_trust_rating_null_cases():
    assert reviews.trust_rating([], [], adjusted_rating=4.0) is None
    assert reviews.trust_rating([5.0], ["word " * 50], adjusted_rating=None) is None


def test_trust_rating_all_zero_helpfulness_returns_adjusted_rating(stub_scores):
    assert reviews.trust_rating([1.0, 5.0], ["", ""], adjusted_rating=4.2) == pytest.approx(4.2)


def test_trust_rating_mock_c1_inputs(stub_scores):
    """The 12 made-up reviews behind trust_rating 4.48 for c1 in shared/mocks/search_response.json.
    The mock was written when k was 3, so k=3 is passed explicitly; the app uses TRUST_K = 1."""
    ratings = [5, 5, 5, 5, 5, 5, 5, 4, 4, 4, 3, 1]
    word_counts = [140, 95, 60, 30, 12, 8, 150, 80, 40, 20, 110, 25]
    texts = ["word " * n for n in word_counts]
    assert round(reviews.trust_rating(ratings, texts, adjusted_rating=4.784, k=3.0), 3) == 4.48
