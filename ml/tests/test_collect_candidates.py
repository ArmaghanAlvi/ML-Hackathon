"""Stream B: offline tests for `labeling/collect_candidates.py` (TICKET-B13). Lens and downloads are faked."""
from __future__ import annotations

import io
import json
import shutil
import socket
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from backend.app.config import get_settings
from backend.app.schemas import Box
from backend.app.services import cache, detect, images, serp
from labeling import collect_candidates as cc
from labeling.prepare_queries import read_csv, write_csv

MANIFEST = ["photo_id", "object_id", "filename", "description", "category", "split", "query_box", "is_demo_object"]
CANDIDATES = ("photo_id,candidate_pos,title,link,source,price,rating,review_count,image_url,thumbnail_url,"
              "local_image_path,image_kind\n")
BOX = "0.2;0.1;0.5;0.6"


def lens_json(n: int = 25) -> dict:
    matches = [{"position": i + 1, "title": f"Item {i}", "link": f"https://shop.example.com/{i}", "source": "Shop",
                "price": {"value": "$10*", "extracted_value": 10.5, "currency": "$"}, "rating": 4.5, "reviews": 12,
                "image": f"https://img.example.com/full/{i}", "thumbnail": f"https://img.example.com/thumb/{i}"}
               for i in range(n)]
    if n > 3:
        matches[1] = {"position": 2, "title": "Only a title"}
        matches[2]["image"] = "https://img.example.com/broken/2"
        matches[3].update(image="https://img.example.com/broken/3", thumbnail="https://img.example.com/broken/3t")
    return {"visual_matches": matches}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Settings come from the environment (so .env is ignored), and any real connection fails the test."""
    def blocked(*args, **kwargs):
        raise AssertionError("tests must never call the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    for name, value in (("CACHE_DIR", str(tmp_path / "cache")), ("SERPAPI_KEY", ""), ("DEMO_CACHED", "false"),
                        ("CROP_PADDING", "0.05")):
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeLens:
    """Stands in for serp.lens_search, and fills C's cache like the real one."""

    def __init__(self):
        self.sent: list[bytes] = []
        self.fail: dict[int, Exception] = {}  # call number (0-based) -> error
        self.response = lens_json()

    def __call__(self, image_url=None, image_bytes=None, *, meta=None):
        key = cache.cache_key(image_bytes, serp.ENGINE_LENS, None)
        if (hit := cache.load(key)) is not None:
            return hit
        self.sent.append(image_bytes)
        if error := self.fail.get(len(self.sent) - 1):
            raise error
        cache.save(key, self.response)
        return self.response


@pytest.fixture
def lens(monkeypatch) -> FakeLens:
    fake = FakeLens()
    monkeypatch.setattr(serp, "lens_search", fake)
    return fake


@pytest.fixture
def downloads(monkeypatch) -> list[str]:
    urls: list[str] = []

    def fake(url: str) -> bytes:
        urls.append(url)
        if "broken" in url:
            raise OSError("404")
        buf = io.BytesIO()
        Image.new("RGB", (50, 40), "blue").save(buf, format="PNG")
        return buf.getvalue()

    monkeypatch.setattr(images, "_download", fake)
    return urls


@pytest.fixture
def labeling(tmp_path) -> Path:
    """Three photos (a and b in test, c in calibration), all with a box."""
    lab = tmp_path / "labeling"
    (lab / "queries" / "images").mkdir(parents=True)
    (lab / "lens_cache").mkdir()
    (lab / "candidates.csv").write_text(CANDIDATES)
    (lab / "queries" / "split_lock.json").write_text("{}")
    rows = []
    for i, pid in enumerate(("a_01", "b_01", "c_01")):
        img = Image.effect_noise((600, 400), 60 + i).convert("RGB")
        img.save(lab / "queries" / "images" / f"{pid}.jpg", quality=90)
        rows.append({"photo_id": pid, "object_id": pid[0], "filename": f"images/{pid}.jpg", "description": "d",
                     "category": "Office_Products", "split": "calibration" if pid == "c_01" else "test",
                     "query_box": BOX, "is_demo_object": "false"})
    write_csv(lab / "queries" / "manifest.csv", MANIFEST, rows)
    return lab


def run(labeling: Path, *flags: str) -> int:
    return cc.main(["--labeling-dir", str(labeling), *flags])


def rows(labeling: Path, photo_id: str | None = None) -> list[dict]:
    return [r for r in read_csv(labeling / "candidates.csv")[1] if photo_id in (None, r["photo_id"])]


