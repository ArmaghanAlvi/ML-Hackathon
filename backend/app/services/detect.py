"""detect.py

Owner: Stream C · Roadmap: Stage 1b (detector test), 4c (service)
Purpose: return product boxes (normalized, contract C1 Box) for an image, or apply the CP1
fallback (whole image + user-drawn box). Detector choice is recorded in docs/decisions.md.

DETECTOR=none (default): no automatic boxes. The matcher and Lens use the user's box if they sent
  one, otherwise the whole image. This is the fallback from roadmap 1b and needs no model.
DETECTOR=yolo: ultralytics YOLO (weights from DETECTOR_WEIGHTS). ultralytics is imported lazily
  inside the function, never at module level, and only if the team installed
  backend/requirements-models.txt. If it is missing or fails, we fall back to no boxes.

The crop (`crop_to_box`) is shared with Stream B's evaluation: the app and the real-photo eval
must score the same crop, with the padding in CROP_PADDING (record it in docs/decisions.md).
"""
from __future__ import annotations

import logging
from functools import lru_cache

from PIL import Image

from backend.app.config import get_settings
from backend.app.schemas import Box

log = logging.getLogger(__name__)

# COCO classes that are never the product the user means.
_IGNORE_LABELS = {"person", "dining table", "bed", "couch", "chair", "toilet", "car", "bus", "truck"}
MIN_SCORE = 0.25


@lru_cache(maxsize=1)
def _load_yolo(weights: str):
    from ultralytics import YOLO  # heavy: only when DETECTOR=yolo

    return YOLO(weights)


def _detect_yolo(image: Image.Image) -> list[Box]:
    model = _load_yolo(get_settings().DETECTOR_WEIGHTS)
    result = model.predict(image, verbose=False)[0]
    names = result.names
    boxes: list[Box] = []
    for xyxyn, conf, cls in zip(result.boxes.xyxyn.tolist(), result.boxes.conf.tolist(),
                                result.boxes.cls.tolist()):
        label = names[int(cls)]
        if conf < MIN_SCORE or label in _IGNORE_LABELS:
            continue
        x1, y1, x2, y2 = (min(max(v, 0.0), 1.0) for v in xyxyn)
        if x2 - x1 <= 0 or y2 - y1 <= 0:
            continue
        boxes.append(Box(x=x1, y=y1, w=x2 - x1, h=y2 - y1, label=label, score=float(conf)))
    return boxes


def detect(image: Image.Image) -> list[Box]:
    """Detect products in `image`; boxes sorted by score, highest first. [] = use the fallback."""
    if get_settings().DETECTOR.lower() != "yolo":
        return []
    try:
        boxes = _detect_yolo(image)
    except Exception as e:  # noqa: BLE001 - detector trouble must never break search
        log.warning("detector failed, using whole-image fallback: %s", e)
        return []
    return sorted(boxes, key=lambda b: b.score, reverse=True)


def crop_to_box(image: Image.Image, box: Box | None, padding: float | None = None) -> Image.Image:
    """Crop `image` to the normalized `box`, padded by `padding` x box size on each side
    (clamped to the image). box=None returns the whole image."""
    if box is None:
        return image
    pad = get_settings().CROP_PADDING if padding is None else padding
    W, H = image.size
    px, py = box.w * pad, box.h * pad
    left = max(0.0, box.x - px) * W
    top = max(0.0, box.y - py) * H
    right = min(1.0, box.x + box.w + px) * W
    bottom = min(1.0, box.y + box.h + py) * H
    left, top = min(int(round(left)), W - 1), min(int(round(top)), H - 1)
    right = min(max(left + 1, int(round(right))), W)
    bottom = min(max(top + 1, int(round(bottom))), H)
    return image.crop((left, top, right, bottom))
