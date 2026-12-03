"""collect_candidates.py

Owner: Stream B · Roadmap: Stage 6b (Stream B plan: 5a)
Purpose: run Google Lens once per photo, save the raw response, write its top 20 to candidates.csv and download every
candidate image.

The query is built with the app's own code (crop_to_box with CROP_PADDING, then to_jpeg), so uploading the same prepared
photo with the same box in the app sends the same bytes. Lens only, no Shopping: the pre-registered pool is Lens's top 20.

Quota: a photo is searched successfully at most once. Responses are saved before anything else, and interrupted runs
resume without repeating a search. `--max-new-searches` caps each run, and `--dry-run` shows what it would spend.
NOTE: SerpApi's image upload may count as an extra search, so check the dashboard after the first sitting.

Photos and candidate images aren't in git (the repo is public). Share them with `--zip`, and unzip at the repo root.

Run from the repo root: python labeling/collect_candidates.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.schemas import Box  # noqa: E402
from backend.app.services import cache, detect, images, serp  # noqa: E402
from labeling.prepare_queries import read_csv, write_csv  # noqa: E402

POOL_SIZE = 20  # pre-registered, so not read from MAX_LENS_CANDIDATES
LOG_FIELDS = ["photo_id", "collected_at", "box", "padding", "lens_cache_key", "cache_hit", "n_visual_matches", "n_rows",
              "n_images_ok", "n_images_failed"]


class CollectError(Exception):
    """The run can't start or continue."""


# --------------------------------------------------------------------------- query

def parse_box(text: str) -> Box | None:
    """`x;y;w;h` -> Box. Empty = the whole image."""
    if not text:
        return None
    x, y, w, h = (float(v) for v in text.split(";"))
    return Box(x=x, y=y, w=w, h=h, label="query", score=1.0)


def query_jpeg(photo: Path, box: Box | None) -> bytes:
    """The bytes the app sends to Lens for this photo and box (see pipeline.run_search)."""
    return images.to_jpeg(detect.crop_to_box(images.load_image(photo.read_bytes()), box))


# --------------------------------------------------------------------------- results

def parse_rows(photo_id: str, raw: dict) -> list[dict]:
    """The first POOL_SIZE visual matches in Lens order. Incomplete entries keep their position, with empty fields."""
    rows = []
    for pos, m in enumerate((raw.get("visual_matches") or [])[:POOL_SIZE]):
        price = m.get("price")
        row = {
            "photo_id": photo_id, "candidate_pos": pos, "title": m.get("title"), "link": m.get("link"),
            "source": m.get("source"), "price": price.get("extracted_value") if isinstance(price, dict) else None,
            "rating": m.get("rating"), "review_count": m.get("reviews"), "image_url": m.get("image"),
            "thumbnail_url": m.get("thumbnail"), "local_image_path": None, "image_kind": None,
        }
        rows.append({k: "" if v is None else v for k, v in row.items()})
    return rows


def image_file(labeling: Path, row: dict) -> Path:
    return labeling / "lens_cache" / "images" / row["photo_id"] / f"{row['candidate_pos']}.jpg"


def _download(labeling: Path, row: dict) -> None:
    """Full-size image, else the thumbnail. Sets local_image_path and image_kind.

    If neither works the row doesn't change: new rows stay empty, and a retry on a fresh clone can't erase an image that
    others have (candidates.csv is shared, the images aren't in git).
    """
    for kind in ("image", "thumbnail"):
        url = row[f"{kind}_url"]
        if not url:
            continue
        try:
            img = images.load_image(images.fetch_bytes(url))
        except Exception:  # noqa: BLE001 - like images.fetch_first_image: any failure means "try the next URL"
            continue
        dest = image_file(labeling, row)
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format="JPEG", quality=95)
        row["local_image_path"] = f"labeling/lens_cache/images/{row['photo_id']}/{row['candidate_pos']}.jpg"
        row["image_kind"] = kind
        return


