"""condition.py (Stage 4i): structured field first, then title keywords, never a guessed "new"."""
import pytest

from backend.app.services.condition import from_field, from_title, infer_condition


@pytest.mark.parametrize("value, expected", [
    ("used", "used"), ("Used - Good", "used"), ("Pre-owned", "used"), ("Like New", "used"),
    ("Open box", "used"), ("refurbished", "refurbished"), ("Renewed", "refurbished"),
    ("Certified Refurbished", "refurbished"), ("Used - Refurbished", "refurbished"),
    ("New", "new"), ("Brand new", "new"), ("new other (see details)", None),
    ("", None), (None, None), (3, None),
])
def test_from_field(value, expected):
    assert from_field(value) == expected


@pytest.mark.parametrize("title, expected", [
    ("Apple iPhone 13, 128GB (Renewed)", "refurbished"),
    ("Kindle Paperwhite - Reconditioned", "refurbished"),
    ("Pre-Owned Hydro Flask 32 oz", "used"),
    ("Open-Box Bose QC45", "used"),
    ("OXO Spatula (Used)", "used"),
    ("Second hand Yeti tumbler", "used"),
    ("Water bottle can be used for hiking", None),   # verb, not a condition
    ("Spatula used to flip pancakes", None),
    ("Unused spatula", None),
    ("New Balance 990v6", None),                      # "new" is never inferred from a title
    ("Brand New 2026 Model Bottle", None),
    ("", None), (None, None),
])
def test_from_title(title, expected):
    assert from_title(title) == expected


def test_field_beats_title():
    assert infer_condition("new", "Bottle (Renewed)") == "refurbished"  # a "Renewed" listing is not new
    assert infer_condition("used", "Bottle (Renewed)") == "used"        # a non-"new" field is trusted
    assert infer_condition("New", "Great bottle") == "new"
    assert infer_condition(None, "Bottle (Renewed)") == "refurbished"
    assert infer_condition("garbage", "Pre-owned bottle") == "used"
    assert infer_condition(None, None) is None
