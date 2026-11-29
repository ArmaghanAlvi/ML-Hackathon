# Contracts (C1–C7)

These are the interfaces between the four streams. **Changing any of them needs a PR approved by everyone affected**, announced in the team chat. Agents: never edit this file (or the code mirrors listed below) unless the human says the team approved it.

Contract files: `docs/contracts.md`, `backend/app/schemas.py`, `frontend/src/types/api.ts`, `shared/mocks/search_response.json`, `shared/ranking_test_vectors.json`, `docs/decisions.md`.

---

## C1. Search API

`POST /api/search`. Producer: C. Consumer: D.
Code: `backend/app/schemas.py` (source of truth), mirrored in `frontend/src/types/api.ts`. Canonical example: `shared/mocks/search_response.json` (must validate against `SearchResponse`).

```python
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

MatchLabel = Literal["identical", "similar", "none"]
Condition = Literal["new", "used", "refurbished"]
SearchMode = Literal["image", "text"]


class Box(BaseModel):
    x: float = Field(ge=0, le=1)  # normalized top-left x
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)
    label: str
    score: float = Field(ge=0, le=1)


class SearchRequest(BaseModel):
    image_base64: Optional[str] = None
    image_url: Optional[str] = None
    text: Optional[str] = None           # refinement, or the whole query in text-only mode
    box: Optional[Box] = None            # user-adjusted box; None = auto

    @model_validator(mode="after")
    def check_inputs(self):
        has_image = self.image_base64 is not None or self.image_url is not None
        if self.image_base64 is not None and self.image_url is not None:
            raise ValueError("provide at most one of image_base64 or image_url")
        if not has_image and not (self.text or "").strip():
            raise ValueError("provide an image, or text for a text-only search")
        if not has_image and self.box is not None:
            raise ValueError("box requires an image")
        return self


class Candidate(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    price: Optional[float] = None
    currency: str = "USD"
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    review_count: Optional[int] = Field(default=None, ge=0)
    adjusted_rating: Optional[float] = Field(default=None, ge=0, le=5)  # Bayesian (C7)
    trust_rating: Optional[float] = Field(default=None, ge=0, le=5)     # review-model weighted (Stream B)
    source: str                       # store name
    link: str
    image_url: str
    match_label: Optional[MatchLabel] = None                           # null only in text mode
    match_score: Optional[float] = Field(default=None, ge=0, le=1)     # null only in text mode
    condition: Optional[Condition] = None
    reviews_scanned: Optional[int] = Field(default=None, ge=0)        # reviews fed to trust_rating
    top_reviews: list[str] = []


class SearchResponse(BaseModel):
    query_id: str
    detections: list[Box]
    selected_box: Optional[Box] = None
    candidates: list[Candidate]
    top_cheapest: list[str]           # candidate ids, max 3
    top_rated: list[str]
    best_value: list[str]
    frontier: list[str]               # Pareto-optimal candidate ids
    cached: bool
    timings_ms: dict[str, float] = {}
    mode: SearchMode = "image"

    @model_validator(mode="after")
    def check_match_fields(self):
        for c in self.candidates:
            has_label = c.match_label is not None
            has_score = c.match_score is not None
            if self.mode == "image" and not (has_label and has_score):
                raise ValueError(f"candidate {c.id}: match_label and match_score are required in image mode")
            if self.mode == "text" and (has_label or has_score):
                raise ValueError(f"candidate {c.id}: match_label and match_score must be null in text mode")
        return self
```

Rules:
- At most one image (`image_base64` or `image_url`).
- With no image, `text` is required (non-blank): a text-only search.
- `box` requires an image.
- `mode` is `"image"` (default) for an image search and `"text"` for a text-only search.
- `match_label` and `match_score` are null only in text mode: in image mode every candidate has both, in text mode none has either.

Errors: every error body is `{"detail": {"code": str, "message": str}}`, except `422`, which uses FastAPI's default validation body.

| Status | `code` | Meaning |
|---|---|---|
| 400 | `bad_image` | `image_base64` / `image_url` could not be read, or the URL is not allowed |
| 422 | (FastAPI default) | Invalid request body, including the rules above |
| 501 | `not_implemented` | Text-only search (no image) with `USE_MOCK_RESPONSE=false`; ships in Stage 4j |
| 502 | `upstream_error` | SerpApi failed for another reason |
| 503 | `cache_miss` | `DEMO_CACHED=true` and this query (or a candidate image) was never cached |
| 503 | `quota_exhausted` | SerpApi is out of searches |
| 503 | `no_api_key` | `SERPAPI_KEY` is not set |

---

## C2. Matcher interface

`ml/inference/matcher.py`. Producer: A. Consumers: C and B.

