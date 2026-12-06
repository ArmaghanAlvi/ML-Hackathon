"""The live pipeline end to end with fake SerpApi + fake image downloads. All offline."""
import base64

import pytest

from backend.app.config import get_settings
from backend.app.schemas import Box, SearchRequest
from backend.app.services import detect, images, pipeline, reviews, serp
from backend.tests.fakes import FakeSerp, fake_download, image_url, png
from ml.inference.reviews import length_score


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("SERPAPI_KEY", "test-key")
    monkeypatch.setenv("USE_MOCK_RESPONSE", "false")
    get_settings.cache_clear()
    f = FakeSerp()
    monkeypatch.setattr(serp, "_http_get", f.get)
    monkeypatch.setattr(serp, "_http_upload", f.upload)
    monkeypatch.setattr(images, "_download", fake_download)
    monkeypatch.setattr(reviews, "score_reviews", length_score)  # formula tests, not the model
    return f


@pytest.fixture
def reviews_on(monkeypatch):
    monkeypatch.setenv("REVIEWS_ENABLED", "true")
    get_settings.cache_clear()


def b64(color="red"):
    return base64.b64encode(png(color)).decode()


# ---------------------------------------------------------------------------
# Image mode
# ---------------------------------------------------------------------------
def test_full_pipeline_returns_a_valid_response(fake):
    resp = pipeline.run_search(SearchRequest(image_base64=b64("red")))
    by_id = {c.id: c for c in resp.candidates}

    # Lens entry without an image is dropped; Shopping duplicate of lens 1 is de-duplicated.
    assert set(by_id) == {"l1", "l2", "l3", "l4", "s1", "s3", "s4"}
    assert resp.mode == "image"
    assert by_id["l1"].match_label == "identical"
    assert by_id["l2"].match_label in {"identical", "similar"}  # fetched via thumbnail fallback
    assert by_id["l3"].match_label == "none"                    # blue vs red
    assert by_id["l4"].currency == "EUR"

    # Ranking only uses USD identical/similar candidates.
    for key in ("top_cheapest", "top_rated", "best_value", "frontier"):
        assert set(getattr(resp, key)) <= {"l1", "l2", "s1", "s4"}, key
    assert resp.top_cheapest[:2] == ["s4", "s1"]
    assert by_id["l1"].adjusted_rating is not None and by_id["l3"].adjusted_rating is None

    # C5: always at least one box; with no detector it is the whole image, and it is selected.
    assert resp.detections == [detect.whole_image_box()] and resp.selected_box == detect.whole_image_box()
    assert resp.cached is False
    assert {"decode", "detect", "lens", "shopping", "match", "rank", "reviews", "total"} <= set(resp.timings_ms)
    assert fake.engines() == ["google_lens", "google_shopping"]  # reviews are off by default
    assert fake.calls[1]["q"] == "HydroPeak 32 oz Bottle Red"


def test_condition_field(fake):
    by_id = {c.id: c for c in pipeline.run_search(SearchRequest(image_base64=b64("red"))).candidates}
    assert by_id["s1"].condition == "used"          # Shopping second_hand_condition
    assert by_id["s4"].condition == "refurbished"   # title keyword "Renewed"
    assert by_id["l1"].condition is None            # no evidence -> null, never guessed "new"
    assert by_id["s1"].description is None          # condition no longer leaks into description


def test_candidates_are_grouped_by_label_then_score(fake):
    resp = pipeline.run_search(SearchRequest(image_base64=b64("red")))
    order = {"identical": 0, "similar": 1, "none": 2}
    keys = [(order[c.match_label], -c.match_score) for c in resp.candidates]
    assert keys == sorted(keys)


def test_second_identical_request_is_served_from_cache(fake):
    req = SearchRequest(image_base64=b64("red"))
    first = pipeline.run_search(req)
    second = pipeline.run_search(req)
    assert second.cached is True and second.query_id == first.query_id
    assert len(fake.calls) == 2


def test_refinement_reuses_lens_and_only_costs_shopping(fake):
    pipeline.run_search(SearchRequest(image_base64=b64("red")))
    resp = pipeline.run_search(SearchRequest(image_base64=b64("red"), text="yellow version"))
    assert fake.engines() == ["google_lens", "google_shopping", "google_shopping"]
    assert fake.calls[-1]["q"] == "HydroPeak 32 oz Bottle Red yellow version"
    assert resp.cached is False


def test_url_input_without_box_uses_lens_url_flow(fake):
    pipeline.run_search(SearchRequest(image_url=image_url("red")))
    assert fake.calls[0]["url"] == image_url("red") and fake.uploads == []


