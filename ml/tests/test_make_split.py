"""Stream B: offline tests for `labeling/make_split.py` (TICKET-B13)."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from labeling import make_split as ms
from labeling.prepare_queries import read_csv, write_csv

FIELDS = ["photo_id", "object_id", "filename", "description", "category", "split", "query_box", "is_demo_object"]
HOME, PHONE, SPORT, OFFICE = ("Home_and_Kitchen", "Cell_Phones_and_Accessories", "Sports_and_Outdoors",
                              "Office_Products")


def photos(object_id: str, category: str, demo: bool = False, n: int = 2) -> list[dict]:
    return [{"photo_id": f"{object_id}_{i:02d}", "object_id": object_id, "filename": f"images/{object_id}_{i:02d}.jpg",
             "description": "d", "category": category, "split": "", "query_box": "",
             "is_demo_object": str(demo).lower()} for i in range(1, n + 1)]


def many(category: str, n: int, prefix: str) -> list[dict]:
    return [row for i in range(n) for row in photos(f"{prefix}{i}", category)]


# 30 objects (2 of them demo): 12 + 8 + 4 + 4 non-demo. 20% = 6 calibration objects.
STANDARD = (many(HOME, 12, "h") + many(PHONE, 8, "p") + many(SPORT, 4, "s") + many(OFFICE, 4, "o")
            + photos("demo1", HOME, demo=True) + photos("demo2", PHONE, demo=True))


@pytest.fixture
def labeling(tmp_path: Path) -> Path:
    lab = tmp_path / "labeling"
    (lab / "queries").mkdir(parents=True)
    (lab / "lens_cache").mkdir()
    (lab / "candidates.csv").write_text("photo_id,candidate_pos\n")
    write_csv(lab / "queries" / "manifest.csv", FIELDS, STANDARD)
    return lab


def run(labeling: Path, *flags: str) -> int:
    return ms.main(["--labeling-dir", str(labeling), *flags])


def splits(labeling: Path) -> dict[str, str]:
    """object_id -> split, failing if an object's photos are in different splits."""
    out: dict[str, str] = {}
    for row in read_csv(labeling / "queries" / "manifest.csv")[1]:
        assert out.setdefault(row["object_id"], row["split"]) == row["split"]
    return out


def add(labeling: Path, *new: dict) -> None:
    path = labeling / "queries" / "manifest.csv"
    write_csv(path, FIELDS, read_csv(path)[1] + list(new))


def lock(labeling: Path) -> dict:
    return json.loads((labeling / "queries" / "split_lock.json").read_text())


def test_split_follows_the_rules(labeling):
    assert run(labeling) == 0
    split = splits(labeling)
    assert split["demo1"] == split["demo2"] == "test"
    calibration = [o for o, s in split.items() if s == "calibration"]
    # 6 slots over 12/8/4/4 = 2.57, 1.71, 0.86, 0.86 -> the remainders give 2, 2, 1, 1
    assert Counter(o[0] for o in calibration) == {"h": 2, "p": 2, "s": 1, "o": 1}
    assert set(split.values()) == {"calibration", "test"}
    data = lock(labeling)
    assert data["object_to_split"] == split and data["seed"] == 42 and data["n_objects"] == 30
    assert data["calibration_objects"] == sorted(calibration)


@pytest.mark.parametrize("n_objects, expected", [(8, 5), (25, 5), (30, 6), (50, 7)])
def test_calibration_size_is_clamped(n_objects, expected):
    objects = {f"x{i}": (HOME, False) for i in range(n_objects)}
    assert len(ms.choose_calibration(objects)) == expected


def test_largest_remainder():
    assert ms.allocate({"a": 5, "b": 3, "c": 1}, 5) == {"a": 3, "b": 2, "c": 0}
    assert ms.allocate({"a": 2, "b": 2, "c": 2, "d": 2}, 5) == {"a": 2, "b": 1, "c": 1, "d": 1}


def test_same_input_gives_the_same_split(labeling):
    run(labeling)
    first = splits(labeling)
    (labeling / "queries" / "split_lock.json").unlink()
    write_csv(labeling / "queries" / "manifest.csv", FIELDS, list(reversed(STANDARD)))  # row order doesn't matter
    assert run(labeling) == 0
    assert splits(labeling) == first


def test_second_run_refuses(labeling, capsys):
    run(labeling)
    before = (labeling / "queries" / "split_lock.json").read_bytes()
    assert run(labeling) == 2
    assert "the split is locked" in capsys.readouterr().err
    assert (labeling / "queries" / "split_lock.json").read_bytes() == before


def test_extend_never_moves_a_locked_object(labeling):
    run(labeling)
    before = splits(labeling)
    calibration_object = lock(labeling)["calibration_objects"][0]
    category = next(r["category"] for r in STANDARD if r["object_id"] == calibration_object)
    late = photos(calibration_object, category, n=3)[2]
    add(labeling, late, *photos("brand_new", SPORT))
    assert run(labeling, "--extend") == 0
    assert splits(labeling) == {**before, "brand_new": "test"}
    data = lock(labeling)
    assert [e["objects_added"] for e in data["extensions"]] == [["brand_new"]]
    assert data["n_objects"] == 31


def test_extend_refuses_an_edited_manifest(labeling, capsys):
    run(labeling)
    path = labeling / "queries" / "manifest.csv"
    _, manifest = read_csv(path)
    manifest[0]["split"] = "test" if manifest[0]["split"] == "calibration" else "calibration"
    write_csv(path, FIELDS, manifest)
    assert run(labeling, "--extend") == 2
    assert "but the lock says" in capsys.readouterr().err


def test_force_only_before_candidates_exist(labeling, capsys):
    run(labeling)
    assert run(labeling, "--force") == 0
    (labeling / "lens_cache" / "h0_01.json").write_text("{}")
    assert run(labeling, "--force") == 2
    (labeling / "queries" / "split_lock.json").unlink()  # deleting the lock doesn't help
    assert run(labeling) == 2
    assert "already collected" in capsys.readouterr().err
    (labeling / "lens_cache" / "h0_01.json").unlink()
    (labeling / "candidates.csv").write_text("photo_id,candidate_pos\nh0_01,0\n")
    assert run(labeling, "--force") == 2


def test_too_few_objects(labeling, capsys):
    write_csv(labeling / "queries" / "manifest.csv", FIELDS, many(HOME, 4, "h") + photos("demo1", HOME, demo=True))
    assert run(labeling) == 2
    assert "only 4 non-demo objects" in capsys.readouterr().err


def test_warns_about_the_calibration_photo_count(labeling, capsys):
    write_csv(labeling / "queries" / "manifest.csv", FIELDS, [r for i in range(8) for r in photos(f"h{i}", HOME, n=1)])
    assert run(labeling) == 0
    assert "WARNING: 5 calibration photos" in capsys.readouterr().err
