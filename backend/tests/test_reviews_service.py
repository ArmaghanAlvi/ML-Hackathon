"""reviews.py service pieces (7e): parsing user_reviews, picking targets, trimming. All offline."""
from backend.app.services import reviews


def test_parse_user_reviews():
    raw = {"product_results": {"user_reviews": [
        {"rating": 5, "title": "Love it", "text": "Keeps ice   for 24h"},
        {"rating": "4.0", "title": "", "text": "Good"},
        {"rating": 3, "title": "Title only", "text": ""},
        {"rating": 4, "title": "Same", "text": "Same start of text"},
        {"rating": None, "text": "no stars"},
        {"rating": 9, "text": "out of range"},
        {"rating": 2, "text": "   "},
        "not a dict",
    ]}}
    assert reviews.parse_user_reviews(raw) == [
        (5.0, "Love it. Keeps ice for 24h"),
        (4.0, "Good"),
        (3.0, "Title only"),
        (4.0, "Same start of text"),
    ]


def test_parse_user_reviews_tolerates_bad_bodies():
    for raw in ({}, {"product_results": None}, {"product_results": {"user_reviews": "x"}}, None, []):
        assert reviews.parse_user_reviews(raw) == []


def test_pick_targets_interleaves_list_leaders_and_needs_a_token():
    cands = [{"id": i, "_page_token": f"t{i}"} for i in "abcde"] + [{"id": "z"}]
    lists = {"best_value": ["a", "b", "c"], "top_rated": ["d", "a", "e"], "top_cheapest": ["z", "c", "b"]}
    # leaders first: a (best), d (rated), z skipped (no token); then b, c, e ...
    assert [c["id"] for c in reviews.pick_targets(cands, lists, 3)] == ["a", "d", "b"]
    assert reviews.pick_targets(cands, lists, 0) == []
    assert reviews.pick_targets(cands, {}, 3) == []


def test_trim_cuts_on_a_word_boundary():
    assert reviews._trim("short") == "short"
    out = reviews._trim("word " * 100, limit=22)
    assert out == "word word word word…" and len(out) <= 23