```python
class Matcher:
    @classmethod
    def load(cls, weights_dir: str | None = None, thresholds_path: str | None = None,
             backend: str | None = None) -> "Matcher": ...  # `backend` added by Stream A in A2
    def score(self, query: "PIL.Image.Image", candidates: list["PIL.Image.Image"]) -> list[float]: ...  # each in [0,1]
    def label(self, scores: list[float]) -> list[str]: ...  # "identical" | "similar" | "none"
    def heatmap(self, query, candidate) -> "np.ndarray": ...  # stretch
```

Labeling rule: `score >= identical` → `"identical"`, else `score >= similar` → `"similar"`, else `"none"`, using the thresholds in C5.

- **Day-one stub:** zero-shot SigLIP 2; cosine similarity s mapped to [0, 1] by (s + 1) / 2; placeholder cutoffs, never tuned on demo objects or real-photo test images.
- **Selection:** `MATCHER_BACKEND=histogram|siglip` (default `histogram`, the colour-histogram placeholder for laptops and CI). The optional `backend: str | None = None` parameter of `Matcher.load` (added by Stream A in A2) falls back to the `MATCHER_BACKEND` env var.

---

## C3. Reviews interface

`ml/inference/reviews.py`. Producer: B. Consumer: C.

```python
def score_reviews(texts: list[str]) -> list[float]: ...  # P(helpful) per review, each in [0, 1], same length as input
```

---

## C4. Cache format

Producer: C. Consumers: B and D (cached mode).

- `backend/app/cache/<sha256>.json` holds the **raw** SerpApi response JSON (no reshaping).
- Key: `sha256(image_bytes + engine + (text or ""))`, hex digest (see `backend/app/services/cache.py::cache_key`).
- `labeling/lens_cache/<photo_id>.json` uses the same raw format.

---

## C5. Artifacts

Producers: A and B. Consumers: C, plus D for charts.

- Matcher weights go in a **public** HF Hub repo (name recorded in `docs/decisions.md`, env `HF_MATCHER_REPO`), **never in git**.
- `ml/artifacts/thresholds.json` holds `{"identical": float, "similar": float}` (extra keys starting with `_` are comments and ignored).
- Metrics go in `ml/artifacts/metrics/*.json`; figures in `ml/artifacts/figures/*.png`.

---

## C6. Labels

Producer: B. Consumer: A (re-ranker).

`labeling/labels.csv` columns: `photo_id, candidate_pos, candidate_link, candidate_image, label, labeler`, where `label` is one of `identical | similar | none`.

---

## C7. Ranking spec

Implemented in both `backend/app/services/ranking.py` (C) and `frontend/src/lib/ranking.ts` (D). Both must pass `shared/ranking_test_vectors.json`. The test vectors (Stream C's 12 cases) were approved Sat 11/28 and live in `shared/ranking_test_vectors.json`.

- **Pool:** candidates with `match_label` of `identical` or `similar`, a non-null `price`, and (for rating-based lists) a non-null `rating`.
- **USD only:** only USD prices enter the pool (pipeline filter, before ranking).
- **Text-mode pool:** In text mode the pool is every USD-priced candidate with price > 0 (no match-label filter).
- **Adjusted rating:** `adj = (v/(v+m))·R + (m/(v+m))·C`, where R = the candidate's rating, v = its review count (null → 0), C = mean rating of the pool, and m = median review count of the pool (minimum 1).
- **Top cheapest:** the 3 lowest prices.
- **Top rated:** the 3 highest `adj`, ties broken by higher v.
- **Frontier:** candidates not dominated by any other. A dominates B if A's price is no higher, A's `adj` is no lower, and at least one is strictly better.
- **Best value:** the top 3 by `w·norm(adj) + (1−w)·(1 − norm(log(price)))`, where `norm` is min-max over the pool (0.5 if all values are equal) and the default `w = 0.5`.
- **Interpretation rules** (also in the vectors file's `_interpretations`):
  - Rated pool = candidates with a non-null rating. C (mean rating) and m (median review count) are computed over the rated pool only.
  - adjusted_rating, top_rated, frontier and best_value contain rated-pool ids only; top_cheapest includes unrated candidates.
  - m is the statistical median (even count: mean of the two middle values), then max(m, 1). Null review_count counts as 0.
  - Ties: top_cheapest -> lower price, then input order. top_rated -> higher adj, then higher review_count, then input order. best_value -> higher score, then input order.
  - Prices <= 0 are excluded from the pool.
- **Price-outlier rule:** deferred; decided at CP2 after seeing real results.
- **Test vector case format:**
  ```json
  {
    "name": "...",
    "input": {"candidates": [{"id": "...", "price": 0.0, "rating": 0.0, "review_count": 0}], "weight": 0.5},
    "expected": {
      "adjusted_rating": {"<id>": 0.0},
      "top_cheapest": ["..."],
      "top_rated": ["..."],
      "frontier": ["..."],
      "best_value": ["..."]
    }
  }
  ```
  Floats are compared at a tolerance of `1e-6`. Test vector candidates are all already in the pool (no `match_label` field).
