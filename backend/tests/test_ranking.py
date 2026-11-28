"""C7 ranking tests driven by the ranking test vectors.

- shared/ranking_test_vectors.json: the contract file (skipped while `cases` is empty).
- backend/tests/data/ranking_test_vectors.proposed.json: Stream C's proposed cases, waiting for
  team approval. Once approved they are copied into the shared file and this file can be deleted.
"""
import json
from pathlib import Path

import pytest

from backend.app.services import ranking

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "shared" / "ranking_test_vectors.json"
PROPOSED = Path(__file__).resolve().parent / "data" / "ranking_test_vectors.proposed.json"

TOL = 1e-6


def _cases(path: Path) -> list[dict]:
    return json.loads(path.read_text())["cases"] if path.is_file() else []


SHARED_CASES = _cases(SHARED)
PROPOSED_CASES = _cases(PROPOSED)


def _check(case: dict) -> None:
    inp, exp = case["input"], case["expected"]
    out = ranking.top_k_lists(inp["candidates"], weight=inp.get("weight", 0.5))
    assert set(out["adjusted_rating"]) == set(exp["adjusted_rating"])
    for cid, val in exp["adjusted_rating"].items():
        assert out["adjusted_rating"][cid] == pytest.approx(val, abs=TOL)
    assert out["top_cheapest"] == exp["top_cheapest"]
    assert out["top_rated"] == exp["top_rated"]
    assert sorted(out["frontier"]) == sorted(exp["frontier"])
    assert out["best_value"] == exp["best_value"]


@pytest.mark.skipif(not SHARED_CASES, reason="shared/ranking_test_vectors.json has no cases yet")
@pytest.mark.parametrize("case", SHARED_CASES, ids=[c.get("name", str(i)) for i, c in enumerate(SHARED_CASES)])
def test_ranking_vector(case):
    _check(case)


@pytest.mark.skipif(not PROPOSED_CASES, reason="no proposed vectors file")
@pytest.mark.parametrize("case", PROPOSED_CASES, ids=[c.get("name", str(i)) for i, c in enumerate(PROPOSED_CASES)])
def test_proposed_ranking_vector(case):
    _check(case)


def test_none_label_and_missing_price_are_outside_the_pool():
    cands = [
        {"id": "keep", "price": 10.0, "rating": 4.0, "review_count": 5, "match_label": "identical"},
        {"id": "sim", "price": 12.0, "rating": 4.5, "review_count": 5, "match_label": "similar"},
        {"id": "none", "price": 1.0, "rating": 5.0, "review_count": 999, "match_label": "none"},
        {"id": "noprice", "price": None, "rating": 5.0, "review_count": 999, "match_label": "identical"},
        {"id": "zero", "price": 0.0, "rating": 5.0, "review_count": 999, "match_label": "identical"},
    ]
    out = ranking.top_k_lists(cands)
    for key in ("top_cheapest", "top_rated", "frontier", "best_value"):
        assert set(out[key]) <= {"keep", "sim"}, key
    assert set(out["adjusted_rating"]) == {"keep", "sim"}


def test_empty_input():
    out = ranking.top_k_lists([])
    assert out == {"adjusted_rating": {}, "top_cheapest": [], "top_rated": [], "frontier": [], "best_value": []}