def download_images(labeling: Path, rows: list[dict]) -> None:
    with ThreadPoolExecutor(max_workers=max(1, get_settings().IMAGE_FETCH_WORKERS)) as pool:
        list(pool.map(lambda row: _download(labeling, row), rows))


def save_rows(labeling: Path, photo_id: str, rows: list[dict]) -> None:
    """Replace the photo's rows in candidates.csv."""
    path = labeling / "candidates.csv"
    fields, existing = read_csv(path)
    merged = [r for r in existing if r["photo_id"] != photo_id] + rows
    write_csv(path, fields, sorted(merged, key=lambda r: (r["photo_id"], int(r["candidate_pos"]))))


def log_photo(labeling: Path, entry: dict) -> None:
    path = labeling / "lens_cache" / "collection_log.csv"
    rows = read_csv(path)[1] if path.is_file() else []
    write_csv(path, LOG_FIELDS, [*rows, entry])


# --------------------------------------------------------------------------- run

def select_photos(labeling: Path, args: argparse.Namespace) -> list[dict]:
    manifest = read_csv(labeling / "queries" / "manifest.csv")[1]
    unknown = set(args.photos or []) - {r["photo_id"] for r in manifest}
    if unknown:
        raise CollectError(f"not in manifest.csv: {', '.join(sorted(unknown))}")
    return [r for r in manifest
            if (not args.photos or r["photo_id"] in args.photos) and (not args.split or r["split"] == args.split)]


def find_pending(labeling: Path, photos: list[dict], allow_whole_image: bool) -> list[dict]:
    """Photos that still need candidates, with their query. Prints why a photo can't be collected yet."""
    have_rows = {r["photo_id"] for r in read_csv(labeling / "candidates.csv")[1]}
    pending = []
    for row in photos:
        pid = row["photo_id"]
        saved = labeling / "lens_cache" / f"{pid}.json"
        if saved.is_file() and (pid in have_rows or not parse_rows(pid, json.loads(saved.read_text("utf-8")))):
            continue  # done
        photo = labeling / "queries" / row["filename"]
        problem = None
        if not row["split"]:
            problem = "it has no split (run make_split.py --extend)"
        elif not row["query_box"] and not allow_whole_image:
            problem = "it has no query_box (draw it first, or pass --allow-whole-image)"
        elif not photo.is_file():
            problem = f"{photo} is missing (photos aren't in git: unzip the shared file)"
        else:
            try:
                box = parse_box(row["query_box"])
            except ValueError:
                problem = f"bad query_box {row['query_box']!r}"
        if problem:
            print(f"WARNING: skipped {pid}: {problem}", file=sys.stderr)
            continue
        jpeg = query_jpeg(photo, box)
        key = cache.cache_key(jpeg, serp.ENGINE_LENS, None)  # the key serp.lens_search uses
        pending.append({"photo_id": pid, "box": row["query_box"], "jpeg": jpeg, "key": key, "saved": saved,
                        "free": saved.is_file() or cache.load(key) is not None})
    return pending