def set_manifest(labeling: Path, photo_id: str, **values) -> None:
    path = labeling / "queries" / "manifest.csv"
    fields, manifest = read_csv(path)
    for row in manifest:
        if row["photo_id"] == photo_id:
            row.update(values)
    write_csv(path, fields, manifest)


def snapshot(folder: Path) -> dict:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_sends_the_same_bytes_as_the_app(labeling, lens, downloads):
    assert run(labeling, "--photos", "a_01") == 0
    img = images.load_image((labeling / "queries" / "images" / "a_01.jpg").read_bytes())
    box = Box(x=0.2, y=0.1, w=0.5, h=0.6, label="x", score=1)
    assert lens.sent == [images.to_jpeg(detect.crop_to_box(img, box))]
    assert Image.open(io.BytesIO(lens.sent[0])).size == (330, 264)  # 300x240 plus 5% padding per side


def test_rows_mapping_and_image_fallback(labeling, lens, downloads):
    run(labeling, "--photos", "a_01")
    got = rows(labeling)
    assert [int(r["candidate_pos"]) for r in got] == list(range(20))
    assert got[0] == {
        "photo_id": "a_01", "candidate_pos": "0", "title": "Item 0", "link": "https://shop.example.com/0",
        "source": "Shop", "price": "10.5", "rating": "4.5", "review_count": "12",
        "image_url": "https://img.example.com/full/0", "thumbnail_url": "https://img.example.com/thumb/0",
        "local_image_path": "labeling/lens_cache/images/a_01/0.jpg", "image_kind": "image"}
    assert got[1]["title"] == "Only a title" and set(got[1].values()) == {"a_01", "1", "Only a title", ""}
    assert got[2]["image_kind"] == "thumbnail"
    assert (got[3]["image_kind"], got[3]["local_image_path"]) == ("", "")
    assert Image.open(labeling.parent / got[2]["local_image_path"]).format == "JPEG"
    assert json.loads((labeling / "lens_cache" / "a_01.json").read_text()) == lens.response
    (entry,) = read_csv(labeling / "lens_cache" / "collection_log.csv")[1]
    assert {k: entry[k] for k in cc.LOG_FIELDS if k not in ("collected_at", "lens_cache_key")} == {
        "photo_id": "a_01", "box": BOX, "padding": "0.05", "cache_hit": "false", "n_visual_matches": "25",
        "n_rows": "20", "n_images_ok": "18", "n_images_failed": "2"}


def test_search_cap_ignores_cache_hits(labeling, lens, downloads, capsys):
    photo = labeling / "queries" / "images" / "a_01.jpg"
    key = cache.cache_key(cc.query_jpeg(photo, cc.parse_box(BOX)), serp.ENGINE_LENS, None)
    cache.save(key, lens_json(5))  # as if the app had already searched this crop
    assert run(labeling, "--max-new-searches", "1") == 0
    assert len(lens.sent) == 1
    assert {r["photo_id"] for r in rows(labeling)} == {"a_01", "b_01"}
    assert "collected 2 photos with 1 new searches, 1 remaining" in capsys.readouterr().out


def test_second_run_makes_no_calls(labeling, lens, downloads):
    run(labeling)
    assert len(lens.sent) == 3
    before = snapshot(labeling)
    assert run(labeling) == 0
    assert len(lens.sent) == 3 and snapshot(labeling) == before


def test_rows_are_rebuilt_from_the_saved_response(labeling, lens, downloads, tmp_path):
    run(labeling, "--photos", "a_01")
    expected = rows(labeling)
    (labeling / "candidates.csv").write_text(CANDIDATES)  # interrupted before the rows were written
    for p in (tmp_path / "cache").glob("*.json"):         # even without C's cache (another machine)
        p.unlink()
    assert run(labeling, "--photos", "a_01", "--max-new-searches", "0") == 0
    assert len(lens.sent) == 1 and rows(labeling) == expected


@pytest.mark.parametrize("problem, message", [
    ("no lock", "lock the split first"), ("demo cached", "DEMO_CACHED is on")])
def test_preconditions(labeling, lens, monkeypatch, capsys, problem, message):
    if problem == "no lock":
        (labeling / "queries" / "split_lock.json").unlink()
    else:
        monkeypatch.setenv("DEMO_CACHED", "true")
        get_settings.cache_clear()
    assert run(labeling) == 2
    assert message in capsys.readouterr().err and not lens.sent


