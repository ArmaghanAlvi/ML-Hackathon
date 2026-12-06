"""spike_serp.py

Owner: Stream C · Roadmap: Stage 1a (feasibility test)
Purpose: SerpApi test. Run Google Lens on images (URL flow and/or upload flow), then Google
Shopping on the top match title. Records latency, rating/review/price coverage, result counts and
searches per user query; raw JSON is saved to the cache (C4) through serp.py, so re-running the
same images costs nothing.

Usage (from the repo root, with SERPAPI_KEY in .env or the environment):
    python backend/scripts/spike_serp.py --image-url https://... --image-url https://...
    python backend/scripts/spike_serp.py --image-file photos/bottle.jpg --image-file photos/mug.jpg
    python backend/scripts/spike_serp.py --image-file photos/bottle.jpg --query "yellow version"
Add --out backend/scripts/spike_results.json to save the summary.

Uses real quota: run by hand only, never in tests. About 2 searches per image (Lens + Shopping).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SerpApi feasibility spike (Stage 1a)")
    parser.add_argument("--image-url", action="append", default=[], help="Image URL for Google Lens (repeatable)")
    parser.add_argument("--image-file", action="append", default=[], help="Local image for the upload flow (repeatable)")
    parser.add_argument("--query", help="Text refinement appended to the Shopping query (e.g. 'yellow version')")
    parser.add_argument("--no-shopping", action="store_true", help="Only run Lens")
    parser.add_argument("--out", help="Write the summary JSON here")
    return parser.parse_args(argv)


def _coverage(items: list[dict], *fields: str) -> dict[str, str]:
    n = len(items)
    out = {}
    for f in fields:
        have = sum(1 for it in items if it.get(f) not in (None, "", {}))
        out[f] = f"{have}/{n}"
    return out


def _condition_coverage(items: list[dict], field: str) -> dict[str, str]:
    """How often a structured condition field is present, and how often condition.py fills it
    (field or title keywords). Answers the 1a question "how often is condition data present?"."""
    from backend.app.services.condition import infer_condition

    n = len(items)
    structured = sum(1 for it in items if it.get(field))
    inferred = [infer_condition(it.get(field), it.get("title")) for it in items]
    counts = {c: inferred.count(c) for c in ("new", "used", "refurbished")}
    return {"structured_field": f"{structured}/{n}", "filled": f"{sum(counts.values())}/{n}",
            **{k: v for k, v in counts.items() if v}}


def run_one(label: str, *, image_url: str | None, image_bytes: bytes | None,
            refinement: str | None, shopping: bool) -> dict:
    from backend.app.services import pipeline, serp

    row: dict = {"image": label}
    meta: dict = {}
    t0 = time.perf_counter()
    lens = serp.lens_search(image_url=image_url, image_bytes=image_bytes, meta=meta)
    row["lens_ms"] = round((time.perf_counter() - t0) * 1000)
    row["lens_cached"] = meta.get("cached")
    vm = lens.get("visual_matches") or []
    row["lens_results"] = len(vm)
    row["lens_coverage"] = _coverage(vm, "price", "rating", "reviews", "image", "thumbnail")
    row["lens_condition"] = _condition_coverage(vm, "condition")
    row["lens_top_titles"] = [m.get("title") for m in vm[:3]]
    row["searches_used"] = 0 if meta.get("cached") else 1

    q = pipeline.shopping_query(lens, refinement)  # exactly the query the app sends
    if shopping and q:
        meta = {}
        t0 = time.perf_counter()
        shop = serp.shopping_search(q, meta=meta)
        row["shopping_ms"] = round((time.perf_counter() - t0) * 1000)
        row["shopping_cached"] = meta.get("cached")
        sr = shop.get("shopping_results") or []
        row["shopping_query"] = q
        row["shopping_results"] = len(sr)
        row["shopping_coverage"] = _coverage(sr, "extracted_price", "rating", "reviews", "thumbnail")
        row["shopping_condition"] = _condition_coverage(sr, "second_hand_condition")
        row["searches_used"] += 0 if meta.get("cached") else 1
    return row


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    from backend.app.config import get_settings

    if not get_settings().SERPAPI_KEY:
        raise SystemExit("SERPAPI_KEY is not set (copy .env.example to .env and fill it in)")
    if not args.image_url and not args.image_file:
        raise SystemExit("give at least one --image-url or --image-file")

    rows = []
    for url in args.image_url:
        rows.append(run_one(url, image_url=url, image_bytes=None,
                            refinement=args.query, shopping=not args.no_shopping))
    for path in args.image_file:
        rows.append(run_one(path, image_url=None, image_bytes=Path(path).read_bytes(),
                            refinement=args.query, shopping=not args.no_shopping))

    for r in rows:
        print(json.dumps(r, indent=2))
    live = [r for r in rows if not r.get("lens_cached")]
    if live:
        avg = sum(r["lens_ms"] + r.get("shopping_ms", 0) for r in live) / len(live)
        print(f"\nAverage live latency (Lens + Shopping): {avg:.0f} ms over {len(live)} images")
    print(f"Searches used this run: {sum(r['searches_used'] for r in rows)}")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, indent=2))
        print(f"Saved summary to {args.out}")


if __name__ == "__main__":
    main()
