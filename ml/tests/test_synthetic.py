"""Stream B: offline tests for `labeling/synthetic.py` (TICKET-B14)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from labeling import collect_candidates, prepare_queries, synthetic
from labeling.prepare_queries import read_csv

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("synthetic")
    assert synthetic.main(["--out", str(out), "--objects", "7", "--candidates", "6"]) == 0
    return out


def test_headers_match_the_real_files(out):
    for name in ("candidates.csv", "labels.csv", "queries/manifest.csv", "queries/photo_meta.csv", "queries/shot_list.csv"):
        real = (ROOT / "labeling" / name).read_bytes().split(b"\n")[0]
        assert (out / "labeling" / name).read_bytes().split(b"\n")[0] == real


def test_the_real_scripts_accept_the_workspace(out, monkeypatch, capsys):
    labeling = out / "labeling"
    assert prepare_queries.main(["--queries-dir", str(labeling / "queries"), "--dry-run"]) == 0
    assert "0 to add, 0 skipped" in capsys.readouterr().out
    monkeypatch.setenv("DEMO_CACHED", "false")
    assert collect_candidates.main(["--labeling-dir", str(labeling), "--dry-run"]) == 0
    assert "0 photos to collect" in capsys.readouterr().out
    manifest = read_csv(labeling / "queries" / "manifest.csv")[1]
    assert len(manifest) == 14 and all(r["split"] and collect_candidates.parse_box(r["query_box"]) for r in manifest)


def test_boxes_are_on_the_object(out):
    queries = out / "labeling" / "queries"
    for row in read_csv(queries / "manifest.csv")[1]:
        img = Image.open(queries / row["filename"])
        box = collect_candidates.parse_box(row["query_box"])
        inside = img.getpixel((int((box.x + box.w / 2) * img.width), int((box.y + box.h * 0.85) * img.height)))
        assert max(inside) - min(inside) > 60, row["photo_id"]  # a saturated product color, not the gray background


def test_truth_covers_every_candidate(out):
    truth = read_csv(out / "synthetic_truth.csv")[1]
    candidates = read_csv(out / "labeling" / "candidates.csv")[1]
    assert {(r["photo_id"], r["candidate_pos"]) for r in truth} == {(r["photo_id"], r["candidate_pos"]) for r in candidates}
    assert {r["true_label"] for r in truth} == {"identical", "similar", "none"}
    assert sum(not r["local_image_path"] for r in candidates) == 7  # some candidates have no image


def test_for_eval_fills_in_the_labels(out, tmp_path):
    assert synthetic.main(["--out", str(tmp_path), "--objects", "7", "--photos-per-object", "1", "--for-eval"]) == 0
    truth = {(r["photo_id"], r["candidate_pos"]): r["true_label"] for r in read_csv(tmp_path / "synthetic_truth.csv")[1]}
    with_image = [r for r in read_csv(tmp_path / "labeling" / "candidates.csv")[1] if r["local_image_path"]]
    fields, labels = read_csv(tmp_path / "labeling" / "labels.csv")
    assert fields == read_csv(ROOT / "labeling" / "labels.csv")[0]
    assert {(r["photo_id"], r["candidate_pos"]): r["label"] for r in labels} == {
        key: truth[key] for key in ((r["photo_id"], r["candidate_pos"]) for r in with_image)}
    assert {r["labeler"] for r in labels} == {"synthetic"}
    assert read_csv(out / "labeling" / "labels.csv")[1] == []  # without the flag, nothing is labeled


@pytest.mark.parametrize("target", [ROOT, ROOT / "labeling"])
def test_refuses_the_real_folder(target, capsys):
    before = sorted(os.listdir(ROOT / "labeling"))
    assert synthetic.main(["--out", str(target)]) == 2
    assert "refusing to write into the real labeling/ folder" in capsys.readouterr().err
    assert sorted(os.listdir(ROOT / "labeling")) == before


def test_refuses_an_existing_workspace(out, capsys):
    assert synthetic.main(["--out", str(out)]) == 2
    assert "already exists" in capsys.readouterr().err
