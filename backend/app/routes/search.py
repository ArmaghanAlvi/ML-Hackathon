"""search.py

Owner: Stream C · Roadmap: Stage 4a (mock), Stage 4 (live pipeline)
Purpose: POST /api/search (contract C1).

USE_MOCK_RESPONSE=true  -> the canonical mock shared/mocks/search_response.json (any valid request).
USE_MOCK_RESPONSE=false -> the live pipeline (backend/app/services/pipeline.py); text-only
                           requests (no image) return 501 until text-only search ships (Stage 4j).

Errors (detail = {"code": ..., "message": ...}) so the frontend can show the right state:
  400 bad_image        image_base64 / image_url could not be read, or the URL is not allowed
  501 not_implemented  text-only search (no image); ships in Stage 4j
  503 cache_miss       DEMO_CACHED=true and this query was never cached
  503 quota_exhausted  SerpApi is out of searches
  503 no_api_key       SERPAPI_KEY is not set
  502 upstream_error   SerpApi failed for another reason
(422 for an invalid body is FastAPI's default.) The route is a plain `def`, so FastAPI runs it in
a worker thread and the blocking SerpApi / image calls don't stall the server.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from backend.app.config import get_settings
from backend.app.schemas import SearchRequest, SearchResponse
from backend.app.services import images, pipeline, serp

REPO_ROOT = Path(__file__).resolve().parents[3]
MOCK_PATH = REPO_ROOT / "shared" / "mocks" / "search_response.json"

router = APIRouter(tags=["search"])


def load_mock() -> SearchResponse:
    return SearchResponse.model_validate(json.loads(MOCK_PATH.read_text()))


def _err(status: int, code: str, e: Exception) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": str(e)})


@router.post("/search", response_model=SearchResponse)
def search(req: SearchRequest) -> SearchResponse:
    if get_settings().USE_MOCK_RESPONSE:
        return load_mock()
    if req.image_base64 is None and req.image_url is None:
        raise HTTPException(status_code=501, detail={"code": "not_implemented",
                                                     "message": "text-only search ships in Stage 4j"})
    try:
        return pipeline.run_search(req)
    except images.OfflineCacheMiss as e:
        raise _err(503, "cache_miss", e) from e
    except images.ImageError as e:
        raise _err(400, "bad_image", e) from e
    except serp.CacheMiss as e:
        raise _err(503, "cache_miss", e) from e
    except serp.QuotaExhausted as e:
        raise _err(503, "quota_exhausted", e) from e
    except serp.MissingKey as e:
        raise _err(503, "no_api_key", e) from e
    except serp.SerpError as e:
        raise _err(502, "upstream_error", e) from e


@router.get("/quota")
def quota() -> dict:
    """Real SerpApi calls logged so far, per engine (cache hits are free and not counted)."""
    return {"used": serp.quota_used(), "demo_cached": get_settings().DEMO_CACHED}
