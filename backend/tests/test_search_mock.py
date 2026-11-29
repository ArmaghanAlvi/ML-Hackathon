from backend.app.config import get_settings
from backend.app.schemas import SearchResponse


def test_search_returns_mock(client):
    r = client.post("/api/search", json={"image_url": "https://example.com/a.jpg"})
    assert r.status_code == 200
    body = SearchResponse.model_validate(r.json())
    assert len(body.candidates) == 8


def test_search_rejects_empty_body(client):
    assert client.post("/api/search", json={}).status_code == 422


def test_mock_mode_returns_the_mock_for_text_only(client):
    r = client.post("/api/search", json={"text": "insulated water bottle"})
    assert r.status_code == 200
    body = SearchResponse.model_validate(r.json())
    assert body.mode == "image" and len(body.candidates) == 8


def test_live_mode_text_only_is_501(client, monkeypatch):
    from backend.app.services import pipeline

    monkeypatch.setenv("USE_MOCK_RESPONSE", "false")
    get_settings.cache_clear()

    def must_not_run(req):
        raise AssertionError("text-only requests must not reach the image pipeline")

    monkeypatch.setattr(pipeline, "run_search", must_not_run)
    r = client.post("/api/search", json={"text": "insulated water bottle"})
    assert r.status_code == 501
    assert r.json()["detail"] == {"code": "not_implemented", "message": "text-only search ships in Stage 4j"}


def test_live_mode_runs_the_pipeline(client, monkeypatch):
    from backend.app.services import images, serp
    from backend.tests.fakes import FakeSerp, fake_download, image_url

    monkeypatch.setenv("USE_MOCK_RESPONSE", "false")
    monkeypatch.setenv("SERPAPI_KEY", "test-key")
    get_settings.cache_clear()
    fake = FakeSerp()
    monkeypatch.setattr(serp, "_http_get", fake.get)
    monkeypatch.setattr(serp, "_http_upload", fake.upload)
    monkeypatch.setattr(images, "_download", fake_download)
    r = client.post("/api/search", json={"image_url": image_url("red")})
    assert r.status_code == 200, r.text
    body = SearchResponse.model_validate(r.json())
    assert body.candidates and body.cached is False


def test_live_mode_error_codes(client, monkeypatch):
    from backend.app.services import pipeline, serp

    monkeypatch.setenv("USE_MOCK_RESPONSE", "false")
    get_settings.cache_clear()
    cases = [
        (serp.QuotaExhausted("out"), 503, "quota_exhausted"),
        (serp.CacheMiss("miss"), 503, "cache_miss"),
        (serp.MissingKey("key"), 503, "no_api_key"),
        (serp.SerpError("boom"), 502, "upstream_error"),
    ]
    for exc, status, code in cases:
        def raiser(req, exc=exc):
            raise exc
        monkeypatch.setattr(pipeline, "run_search", raiser)
        r = client.post("/api/search", json={"image_url": "https://example.com/a.jpg"})
        assert r.status_code == status and r.json()["detail"]["code"] == code


def test_live_mode_bad_base64_is_400(client, monkeypatch):
    monkeypatch.setenv("USE_MOCK_RESPONSE", "false")
    get_settings.cache_clear()
    r = client.post("/api/search", json={"image_base64": "bm90IGFuIGltYWdl"})  # "not an image"
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_image"


def test_quota_endpoint(client):
    r = client.get("/api/quota")
    assert r.status_code == 200 and r.json()["used"] == {}
