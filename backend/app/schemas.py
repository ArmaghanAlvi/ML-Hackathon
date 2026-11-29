"""schemas.py: contract C1 (Search API). See docs/contracts.md.

Owner: Shared contract (maintained by Stream C) · Roadmap: Stage 0d
CONTRACT FILE: do not change without team approval. Mirrored in frontend/src/types/api.ts;
the canonical example is shared/mocks/search_response.json.
"""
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
