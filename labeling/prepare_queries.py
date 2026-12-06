"""prepare_queries.py

Owner: Stream B · Roadmap: Stage 6a (Stream B plan: 2b)
Purpose: turn raw phone photos into upright, metadata-free JPEGs plus manifest rows.

Put photos in labeling/queries/raw/<object_id>/<condition>_<anything>.<jpg|jpeg|png|heic|heif> (gitignored) and list
every object in labeling/queries/shot_list.csv. Each new photo becomes labeling/queries/images/<photo_id>.jpg (also
gitignored: the repo is public, so photos are shared with `collect_candidates.py --zip`), a row in manifest.csv and a
row in photo_meta.csv. Re-runs only add new photos (recognized by the SHA-256 of the raw file); IDs never change.

The long side is at most 2048 px: the app crops from the full-size upload, and the crop sent to Lens is at most
1024 px, so a smaller photo would give Lens a blurrier crop than the app does.

Run: python labeling/prepare_queries.py [--dry-run]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

CATEGORIES = ("Home_and_Kitchen", "Cell_Phones_and_Accessories", "Sports_and_Outdoors", "Office_Products")
CONDITIONS = ("clean", "cluttered", "low_light", "angle", "occluded", "in_hand")
HEIC_SUFFIXES = (".heic", ".heif")
SUFFIXES = (".jpg", ".jpeg", ".png", *HEIC_SUFFIXES)
MAX_SIDE = 2048
JPEG_QUALITY = 90


class PrepareError(Exception):
    """Something the human has to fix first."""


# --------------------------------------------------------------------------- CSV helpers (also used by the other scripts)

def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """(header, rows)."""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    """Atomic rewrite (temp file, then replace)."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


# --------------------------------------------------------------------------- image

