"""build_catalog.py

Owner: Stream A · Roadmap: Stage 2a / 2b
Purpose: Filter chosen categories to products with >=2 images and a title, sample ~5-10k products, download images (~384px, polite rate, resumable).

Inputs:  Amazon Reviews 2023 metadata for categories in docs/decisions.md
Outputs: ml/data/catalog.parquet (one row per image: parent_asin, image_id, title, category, path), ml/data/images/<parent_asin>/<image_id>.jpg
"""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from typing import Iterator
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageOps
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

REPO_ROOT = Path(__file__).resolve().parents[2]
METADATA_ROOT = (
    "https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023/"
    "resolve/main/raw/meta_categories"
)
DEFAULT_CATEGORIES = (
    "Home_and_Kitchen",
    "Cell_Phones_and_Accessories",
    "Sports_and_Outdoors",
    "Office_Products",
)
CATALOG_COLUMNS = ("parent_asin", "image_id", "title", "category", "path")
IMAGES_PER_PRODUCT = 2
IMAGE_EDGE = 384
REQUEST_TIMEOUT = (10, 30)
METADATA_ATTEMPTS = 4


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--categories", nargs="+", default=DEFAULT_CATEGORIES, help="Amazon category IDs")
    parser.add_argument("--max-products", type=int, default=10000, help="Total products across categories")
    parser.add_argument("--out", type=Path, default="ml/data/catalog.parquet", help="Output catalog")
    parser.add_argument("--images-dir", type=Path, default="ml/data/images", help="Image directory to reuse on reruns")
    args = parser.parse_args(argv)
    if args.max_products < 1:
        parser.error("--max-products must be positive")
    if any(not re.fullmatch(r"[A-Za-z0-9_]+", category) for category in args.categories):
        parser.error("Use Amazon category IDs such as Sports_and_Outdoors")
    args.categories = tuple(dict.fromkeys(args.categories))
    return args


def request_session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        respect_retry_after_header=True,
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    return session


def image_urls(product: dict) -> list[str]:
    """Take one Amazon media URL per photo and keep metadata order."""
    urls = {}
    for photo in product.get("images") or []:
        url = photo.get("large") or photo.get("hi_res")
        if not isinstance(url, str):
            continue
        parsed = urlsplit(url)
        hostname = parsed.hostname or ""
        if parsed.scheme == "https" and (
            hostname.endswith((".media-amazon.com", ".ssl-images-amazon.com"))
            or hostname == "images.amazon.com"
        ):
            urls.setdefault(parsed.path, url)
    return list(urls.values())


def materialize_image(url: str, path: Path) -> tuple[str, bool]:
    """Return the saved JPEG digest and whether an existing file was reused."""
    if path.is_file():
        try:
            with Image.open(path) as image:
                image.load()
                if image.format == "JPEG" and image.mode == "RGB" and max(image.size) <= IMAGE_EDGE:
                    return sha256(path.read_bytes()).hexdigest(), True
        except OSError:
            pass

    with request_session() as session:
        response = session.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError(f"Unexpected image response: HTTP {response.status_code}")

    with Image.open(BytesIO(response.content)) as image:
        resized = ImageOps.exif_transpose(image).convert("RGB")
        resized.thumbnail((IMAGE_EDGE, IMAGE_EDGE), Image.Resampling.LANCZOS)
        output = BytesIO()
        resized.save(output, format="JPEG", quality=90)
    data = output.getvalue()

    path.parent.mkdir(parents=True, exist_ok=True)
    # A reader can only see a completed JPEG, including after an interrupted run.
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)
    return sha256(data).hexdigest(), False