def test_user_box_overrides_detector_and_crop_is_uploaded(fake):
    box = Box(x=0.1, y=0.1, w=0.5, h=0.5, label="user", score=1.0)
    resp = pipeline.run_search(SearchRequest(image_url=image_url("red"), box=box))
    assert resp.selected_box == box and len(fake.uploads) == 1
    assert resp.detections == [detect.whole_image_box()]


def test_demo_cached_mode_works_offline_after_one_live_run(fake, monkeypatch):
    req = SearchRequest(image_base64=b64("red"))
    live = pipeline.run_search(req)
    monkeypatch.setenv("DEMO_CACHED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(images, "_download", lambda url: (_ for _ in ()).throw(AssertionError("network")))
    cached = pipeline.run_search(req)
    assert cached.cached is True
    assert [c.match_label for c in cached.candidates] == [c.match_label for c in live.candidates]


def test_demo_cached_miss_raises(fake, monkeypatch):
    monkeypatch.setenv("DEMO_CACHED", "true")
    get_settings.cache_clear()
    with pytest.raises(serp.CacheMiss):
        pipeline.run_search(SearchRequest(image_base64=b64("blue")))


def test_empty_lens_result_gives_empty_lists(fake):
    fake.lens = {"error": "Google Lens hasn't returned any results for this query."}
    resp = pipeline.run_search(SearchRequest(image_base64=b64("green")))
    assert resp.candidates == [] and resp.top_cheapest == [] and resp.frontier == []
    assert fake.engines() == ["google_lens"]  # no title -> no Shopping search


def test_malformed_serp_bodies_do_not_crash(fake):
    fake.lens = {"visual_matches": "oops"}
    fake.shopping = {"shopping_results": [None, 3, {"title": "no link"}]}
    resp = pipeline.run_search(SearchRequest(image_base64=b64("red"), text="bottle"))
    assert resp.candidates == []


# ---------------------------------------------------------------------------
# Text mode (4j)
# ---------------------------------------------------------------------------
def test_text_only_search(fake):
    resp = pipeline.run_search(SearchRequest(text="  HydroPeak   32oz bottle "))
    assert resp.mode == "text"
    assert fake.engines() == ["google_shopping"] and fake.calls[0]["q"] == "HydroPeak 32oz bottle"
    assert fake.uploads == []
    assert resp.detections == [] and resp.selected_box is None
    assert [c.id for c in resp.candidates] == ["s1", "s2", "s3", "s4"]  # Shopping order kept
    assert all(c.match_label is None and c.match_score is None for c in resp.candidates)
    # Text-mode pool: every USD-priced candidate, no label filter.
    assert resp.top_cheapest == ["s4", "s1", "s2"]
    assert set(resp.frontier) <= {"s1", "s2", "s3", "s4"} and resp.top_rated[0] == "s3"
    assert {"shopping", "rank", "reviews", "total"} <= set(resp.timings_ms)
    assert resp.cached is False


def test_text_only_is_cached_and_works_with_shopping_disabled(fake, monkeypatch):
    monkeypatch.setenv("SHOPPING_ENABLED", "false")  # only gates image mode's extra search
    get_settings.cache_clear()
    first = pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    second = pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    assert second.cached is True and second.query_id == first.query_id
    assert fake.engines() == ["google_shopping"]


def test_text_only_demo_cached_miss_raises(fake, monkeypatch):
    monkeypatch.setenv("DEMO_CACHED", "true")
    get_settings.cache_clear()
    with pytest.raises(serp.CacheMiss):
        pipeline.run_search(SearchRequest(text="never searched"))


# ---------------------------------------------------------------------------
# Reviews (7e)
# ---------------------------------------------------------------------------
def test_reviews_fill_trust_scanned_and_top_reviews(fake, reviews_on):
    resp = pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    by_id = {c.id: c for c in resp.candidates}
    assert fake.engines().count("google_immersive_product") == 3     # top 3 products only

    s1 = by_id["s1"]
    assert s1.reviews_scanned == 2
    h = length_score(["Great. " + ("word " * 120).strip(), "meh"])
    expected = (h[0] * 5 + h[1] * 2 + 1.0 * s1.adjusted_rating) / (sum(h) + 1.0)   # k = 1
    assert s1.trust_rating == pytest.approx(expected)
    assert s1.top_reviews[0].startswith("Great. word") and s1.top_reviews[0].endswith("…")
    assert s1.top_reviews[1] == "meh"                                 # most helpful first

    assert by_id["s4"].trust_rating is None and by_id["s4"].reviews_scanned is None  # empty page
    assert by_id["s4"].top_reviews == []
    assert by_id["s2"].top_reviews == []                                # no page token


def test_reviews_are_cached_and_off_by_default(fake, reviews_on, monkeypatch):
    pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    assert fake.engines().count("google_immersive_product") == 3     # second run all cache hits

    monkeypatch.setenv("REVIEWS_ENABLED", "false")
    get_settings.cache_clear()
    fake.calls.clear()
    resp = pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    assert fake.engines() == [] and all(c.trust_rating is None for c in resp.candidates)


def test_review_failures_never_break_the_search(fake, reviews_on):
    fake.products = {}  # every product page errors
    resp = pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    assert resp.candidates and all(c.trust_rating is None for c in resp.candidates)


def test_reviews_respect_the_budget(fake, reviews_on, monkeypatch):
    monkeypatch.setenv("REVIEWS_BUDGET", "1")
    get_settings.cache_clear()
    pipeline.run_search(SearchRequest(text="hydropeak bottle"))
    assert fake.engines().count("google_immersive_product") == 1
    pipeline.run_search(SearchRequest(text="hydropeak bottle"))      # budget used up; cached one still served
    assert fake.engines().count("google_immersive_product") == 1


def test_reviews_in_image_mode(fake, reviews_on):
    resp = pipeline.run_search(SearchRequest(image_base64=b64("red")))
    by_id = {c.id: c for c in resp.candidates}
    assert by_id["s1"].trust_rating is not None and by_id["s1"].reviews_scanned == 2
    assert by_id["l1"].top_reviews == []  # Lens results have no product page token


def test_currency_parsing():
    assert pipeline._currency("$19.99") == "USD"
    assert pipeline._currency("€") == "EUR"
    assert pipeline._currency(None) == "USD"
    assert pipeline._currency("C$12") == "CAD"


# ---------------------------------------------------------------------------
# Shopping query cleaning (titles taken from the Stage 1a run, 2026-12-05)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw, clean", [
    ("Dept 56 Sandra Magsamen Mug the Simplest Pleasures Are ...", "Dept 56 Sandra Magsamen Mug the Simplest Pleasures Are"),
    ("Bass Jaxx Radiant Led Wireless Speaker (1 each) Delivery or ...", "Bass Jaxx Radiant Led Wireless Speaker"),
    ("Amazon.com: Razer DeathAdder V3 Pro Wireless Gaming Mouse ...", "Razer DeathAdder V3 Pro Wireless Gaming Mouse"),
    ("1200mah Large Battery Mini Portable Handheld Fan …", "1200mah Large Battery Mini Portable Handheld Fan"),
    ("Hydro Flask 32 oz Wide Mouth - Walmart.com", "Hydro Flask 32 oz Wide Mouth"),
    ("Stanley Quencher H2.0 | Target", "Stanley Quencher H2.0"),
    ("Apple AirPods Pro (2nd Gen) – Best Buy", "Apple AirPods Pro (2nd Gen)"),
    ("T-Shirt - Cotton Crew", "T-Shirt - Cotton Crew"),          # a dash inside a product name stays
    ("Free Shipping Yeti Rambler 20 oz Tumbler", "Yeti Rambler 20 oz Tumbler"),
    ("", ""), (None, ""),
])
def test_clean_title(raw, clean):
    assert pipeline.clean_title(raw) == clean


