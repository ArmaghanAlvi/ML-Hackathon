"""condition.py

Owner: Stream C · Roadmap: Stage 4i
Purpose: fill Candidate.condition ("new" | "used" | "refurbished" | None) for the condition
filter (5h), from a structured SerpApi field when present, else from title keywords.

Order of evidence:
1. A structured field (Shopping `second_hand_condition`, Lens `condition`). This is the only
   way a candidate becomes "new": Google says so explicitly.
2. Title keywords: Renewed / Refurbished / Reconditioned -> "refurbished";
   Used / Pre-owned / Open box / Like new -> "used".
3. Otherwise None. "New" is never inferred from a title: "New Balance", "new 2026 model" and
   "brand new design" are too common to trust.

Refurbished wins over used when both appear ("Used - Refurbished"), and used/refurbished title
evidence wins over a structured "new" (a listing titled "Renewed" is not new).
"""
from __future__ import annotations

import re
from typing import Literal, Optional

Condition = Literal["new", "used", "refurbished"]

_REFURB = re.compile(r"\b(?:refurb(?:ished)?|renewed|re-?conditioned|remanufactured)\b", re.I)
# "used" only as a condition, not as a verb: "can be used for hiking" must not match.
_USED = re.compile(
    r"\b(?:pre[- ]?owned|open[- ]box|like[- ]new|second[- ]hand|"
    r"used(?!\s+(?:for|to|with|in|by|as|on|at|when|during|daily|indoors|outdoors)\b))\b",
    re.I,
)
_NEW_FIELD = re.compile(r"^\s*(?:brand[- ])?new\b(?![- ](?:other|open))", re.I)


def _classify(text: str) -> Optional[Condition]:
    if _REFURB.search(text):
        return "refurbished"
    if _USED.search(text):
        return "used"
    return None


def from_field(value: object) -> Optional[Condition]:
    """Map a structured condition value from SerpApi (e.g. 'used', 'Refurbished', 'New')."""
    if not isinstance(value, str) or not value.strip():
        return None
    found = _classify(value)
    if found:
        return found
    if _NEW_FIELD.search(value):
        return "new"
    return None


def from_title(title: object) -> Optional[Condition]:
    """Infer used / refurbished from title keywords; never "new"."""
    return _classify(title) if isinstance(title, str) else None


def infer_condition(field_value: object, title: object) -> Optional[Condition]:
    """Structured field first, then title keywords, else None (title beats a structured "new")."""
    field, titled = from_field(field_value), from_title(title)
    if field == "new" and titled:
        return titled
    return field or titled