def collect(args: argparse.Namespace) -> int:
    labeling = Path(args.labeling_dir)
    if args.zip:
        return write_zip(labeling, Path(args.zip))
    if not (labeling / "queries" / "split_lock.json").is_file():
        raise CollectError("lock the split first: python labeling/make_split.py")
    settings = get_settings()
    if settings.DEMO_CACHED:
        raise CollectError("DEMO_CACHED is on, so every search or image that isn't cached would fail: turn it off")
    photos = select_photos(labeling, args)
    if args.images_only:
        return retry_images(labeling, {r["photo_id"] for r in photos}, args.dry_run)

    pending = find_pending(labeling, photos, args.allow_whole_image)
    if args.dry_run:
        for p in pending:
            print(f"{p['photo_id']}  box={p['box'] or 'whole image'}  cache {'hit' if p['free'] else 'miss'}")
        print(f"dry run: {len(pending)} photos to collect, {sum(not p['free'] for p in pending)} new searches")
        return 0

    searches, done, stopped, exit_code = 0, 0, "", 0
    for p in pending:
        entry = {"photo_id": p["photo_id"], "box": p["box"], "padding": settings.CROP_PADDING,
                 "lens_cache_key": p["key"], "cache_hit": str(p["free"]).lower(), "n_visual_matches": 0, "n_rows": 0,
                 "n_images_ok": 0, "n_images_failed": 0}
        if p["saved"].is_file():
            raw = json.loads(p["saved"].read_text("utf-8"))
        else:
            if not p["free"]:
                if searches >= args.max_new_searches:
                    stopped = f" (stopped at --max-new-searches {args.max_new_searches})"
                    break
                searches += 1  # counted even if the call fails: it may have been billed
            try:
                raw = serp.lens_search(image_bytes=p["jpeg"], meta={})
            except (serp.QuotaExhausted, serp.MissingKey) as exc:
                stopped, exit_code = f" (stopped: {type(exc).__name__}: {exc})", 1
                break
            except serp.SerpError as exc:
                print(f"WARNING: {p['photo_id']} failed, it is retried next run: {exc}", file=sys.stderr)
                log_photo(labeling, {**entry, "collected_at": _now()})
                continue
            if settings.SERPAPI_KEY and settings.SERPAPI_KEY in json.dumps(raw):
                raise CollectError(f"{p['photo_id']}: the response contains the API key, so it was not saved here")
            cache.save(p["photo_id"], raw, cache_dir=labeling / "lens_cache")
        rows = parse_rows(p["photo_id"], raw)
        download_images(labeling, rows)
        save_rows(labeling, p["photo_id"], rows)
        ok = sum(bool(r["local_image_path"]) for r in rows)
        log_photo(labeling, {**entry, "collected_at": _now(), "n_visual_matches": len(raw.get("visual_matches") or []),
                             "n_rows": len(rows), "n_images_ok": ok, "n_images_failed": len(rows) - ok})
        done += 1
        print(f"{p['photo_id']}: {len(rows)} candidates, {ok} images")
    print(f"collected {done} photos with {searches} new searches, {len(pending) - done} remaining{stopped}")
    return exit_code


def retry_images(labeling: Path, photo_ids: set[str], dry_run: bool) -> int:
    """Download candidate images that failed, or that are missing on this machine. No Lens calls."""
    path = labeling / "candidates.csv"
    fields, rows = read_csv(path)
    todo = [r for r in rows if r["photo_id"] in photo_ids and not image_file(labeling, r).is_file()]
    if dry_run:
        print(f"dry run: {len(todo)} images to download")
        return 0
    download_images(labeling, todo)
    write_csv(path, fields, rows)
    print(f"downloaded {sum(image_file(labeling, r).is_file() for r in todo)} of {len(todo)} missing images")
    return 0


def write_zip(labeling: Path, out: Path) -> int:
    """Photos + candidate images, with paths relative to the repo root."""
    files = [p for folder in ("queries/images", "lens_cache/images") for p in sorted((labeling / folder).rglob("*.jpg"))]
    if not files:
        raise CollectError("there are no images to zip")
    with zipfile.ZipFile(out, "w") as z:  # JPEGs don't compress further
        for p in files:
            z.write(p, f"labeling/{p.relative_to(labeling).as_posix()}")
    print(f"wrote {len(files)} images to {out} (unzip at the repo root)")
    return 0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lens candidates for the real photos (one search per photo).")
    parser.add_argument("--labeling-dir", default="labeling", help="(default: %(default)s)")
    parser.add_argument("--photos", nargs="+", metavar="PHOTO_ID", help="Only these photos")
    parser.add_argument("--split", choices=["calibration", "test"], help="Only this split")
    parser.add_argument("--max-new-searches", type=int, default=20, help="Search cap for this run (default: %(default)s)")
    parser.add_argument("--allow-whole-image", action="store_true", help="Search photos without a query_box uncropped")
    parser.add_argument("--images-only", action="store_true", help="Only download missing images; no Lens calls")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be searched; no calls, no writes")
    parser.add_argument("--zip", metavar="PATH", help="Write all photos and candidate images to a zip, then exit")
    try:
        return collect(parser.parse_args(argv))
    except CollectError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
