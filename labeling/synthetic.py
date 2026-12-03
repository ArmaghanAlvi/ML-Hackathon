"""synthetic.py

Owner: Stream B · Roadmap: Stage 6c (Stream B plan: 6a)
Purpose: build a complete fake labeling workspace, to try the labeling tool and test the evaluation without real photos.

It runs the real scripts (prepare_queries, make_split, collect_candidates) on generated pictures, with a fake Lens and
fake downloads, so the files have exactly the real formats. Nothing touches the network or the app's cache.

Each object is a shape with a brand name on it. A candidate is identical (same shape and brand, any color), similar
(same shape, other brand) or none (other shape). The true labels go to <out>/synthetic_truth.csv, which the labeling
tool never reads. In every other photo, the last candidate has no image.

`--for-eval` is for testing eval_live.py: it also fills labels.csv with the true labels, and only identical candidates get
the color of the photo, so that even a color histogram can rank them. Those results say nothing about real accuracy.

Run: python labeling/synthetic.py --out /tmp/snapshop_demo
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import random
import sys
import tempfile
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.services import images, serp  # noqa: E402
from labeling import collect_candidates, make_split, prepare_queries  # noqa: E402
from labeling.prepare_queries import CATEGORIES, CONDITIONS, read_csv, write_csv  # noqa: E402

SHAPES = {"plate": "circle", "case": "square", "tent": "triangle", "kite": "diamond"}  # product -> shape
BRANDS = ("NOVA", "ORBIT", "PEAK", "LUMA", "TIDE", "EMBER", "FERN", "QUILL", "RIDGE", "SOLO", "VISTA", "ZEST")
COLORS = {"red": "#d33a2c", "blue": "#2c5fd3", "green": "#2f9e57", "orange": "#e08a1e", "purple": "#7b3fb5"}
DEMO_OBJECTS = 2
MIN_OBJECTS = DEMO_OBJECTS + make_split.MIN_CALIBRATION


class SyntheticError(Exception):
    """The workspace can't be created."""