def test_photos_without_a_box_or_split_are_skipped(labeling, lens, downloads, capsys):
    set_manifest(labeling, "a_01", query_box="")
    set_manifest(labeling, "b_01", split="")
    run(labeling, "--photos", "a_01", "b_01")
    err = capsys.readouterr().err
    assert "a_01: it has no query_box" in err and "b_01: it has no split" in err and not lens.sent
    run(labeling, "--photos", "a_01", "--allow-whole-image")
    assert Image.open(io.BytesIO(lens.sent[0])).size == (600, 400)


def test_quota_exhausted_keeps_earlier_photos(labeling, lens, downloads, capsys):
    lens.fail[1] = serp.QuotaExhausted("out of searches")
    assert run(labeling) == 1
    assert {r["photo_id"] for r in rows(labeling)} == {"a_01"}
    assert "1 photos with 2 new searches, 2 remaining (stopped: QuotaExhausted" in capsys.readouterr().out
    assert run(labeling) == 0  # resumes
    assert {r["photo_id"] for r in rows(labeling)} == {"a_01", "b_01", "c_01"}


def test_other_errors_are_logged_and_the_run_continues(labeling, lens, downloads):
    lens.fail[0] = serp.SerpError("timeout")
    assert run(labeling) == 0
    assert {r["photo_id"] for r in rows(labeling)} == {"b_01", "c_01"}
    log = read_csv(labeling / "lens_cache" / "collection_log.csv")[1]
    assert [(r["photo_id"], r["n_rows"]) for r in log] == [("a_01", "0"), ("b_01", "20"), ("c_01", "20")]


def test_a_response_with_the_api_key_is_not_saved(labeling, lens, downloads, monkeypatch, capsys):
    monkeypatch.setenv("SERPAPI_KEY", "fake-test-key")
    get_settings.cache_clear()
    lens.response = {**lens_json(), "link": "https://serpapi.com/?api_key=fake-test-key"}
    assert run(labeling) == 2
    assert "contains the API key" in capsys.readouterr().err
    assert not list((labeling / "lens_cache").glob("*.json"))


def test_dry_run_makes_no_calls_and_writes_nothing(labeling, lens, downloads, tmp_path, capsys):
    before = snapshot(tmp_path)
    assert run(labeling, "--dry-run", "--split", "test") == 0
    out = capsys.readouterr().out
    assert "a_01  box=0.2;0.1;0.5;0.6  cache miss" in out and "c_01" not in out
    assert "2 photos to collect, 2 new searches" in out
    assert not lens.sent and not downloads and snapshot(tmp_path) == before


def test_images_only_retries_missing_files(labeling, lens, downloads):
    run(labeling, "--photos", "a_01")
    (labeling / "lens_cache" / "images" / "a_01" / "0.jpg").unlink()  # e.g. a fresh clone
    downloads.clear()
    assert run(labeling, "--images-only") == 0
    assert len(lens.sent) == 1
    assert (labeling / "lens_cache" / "images" / "a_01" / "0.jpg").is_file()
    assert set(downloads) == {f"https://img.example.com/broken/{x}" for x in ("3", "3t")}  # 0 came from C's disk cache
    assert rows(labeling)[0]["image_kind"] == "image"


def test_a_failed_retry_keeps_the_shared_row(labeling, lens, downloads, monkeypatch, tmp_path, capsys):
    run(labeling, "--photos", "a_01")
    before = (labeling / "candidates.csv").read_bytes()
    shutil.rmtree(labeling / "lens_cache" / "images")  # a fresh clone, and every store link has died
    shutil.rmtree(tmp_path / "cache")

    def dead(url):
        raise OSError("404")

    monkeypatch.setattr(images, "_download", dead)
    assert run(labeling, "--images-only") == 0
    assert (labeling / "candidates.csv").read_bytes() == before
    assert "downloaded 0 of 20" in capsys.readouterr().out


def test_zip_holds_photos_and_candidate_images(labeling, lens, downloads, tmp_path):
    run(labeling, "--photos", "a_01")
    assert run(labeling, "--zip", str(tmp_path / "out.zip")) == 0
    names = set(zipfile.ZipFile(tmp_path / "out.zip").namelist())
    assert {"labeling/queries/images/c_01.jpg", "labeling/lens_cache/images/a_01/0.jpg"} <= names
    assert len(names) == 3 + 18 and all(n.endswith(".jpg") for n in names)
