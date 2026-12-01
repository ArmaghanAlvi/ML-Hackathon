"""Shared fixtures for backend tests. Tests never call the network."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_PATH = REPO_ROOT / "shared" / "mocks" / "search_response.json"
VECTORS_PATH = REPO_ROOT / "shared" / "ranking_test_vectors.json"


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch, tmp_path):
    """Default (mock, histogram matcher) settings regardless of a developer's .env; cache writes go
    to tmp. The settings and matcher caches are cleared around every test so order never matters."""
    from backend.app.config import get_settings
    from backend.app.services.matcher import get_matcher

    monkeypatch.setenv("USE_MOCK_RESPONSE", "true")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("MATCHER_BACKEND", "histogram")  # a .env with siglip must not make tests need torch
    get_settings.cache_clear()
    get_matcher.cache_clear()
    yield
    get_settings.cache_clear()
    get_matcher.cache_clear()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Any test that reaches SerpApi or an image download without patching it fails loudly."""
    from backend.app.services import images, serp

    def _blocked(*args, **kwargs):
        raise AssertionError("tests must never call the network")

    monkeypatch.setattr(serp, "_http_get", _blocked)
    monkeypatch.setattr(serp, "_http_upload", _blocked)
    monkeypatch.setattr(images, "_download", _blocked)


@pytest.fixture
def client() -> TestClient:
    from backend.app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def mock_json() -> dict:
    return json.loads(MOCK_PATH.read_text())
