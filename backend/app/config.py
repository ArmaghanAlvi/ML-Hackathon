"""config.py

Owner: Stream C · Roadmap: Stage 4a
Purpose: settings loaded from environment / .env (keys mirror .env.example).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    SERPAPI_KEY: str = ""
    USE_MOCK_RESPONSE: bool = True
    DEMO_CACHED: bool = False
    CACHE_DIR: str = "backend/app/cache"
    THRESHOLDS_PATH: str = "ml/artifacts/thresholds.json"
    CORS_ORIGINS: str = "http://localhost:5173"  # comma-separated
    HF_MATCHER_REPO: str = ""
    MATCHER_BACKEND: Literal["histogram", "siglip"] = "histogram"   # histogram | siglip; siglip needs requirements-models.txt and Stream A's A2

    # SerpApi (Stage 4b)
    SERPAPI_TIMEOUT_S: float = 30.0      # Lens can take several seconds
    SHOPPING_ENABLED: bool = True        # one extra search per new query (refinements reuse Lens)
    SERP_GL: str = "us"                  # country
    SERP_HL: str = "en"                  # language
    MAX_LENS_CANDIDATES: int = 20
    MAX_SHOPPING_CANDIDATES: int = 10

    # Reviews (Stage 7e). Fixed server settings, not user controls. Off by default to protect quota:
    # turn on for demo caching. Each fetched product page costs 1 search (cached afterwards).
    REVIEWS_ENABLED: bool = False
    REVIEWS_TOP_N: int = 3               # products per search that get reviews (top 2-3 only)
    REVIEWS_BUDGET: int = 20             # max real product-page searches ever (decisions.md budget)
    REVIEWS_PER_CARD: int = 3            # most helpful reviews shown on a card (top_reviews)

    # Detection (Stage 4c); the CP1 decision goes in docs/decisions.md
    DETECTOR: str = "none"               # "none" = whole image / user box, "yolo" = ultralytics
    DETECTOR_WEIGHTS: str = "yolo26n.pt"
    CROP_PADDING: float = 0.05           # fraction of the box size added on each side

    # Image fetching (Stage 4d)
    IMAGE_FETCH_TIMEOUT_S: float = 5.0
    IMAGE_FETCH_WORKERS: int = 8
    MAX_IMAGE_BYTES: int = 8_000_000     # per downloaded image and per base64 upload

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