def metadata_lines(category: str) -> Iterator[bytes]:
    """Reopen an interrupted stream and skip lines already handed to the caller."""
    url = f"{METADATA_ROOT}/meta_{category}.jsonl"
    lines_read = 0
    with request_session() as session:
        for attempt in range(1, METADATA_ATTEMPTS + 1):
            try:
                with session.get(url, stream=True, timeout=REQUEST_TIMEOUT) as response:
                    response.raise_for_status()
                    lines = response.iter_lines(chunk_size=64 * 1024)
                    for line in islice(lines, lines_read, None):
                        lines_read += 1
                        yield line
                    return
            except (requests.exceptions.ChunkedEncodingError, requests.ConnectionError, requests.Timeout) as error:
                if attempt == METADATA_ATTEMPTS:
                    raise RuntimeError(
                        f"{category}: metadata stream failed after {attempt} attempts. "
                        "Rerun with the same --images-dir to reuse saved JPEGs."
                    ) from error
                delay = 2 ** (attempt - 1)
                print(
                    f"{category}: metadata connection interrupted after {lines_read} lines. "
                    f"Retrying in {delay}s ({attempt + 1}/{METADATA_ATTEMPTS}).",
                    flush=True,
                )
                sleep(delay)


def catalog_category(
    category: str,
    limit: int,
    images_dir: Path,
    included_products: set[str],
    executor: ThreadPoolExecutor,
) -> list[dict[str, str]]:
    rows = []
    downloaded = reused = failed = consecutive_failures = 0
    with closing(metadata_lines(category)) as lines:
        for line in lines:
            if not line:
                continue
            product = json.loads(line)
            parent_asin = product.get("parent_asin") or ""
            title = (product.get("title") or "").strip()
            if not title or not re.fullmatch(r"[A-Z0-9]+", parent_asin) or parent_asin in included_products:
                continue
            urls = image_urls(product)
            if len(urls) < IMAGES_PER_PRODUCT:
                continue

            product_rows = []
            digests = set()
            pending_urls = iter(urls)
            failures_before_product = failed
            while len(product_rows) < IMAGES_PER_PRODUCT:
                candidates = list(islice(pending_urls, IMAGES_PER_PRODUCT - len(product_rows)))
                if not candidates:
                    break
                jobs = []
                for url in candidates:
                    image_id = sha256(f"{parent_asin}/{urlsplit(url).path}".encode()).hexdigest()[:20]
                    path = images_dir / parent_asin / f"{image_id}.jpg"
                    jobs.append((image_id, path, executor.submit(materialize_image, url, path)))
                for image_id, path, future in jobs:
                    try:
                        digest, was_reused = future.result()
                    except (requests.RequestException, OSError, ValueError):
                        failed += 1
                        continue
                    reused += int(was_reused)
                    downloaded += int(not was_reused)
                    if digest in digests:
                        continue
                    digests.add(digest)
                    relative_path = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
                    product_rows.append(dict(zip(CATALOG_COLUMNS, (
                        parent_asin, image_id, title, category, relative_path.as_posix()
                    ))))

            if len(product_rows) != IMAGES_PER_PRODUCT:
                if not product_rows and failed > failures_before_product:
                    consecutive_failures += 1
                    if consecutive_failures == 20:
                        raise RuntimeError(f"Image downloads failed for 20 eligible {category} products in a row")
                continue
            consecutive_failures = 0
            included_products.add(parent_asin)
            rows.extend(product_rows)
            if len(rows) == limit * IMAGES_PER_PRODUCT:
                break

    print(
        f"{category}: {len(rows) // IMAGES_PER_PRODUCT}/{limit} products, "
        f"{downloaded} downloaded, {reused} reused, {failed} failed",
        flush=True,
    )
    return rows


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    import pandas as pd

    per_category, extra = divmod(args.max_products, len(args.categories))
    included_products = set()
    rows = []
    with ThreadPoolExecutor(max_workers=2) as executor:
        for index, category in enumerate(args.categories):
            limit = per_category + int(index < extra)
            if limit:
                rows.extend(
                    catalog_category(
                        category, limit, args.images_dir.resolve(), included_products, executor
                    )
                )
    if not rows:
        raise RuntimeError("No products with two downloadable, distinct images were found")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.out.parent, suffix=".parquet", delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        pd.DataFrame(rows, columns=CATALOG_COLUMNS).to_parquet(temp_path, index=False)
        temp_path.replace(args.out)
    finally:
        temp_path.unlink(missing_ok=True)
    print(f"Saved {len(rows)} images across {len(included_products)} products to {args.out}")


if __name__ == "__main__":
    main()
