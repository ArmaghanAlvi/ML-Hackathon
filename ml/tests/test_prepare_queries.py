"""Stream B: offline tests for `labeling/prepare_queries.py` (TICKET-B13). Generated images in tmp_path."""
from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from labeling import prepare_queries as pq

SHOTS = """object_id,description,category,is_demo_object,conditions,owner,status
mug_01,Ember mug,Home_and_Kitchen,true,clean,B,todo
case_01,Spigen case,Cell_Phones_and_Accessories,false,clean,B,todo
"""


@pytest.fixture
def queries(tmp_path: Path) -> Path:
    q = tmp_path / "queries"
    q.mkdir()
    (q / "shot_list.csv").write_text(SHOTS)
    (q / "manifest.csv").write_text(
        "photo_id,object_id,filename,description,category,split,query_box,is_demo_object\n")
    (q / "photo_meta.csv").write_text("photo_id,condition,source_sha256,width,height\n")
    return q


def photo(queries: Path, name: str, size=(300, 200), color="red", fmt="JPEG", **save) -> Path:
    path = queries / "raw" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format=fmt, **save)
    return path


def run(queries: Path, *flags: str) -> int:
    return pq.main(["--queries-dir", str(queries), *flags])


def rows(queries: Path, name: str) -> list[dict]:
    return pq.read_csv(queries / name)[1]


def phone_exif() -> Image.Exif:
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees clockwise to display
    exif[0x010F] = "Apple"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (43.0, 39.0, 0.0)
    return exif


def test_rotation_is_applied_and_metadata_removed(queries):
    # Stored landscape with the left half red and the right half blue; displayed upright it's red above blue.
    img = Image.new("RGB", (400, 200), "red")
    img.paste("blue", (200, 0, 400, 200))
    raw = queries / "raw" / "mug_01" / "clean_IMG_1.jpg"
    raw.parent.mkdir(parents=True)
    img.save(raw, exif=phone_exif(), comment=b"taken at home", icc_profile=b"fake profile")
    assert Image.open(raw).getexif().get_ifd(0x8825)[1] == "N"
    assert pq.metadata_problems(raw.read_bytes())

    assert run(queries) == 0
    data = (queries / "images" / "mug_01_01.jpg").read_bytes()
    out = Image.open(io.BytesIO(data))
    assert out.size == (200, 400)
    assert out.getpixel((100, 50))[0] > 200 and out.getpixel((100, 350))[2] > 200
    assert pq.metadata_problems(data) == []
    assert not out.getexif() and not {"exif", "xmp", "icc_profile", "comment"} & set(out.info)
    for needle in (b"Exif", b"Apple", b"taken at home", b"http://ns.adobe.com/xap"):
        assert needle not in data


def test_gps_bytes_inside_the_pixels_are_not_metadata():
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "green").save(buf, format="JPEG")
    clean = buf.getvalue()
    assert pq.metadata_problems(clean[:-2] + b"GPS" + clean[-2:]) == []
    comment = b"\xff\xfe" + (5).to_bytes(2, "big") + b"GPS"  # the same bytes in the header are a problem
    assert pq.metadata_problems(clean[:2] + comment + clean[2:])


def test_a_file_with_surviving_metadata_is_deleted(queries, monkeypatch):
    photo(queries, "mug_01/clean_1.jpg")
    monkeypatch.setattr(pq, "metadata_problems", lambda data: ["exif"])
    assert run(queries) == 2
    assert not (queries / "images" / "mug_01_01.jpg").exists()
    assert rows(queries, "manifest.csv") == []


def test_long_side_is_capped_and_small_images_are_not_enlarged(queries):
    photo(queries, "mug_01/clean_big.jpg", size=(5000, 2500))
    photo(queries, "mug_01/clean_small.jpg", size=(300, 200))
    run(queries)
    assert [Image.open(queries / r["filename"]).size for r in rows(queries, "manifest.csv")] == [(2048, 1024), (300, 200)]


def test_heic_input(queries):
    pillow_heif = pytest.importorskip("pillow_heif", reason="pillow-heif is not installed")
    pillow_heif.register_heif_opener()
    photo(queries, "case_01/low_light_1.heic", size=(320, 240), fmt="HEIF")
    assert run(queries) == 0
    assert Image.open(queries / "images" / "case_01_01.jpg").size == (320, 240)
    assert rows(queries, "photo_meta.csv")[0]["condition"] == "low_light"


def test_unknown_folders_conditions_and_files_are_skipped(queries, capsys):
    photo(queries, "mug_01/in_hand_1.jpg")
    photo(queries, "toaster_99/clean_1.jpg")
    photo(queries, "mug_01/sunny_1.jpg")
    (queries / "raw" / "mug_01" / "clean_notes.txt").write_text("hi")
    (queries / "raw" / "mug_01" / "clean_broken.jpg").write_bytes(b"not an image")
    assert run(queries) == 0
    out = capsys.readouterr()
    assert "added 1, skipped 4" in out.out
    assert out.err.count("WARNING: skipped") == 4
    assert [r["photo_id"] for r in rows(queries, "manifest.csv")] == ["mug_01_01"]


def test_manifest_row_and_private_metadata(queries):
    photo(queries, "mug_01/clean_grandmas_house.jpg")
    run(queries)
    assert rows(queries, "manifest.csv") == [{
        "photo_id": "mug_01_01", "object_id": "mug_01", "filename": "images/mug_01_01.jpg", "description": "Ember mug",
        "category": "Home_and_Kitchen", "split": "", "query_box": "", "is_demo_object": "true"}]
    meta = (queries / "photo_meta.csv").read_text()
    assert "grandma" not in meta and ".jpg" not in meta and "raw" not in meta


def test_rerun_only_adds_new_photos_and_keeps_manual_edits(queries):
    photo(queries, "mug_01/clean_b.jpg", color="red")
    run(queries)
    fields, manifest = pq.read_csv(queries / "manifest.csv")
    manifest[0].update(query_box="0.1;0.1;0.5;0.5", split="test")  # later scripts fill these in
    pq.write_csv(queries / "manifest.csv", fields, manifest)
    run(queries)
    assert rows(queries, "manifest.csv") == manifest

    photo(queries, "mug_01/clean_a.jpg", color="blue")  # sorts before the existing photo
    run(queries)
    after = rows(queries, "manifest.csv")
    assert after[0] == manifest[0]
    assert [r["photo_id"] for r in after] == ["mug_01_01", "mug_01_02"]


def test_dry_run_writes_nothing(queries, capsys):
    photo(queries, "mug_01/clean_1.jpg")
    before = {p: p.read_bytes() for p in queries.rglob("*") if p.is_file()}
    assert run(queries, "--dry-run") == 0
    assert "would add mug_01 (clean)" in capsys.readouterr().out
    assert {p: p.read_bytes() for p in queries.rglob("*") if p.is_file()} == before


def test_bad_shot_list_is_reported(queries, capsys):
    (queries / "shot_list.csv").write_text(SHOTS + "Mug-2,x,Toys,maybe,clean,B,todo\n")
    assert run(queries) == 2
    err = capsys.readouterr().err
    assert "object_id may only contain" in err and "unknown category 'Toys'" in err and "must be true or false" in err
