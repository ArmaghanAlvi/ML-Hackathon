import pytest
from pydantic import ValidationError

from backend.app.schemas import SearchRequest, SearchResponse


def test_canonical_mock_validates(mock_json):
    resp = SearchResponse.model_validate(mock_json)
    ids = {c.id for c in resp.candidates}
    assert len(resp.candidates) == 8
    for field in ("top_cheapest", "top_rated", "best_value", "frontier"):
        assert set(getattr(resp, field)) <= ids, field
    labels = [c.match_label for c in resp.candidates]
    assert labels.count("identical") == 3 and labels.count("similar") == 3 and labels.count("none") == 2
    assert any(c.rating is None for c in resp.candidates)
    assert any(c.review_count is None for c in resp.candidates)
    assert resp.cached is False
    assert resp.mode == "image"


def test_request_needs_an_image_or_text():
    with pytest.raises(ValidationError):
        SearchRequest()


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_request_without_image_rejects_empty_text(text):
    with pytest.raises(ValidationError):
        SearchRequest(text=text)


def test_text_only_request_is_valid():
    req = SearchRequest(text="insulated water bottle")
    assert req.image_base64 is None and req.image_url is None and req.text == "insulated water bottle"


def test_box_requires_an_image():
    box = {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5, "label": "bottle", "score": 0.9}
    with pytest.raises(ValidationError):
        SearchRequest(text="bottle", box=box)
    assert SearchRequest(image_url="https://example.com/a.jpg", box=box).box is not None


def test_request_rejects_both_images():
    with pytest.raises(ValidationError):
        SearchRequest(image_url="https://example.com/a.jpg", image_base64="aGVsbG8=")


def test_request_accepts_one_image():
    assert SearchRequest(image_url="https://example.com/a.jpg").image_url
    assert SearchRequest(image_base64="aGVsbG8=").image_base64


def _candidate(**over):
    c = {"id": "x1", "title": "t", "source": "s", "link": "https://example.com/x1",
         "image_url": "https://example.com/x1.png", "match_label": "identical", "match_score": 0.9}
    c.update(over)
    return c


def _response(mode, candidates):
    return {"query_id": "q", "detections": [], "candidates": candidates, "top_cheapest": [],
            "top_rated": [], "best_value": [], "frontier": [], "cached": False, "mode": mode}


def test_image_mode_response_rejects_null_match_fields():
    with pytest.raises(ValidationError):
        SearchResponse.model_validate(_response("image", [_candidate(match_label=None)]))
    with pytest.raises(ValidationError):
        SearchResponse.model_validate(_response("image", [_candidate(match_score=None)]))


def test_text_mode_response_rejects_match_fields():
    with pytest.raises(ValidationError):
        SearchResponse.model_validate(_response("text", [_candidate()]))
    ok = SearchResponse.model_validate(_response("text", [_candidate(match_label=None, match_score=None)]))
    assert ok.mode == "text" and ok.candidates[0].match_label is None


def test_mode_defaults_to_image():
    body = _response("image", [_candidate()])
    del body["mode"]
    assert SearchResponse.model_validate(body).mode == "image"


def test_condition_must_be_one_of_three_values():
    for value in ("new", "used", "refurbished", None):
        assert SearchResponse.model_validate(_response("image", [_candidate(condition=value)]))
    with pytest.raises(ValidationError):
        SearchResponse.model_validate(_response("image", [_candidate(condition="like new")]))


def test_reviews_scanned_must_be_non_negative():
    with pytest.raises(ValidationError):
        SearchResponse.model_validate(_response("image", [_candidate(reviews_scanned=-1)]))