def clean_image(raw: bytes) -> Image.Image:
    """Upright RGB image, long side <= MAX_SIDE, rebuilt from pixels only so no metadata can carry over."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)  # never enlarges
    return Image.frombytes(img.mode, img.size, img.tobytes())


def metadata_problems(jpeg: bytes) -> list[str]:
    """Any metadata left in a JPEG file. Empty list = clean.

    Only the header is searched for byte patterns: compressed pixels contain `GPS` by chance in about 2% of photos.
    """
    img = Image.open(io.BytesIO(jpeg))
    problems = [key for key in ("exif", "xmp", "icc_profile") if key in img.info]
    if img.getexif():
        problems.append("getexif() is not empty")
    pos = 2
    while jpeg[pos + 1] != 0xDA:  # start of the pixel data
        marker = jpeg[pos + 1]
        if 0xE1 <= marker <= 0xEF or marker == 0xFE:  # every metadata segment except JFIF (E0), and comments
            problems.append(f"metadata segment FF{marker:02X}")
        pos += 2 + int.from_bytes(jpeg[pos + 2:pos + 4], "big")
    return problems + [str(p) for p in (b"Exif", b"GPS", b"http://ns.adobe.com/xap") if p in jpeg[:pos]]


def save_clean(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="JPEG", quality=JPEG_QUALITY)
    problems = metadata_problems(path.read_bytes())
    if problems:
        path.unlink()
        raise PrepareError(f"{path.name}: metadata survived, so the file was deleted: {problems}")


# --------------------------------------------------------------------------- main

def load_shot_list(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        raise PrepareError(f"{path} not found")
    objects: dict[str, dict[str, str]] = {}
    problems = []
    for row in read_csv(path)[1]:
        oid = row["object_id"]
        row["is_demo_object"] = (row["is_demo_object"] or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_]+", oid):
            problems.append(f"{oid!r}: object_id may only contain a-z, 0-9 and _")
        if oid in objects:
            problems.append(f"{oid}: listed twice")
        if row["category"] not in CATEGORIES:
            problems.append(f"{oid}: unknown category {row['category']!r}")
        if row["is_demo_object"] not in ("true", "false"):
            problems.append(f"{oid}: is_demo_object must be true or false")
        objects[oid] = row
    if problems:
        raise PrepareError(f"{path}: " + "; ".join(problems))
    return objects


def condition_of(path: Path) -> str | None:
    stem = path.stem.lower()
    return next((c for c in CONDITIONS if stem == c or stem.startswith(c + "_")), None)


def find_new_photos(raw_dir: Path, objects: dict, known: set[str]) -> tuple[list[tuple], list[str]]:
    """([(object_id, condition, path, sha256)], [reason per skipped file])."""
    new, skipped = [], []
    for path in sorted(p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith(".")):
        rel = path.relative_to(raw_dir)
        condition = condition_of(path)
        if len(rel.parts) != 2 or rel.parts[0] not in objects:
            skipped.append(f"{rel}: the folder is not an object_id in shot_list.csv")
        elif path.suffix.lower() not in SUFFIXES:
            skipped.append(f"{rel}: not a {'/'.join(s[1:] for s in SUFFIXES)} file")
        elif condition is None:
            skipped.append(f"{rel}: the name must start with one of {', '.join(CONDITIONS)}")
        else:
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if sha not in known:
                known.add(sha)
                new.append((rel.parts[0], condition, path, sha))
    return new, skipped


def prepare(args: argparse.Namespace) -> None:
    queries = Path(args.queries_dir)
    raw_dir = Path(args.raw_dir or queries / "raw")
    objects = load_shot_list(Path(args.shot_list or queries / "shot_list.csv"))
    if not raw_dir.is_dir():
        raise PrepareError(f"{raw_dir} not found")
    manifest_fields, manifest = read_csv(queries / "manifest.csv")
    meta_fields, meta = read_csv(queries / "photo_meta.csv")
    if {r["photo_id"] for r in manifest} != {r["photo_id"] for r in meta}:
        raise PrepareError("manifest.csv and photo_meta.csv list different photos: fix that first (to drop a photo, "
                           "delete its raw file, its prepared image and both rows)")

    new, skipped = find_new_photos(raw_dir, objects, {r["source_sha256"] for r in meta})
    for reason in skipped:
        print(f"WARNING: skipped {reason}", file=sys.stderr)
    if args.dry_run:
        for object_id, condition, path, _ in new:
            print(f"would add {object_id} ({condition}): {path.name}")
        print(f"dry run: {len(new)} to add, {len(skipped)} skipped, nothing written")
        return

    if any(path.suffix.lower() in HEIC_SUFFIXES for _, _, path, _ in new):
        try:
            import pillow_heif
        except ImportError as exc:
            raise PrepareError("HEIC photos need pillow-heif: pip install pillow-heif") from exc
        pillow_heif.register_heif_opener()

    added = 0
    for object_id, condition, path, sha in new:
        try:
            img = clean_image(path.read_bytes())
        except OSError as exc:
            skipped.append(path.name)
            print(f"WARNING: skipped {object_id}/{path.name}: can't read the image ({exc})", file=sys.stderr)
            continue
        used = [int(r["photo_id"].rsplit("_", 1)[1]) for r in manifest if r["object_id"] == object_id]
        photo_id = f"{object_id}_{max(used, default=0) + 1:02d}"
        save_clean(img, queries / "images" / f"{photo_id}.jpg")
        shot = objects[object_id]
        manifest.append({
            "photo_id": photo_id, "object_id": object_id, "filename": f"images/{photo_id}.jpg",
            "description": shot["description"], "category": shot["category"], "split": "", "query_box": "",
            "is_demo_object": shot["is_demo_object"],
        })
        meta.append({"photo_id": photo_id, "condition": condition, "source_sha256": sha,
                     "width": img.width, "height": img.height})
        # After every photo, so a crash loses nothing.
        write_csv(queries / "manifest.csv", manifest_fields, manifest)
        write_csv(queries / "photo_meta.csv", meta_fields, meta)
        added += 1
        print(f"{photo_id}: {condition}, {img.width}x{img.height}, no metadata")
    print(f"added {added}, skipped {len(skipped)}, {len(manifest)} photos in the manifest")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Raw phone photos -> upright, metadata-free JPEGs + manifest rows.")
    parser.add_argument("--queries-dir", default="labeling/queries", help="(default: %(default)s)")
    parser.add_argument("--raw-dir", help="Raw photos (default: <queries-dir>/raw)")
    parser.add_argument("--shot-list", help="Object list (default: <queries-dir>/shot_list.csv)")
    parser.add_argument("--dry-run", action="store_true", help="List what would be added or skipped; write nothing")
    try:
        prepare(parser.parse_args(argv))
    except PrepareError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