def draw_product(img: Image.Image, product: str, brand: str, color: str, cx: int, cy: int, r: int) -> None:
    d = ImageDraw.Draw(img)
    box = (cx - r, cy - r, cx + r, cy + r)
    shape, fill = SHAPES[product], COLORS[color]
    if shape == "circle":
        d.ellipse(box, fill=fill)
    elif shape == "square":
        d.rectangle(box, fill=fill)
    elif shape == "triangle":
        d.polygon([(cx, cy - r), (cx + r, cy + r), (cx - r, cy + r)], fill=fill)
    else:
        d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=fill)
    d.text((cx, cy + r // 5), brand, fill="white", anchor="mm", font=ImageFont.load_default(size=max(10, r // 3)))


def make_candidate(rng: random.Random, label: str, product: str, brand: str, photo_color: str | None) -> tuple[str, bytes]:
    """(title, image bytes). With a `photo_color`, identical candidates have that color and the others don't."""
    if label != "identical":
        brand = rng.choice([b for b in BRANDS if b != brand])
    if label == "none":
        product = rng.choice([p for p in SHAPES if p != product])
    colors = [c for c in COLORS if photo_color is None or (c == photo_color) == (label == "identical")]
    color = rng.choice(colors)
    img = Image.new("RGB", (320, 320), "white")
    draw_product(img, product, brand, color, 160 + rng.randint(-25, 25), 160 + rng.randint(-25, 25), rng.randint(80, 125))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return f"{brand.title()} {product}, {color}", buf.getvalue()


def build(out: Path, n_objects: int, photos_per_object: int, n_candidates: int, seed: int, for_eval: bool = False) -> None:
    labeling = out / "labeling"
    real = (ROOT / "labeling").resolve()
    if labeling.resolve() == real or real in labeling.resolve().parents:
        raise SyntheticError("refusing to write into the real labeling/ folder")
    if labeling.exists():
        raise SyntheticError(f"{labeling} already exists: delete it first, or use another --out")
    if n_objects < MIN_OBJECTS:
        raise SyntheticError(f"--objects must be at least {MIN_OBJECTS} (the split needs {make_split.MIN_CALIBRATION} "
                             f"besides the {DEMO_OBJECTS} demo objects)")
    if not 1 <= n_candidates <= collect_candidates.POOL_SIZE or not 1 <= photos_per_object <= len(CONDITIONS):
        raise SyntheticError(f"--candidates must be 1-{collect_candidates.POOL_SIZE} and --photos-per-object "
                             f"1-{len(CONDITIONS)}")

    rng = random.Random(seed)
    queries = labeling / "queries"
    (labeling / "lens_cache").mkdir(parents=True)
    (labeling / "sessions").mkdir()
    queries.mkdir()
    for name in ("candidates.csv", "labels.csv", "queries/manifest.csv", "queries/photo_meta.csv", "queries/shot_list.csv"):
        write_csv(labeling / name, read_csv(ROOT / "labeling" / name)[0], [])  # real headers, no rows

    # Raw photos.
    objects, boxes, shots = {}, {}, []
    for i in range(n_objects):
        product, brand = list(SHAPES)[i % len(SHAPES)], BRANDS[i % len(BRANDS)]
        object_id = f"{brand.lower()}_{product}_{i + 1:02d}"
        shots.append({"object_id": object_id, "description": f"{brand.title()} {product}",
                      "category": CATEGORIES[i % len(CATEGORIES)], "is_demo_object": str(i < DEMO_OBJECTS).lower(),
                      "conditions": ";".join(CONDITIONS[:photos_per_object]), "owner": "B", "status": "done"})
        (queries / "raw" / object_id).mkdir(parents=True)
        color = rng.choice(list(COLORS))
        objects[object_id] = (product, brand, color)
        names = sorted(f"{condition}_1.png" for condition in CONDITIONS[:photos_per_object])
        for n, name in enumerate(names, start=1):  # prepare_queries numbers the photos in this order
            img = Image.new("RGB", (1200, 900), rng.choice(("#d8cfc0", "#9fb0b8", "#6b6258")))
            cx, cy, r = rng.randint(350, 850), rng.randint(320, 580), rng.randint(150, 280)
            draw_product(img, product, brand, color, cx, cy, r)
            img.save(queries / "raw" / object_id / name)
            boxes[f"{object_id}_{n:02d}"] = ";".join(
                f"{v:.4f}" for v in ((cx - r) / 1200, (cy - r) / 900, 2 * r / 1200, 2 * r / 900))
    write_csv(queries / "shot_list.csv", read_csv(queries / "shot_list.csv")[0], shots)

    # Fake Lens answers, one per photo.
    answers: dict[str, dict] = {}
    downloads: dict[str, bytes] = {}
    truth = []
    for k, photo_id in enumerate(sorted(boxes)):
        product, brand, color = objects[photo_id.rsplit("_", 1)[0]]
        matches = []
        for pos in range(n_candidates):
            label = rng.choices(("identical", "similar", "none"), weights=(3, 4, 5))[0]
            title, png = make_candidate(rng, label, product, brand, color if for_eval else None)
            url = f"https://synthetic.example/{photo_id}/{pos}.png"
            if not (k % 2 and pos == n_candidates - 1):
                downloads[url] = png
            matches.append({"position": pos + 1, "title": title, "link": f"https://synthetic.example/{photo_id}/{pos}",
                            "source": rng.choice(("Shop One", "Shop Two", "Some Blog")), "image": url, "thumbnail": url,
                            "price": {"extracted_value": round(rng.uniform(5, 80), 2), "currency": "$"},
                            "rating": round(rng.uniform(3, 5), 1), "reviews": rng.randint(1, 900)})
            truth.append({"photo_id": photo_id, "candidate_pos": pos, "true_label": label})
        answers[photo_id] = {"visual_matches": matches}

    def check(code: int, step: str) -> None:
        if code:
            raise SyntheticError(f"{step} failed")

    # The real scripts, offline. Settings point to a throwaway cache.
    with tempfile.TemporaryDirectory() as cache_dir, contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(
            os.environ, {"CACHE_DIR": cache_dir, "SERPAPI_KEY": "", "DEMO_CACHED": "false"}):
        get_settings.cache_clear()
        try:
            check(prepare_queries.main(["--queries-dir", str(queries)]), "prepare_queries")
            fields, manifest = read_csv(queries / "manifest.csv")
            for row in manifest:
                row["query_box"] = boxes[row["photo_id"]]
            write_csv(queries / "manifest.csv", fields, manifest)
            check(make_split.main(["--labeling-dir", str(labeling)]), "make_split")
            for photo_id, answer in answers.items():
                with mock.patch.object(serp, "lens_search", return_value=answer), \
                        mock.patch.object(images, "_download", downloads.__getitem__):
                    check(collect_candidates.main(["--labeling-dir", str(labeling), "--photos", photo_id]), "collect")
        finally:
            get_settings.cache_clear()
    write_csv(out / "synthetic_truth.csv", ["photo_id", "candidate_pos", "true_label"], truth)
    if for_eval:
        true_label = {(t["photo_id"], str(t["candidate_pos"])): t["true_label"] for t in truth}
        write_csv(labeling / "labels.csv", read_csv(labeling / "labels.csv")[0], [{
            "photo_id": r["photo_id"], "candidate_pos": r["candidate_pos"], "candidate_link": r["link"],
            "candidate_image": r["local_image_path"], "label": true_label[r["photo_id"], r["candidate_pos"]],
            "labeler": "synthetic",
        } for r in read_csv(labeling / "candidates.csv")[1] if r["local_image_path"]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a fake labeling workspace.")
    parser.add_argument("--out", required=True, help="Folder to create it in (writes <out>/labeling)")
    parser.add_argument("--objects", type=int, default=8, help="(default: %(default)s)")
    parser.add_argument("--photos-per-object", type=int, default=2, help="(default: %(default)s)")
    parser.add_argument("--candidates", type=int, default=20, help="Per photo (default: %(default)s)")
    parser.add_argument("--seed", type=int, default=0, help="(default: %(default)s)")
    parser.add_argument("--for-eval", action="store_true", help="Fill in labels.csv and make colors informative")
    args = parser.parse_args(argv)
    try:
        build(Path(args.out), args.objects, args.photos_per_object, args.candidates, args.seed, args.for_eval)
    except SyntheticError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"created {Path(args.out) / 'labeling'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