def test_clean_title_caps_length():
    assert len(pipeline.clean_title(" ".join(f"w{i}" for i in range(30))).split()) == pipeline.MAX_QUERY_WORDS


def test_shopping_query_uses_top_match_and_skips_articles():
    lens = {"visual_matches": [
        {"title": "The Best mouse for gaming and esports Deathadder v3 pro or ..."},   # article
        {"title": "Amazon.com: Razer DeathAdder V3 Pro Wireless Gaming Mouse ..."},
        {"title": "Razer DeathAdder V3 Pro Right-Handed", "price": {"extracted_value": 99.99}},
    ]}
    assert pipeline.shopping_query(lens, None) == "Razer DeathAdder V3 Pro Wireless Gaming Mouse"
    assert pipeline.shopping_query(lens, "  white ") == "Razer DeathAdder V3 Pro Wireless Gaming Mouse white"
    # A priced but more generic #2 does not beat Lens's #1 (1a speaker photo).
    speaker = {"visual_matches": [
        {"title": "Bass Jaxx Radiant Led Wireless Speaker (1 each) Delivery or ..."},
        {"title": "Bluetooth Speaker Radiant Led Light up Wireless Speaker ...", "price": {"extracted_value": 20}},
    ]}
    assert pipeline.shopping_query(speaker, None) == "Bass Jaxx Radiant Led Wireless Speaker"
    only_articles = {"visual_matches": [{"title": "Top 10 mugs of 2026"}]}
    assert pipeline.shopping_query(only_articles, None) == "Top 10 mugs of 2026"


def test_shopping_query_falls_back_to_first_title_then_text():
    assert pipeline.shopping_query({"visual_matches": [{"title": "Forget-Me-Not Mug"}]}, None) == "Forget-Me-Not Mug"
    assert pipeline.shopping_query({}, "blue mug") == "blue mug"
    assert pipeline.shopping_query({}, None) is None
