"""Stream B: tests for `ml/src/eval_live.py` (TICKET-B16).

No network and nothing written outside temp folders. "Real" runs use a synthetic workspace that stands in for labeling/.
"""
from __future__ import annotations

import csv
import json
import shutil
import socket
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from labeling import synthetic
from labeling.prepare_queries import read_csv, write_csv
from ml.inference.matcher import Matcher
from ml.src import eval_live
from ml.src.eval_live import Photo, classify, main, photo_metrics, ranking_report, resample_objects, tune_cutoffs

ROOT = Path(__file__).resolve().parents[2]
METHODS = ["--matcher-backend", "histogram", "--methods", "lens,histogram,matcher,oracle,random"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture(scope="module")
def workspace(tmp_path_factory) -> Path:
    pytest.importorskip("matplotlib", reason="test runs draw figures")
    out = tmp_path_factory.mktemp("workspace")
    assert synthetic.main(["--out", str(out), "--objects", "12", "--candidates", "10", "--for-eval"]) == 0
    return out / "labeling"


def files(folder: Path) -> dict:
    return {p: p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file()}


# --------------------------------------------------------------------------- ranking metrics

def test_ndcg_matches_sklearn():
    ndcg_score = pytest.importorskip("sklearn.metrics").ndcg_score
    rng = np.random.default_rng(1)
    for i in range(20):
        n = int(rng.integers(2, 21))
        gains = rng.integers(0, 3, n)
        gains[0] = 1  # at least one relevant candidate
        scores = rng.random(n).round(1 if i % 2 else 6)  # every other pool has ties
        assert photo_metrics(gains, scores)[0] == pytest.approx(ndcg_score([gains], [scores], k=3), abs=1e-12)


@pytest.mark.parametrize("gains, scores, hit1, p3", [
    ([2, 0, 2, 1], [0.9, 0.8, 0.7, 0.1], 1, 2 / 3),
    ([1, 2, 0, 2], [0.9, 0.8, 0.7, 0.1], 0, 1 / 3),
    ([2, 1], [0.9, 0.8], 1, 1 / 3),       # fewer than 3 candidates
    ([1, 1, 0], [0.9, 0.8, 0.7], 0, 0),   # relevant, but nothing identical
    ([2, 0], [0.5, 0.5], 0.5, 1 / 3),     # a tie for first place counts half
])
def test_hit1_and_p3(gains, scores, hit1, p3):
    assert photo_metrics(np.array(gains), np.array(scores))[1:] == pytest.approx([hit1, p3])


def photo(object_id: str, gains: list[int]) -> Photo:
    row = {"photo_id": object_id, "object_id": object_id, "is_demo_object": "false", "category": "Home_and_Kitchen"}
    return Photo(row, "clean", [{"gain": g} for g in gains], 0, 0)


def test_photos_with_nothing_relevant_are_left_out_and_counted():
    photos = [photo("a", [2, 0, 1]), photo("b", [0, 0, 0])]
    report, per_photo = ranking_report(photos, {"lens": [np.array([3.0, 2.0, 1.0])] * 2})
    assert np.isnan(per_photo["lens"][1]).all()
    assert report["n_ranked_photos"] == report["n_photos_nothing_relevant"] == 1
    assert report["methods"]["lens"]["hit1"]["mean"] == 1
    assert report["retrieval_ceiling"]["identical"]["share"] == 0.5
    # A resample with only object b has no defined metric. That happens in about a quarter of them.
    assert 200 < report["bootstrap"]["skipped_resamples"] < 300
    assert report["methods"]["lens"]["hit1"]["ci"] == [1, 1]


# --------------------------------------------------------------------------- bootstrap

def test_photos_of_an_object_move_together():
    weights = resample_objects(["a", "b", "a", "c", "b"])
    assert weights.shape == (1000, 5)
    assert (weights[:, 0] == weights[:, 2]).all() and (weights[:, 1] == weights[:, 4]).all()
    assert (weights[:, [0, 1, 3]].sum(axis=1) == 3).all()  # always 3 objects
    assert (weights == resample_objects(["a", "b", "a", "c", "b"])).all()


def test_identical_methods_have_no_difference():
    rng = np.random.default_rng(2)
    photos = [photo(str(i), [2, 0, 1, 0]) for i in range(8)]
    scores = [rng.random(4) for _ in photos]
    report, _ = ranking_report(photos, {"lens": scores, "matcher": scores})
    assert report == ranking_report(photos, {"lens": scores, "matcher": scores})[0]  # same seed, same intervals
    low, high = report["methods"]["matcher"]["ndcg3"]["ci"]
    assert low < high
    assert report["comparisons"][0]["ndcg3"] == {"difference": 0, "ci": [0, 0], "verdict": "no clear difference"}


# --------------------------------------------------------------------------- cutoffs

def test_cutoffs_are_in_the_middle_of_the_best_range():
    gains = np.array([0, 0, 1, 1, 2, 2])
    scores = np.array([0.05, 0.1, 0.505, 0.55, 0.91, 0.95])
    # Perfect: similar from 0.105 to 0.505, identical from 0.555 to 0.91.
    assert tune_cutoffs(gains, scores) == pytest.approx((0.305, 0.7325), abs=0.0026)


def test_cutoffs_are_the_best_on_the_grid():
    f1_score = pytest.importorskip("sklearn.metrics").f1_score
    rng = np.random.default_rng(3)
    gains = rng.integers(0, 3, 60)
    scores = (gains / 4 + rng.random(60) / 2).round(3)

    def f1(similar, identical):
        predicted = ["none similar identical".split().index(x) for x in Matcher(identical, similar).label(scores.tolist())]
        return f1_score(gains, predicted, average="macro", labels=[0, 1, 2], zero_division=0)

    similar, identical = tune_cutoffs(gains, scores)
    best = classify(gains, scores, similar, identical)["macro_f1"]
    assert best == pytest.approx(f1(similar, identical))
    assert best >= max(f1(low, high) for low in eval_live.GRID[::10] for high in eval_live.GRID[::10] if low <= high) - 1e-12


# --------------------------------------------------------------------------- synthetic data, start to finish

def test_calibration_then_test(workspace, tmp_path, capsys):
    before, notes = files(ROOT / "ml" / "artifacts"), eval_live.NOTES.read_bytes()
    run = ["--labeling-dir", str(workspace), "--out-dir", str(tmp_path), *METHODS]
    assert main(["--split", "test", *run]) == 2
    assert "run --split calibration first" in capsys.readouterr().err
    assert files(tmp_path) == {}

    assert main(["--split", "calibration", *run]) == 0
    assert main(["--split", "test", *run]) == 0
    assert {str(p.relative_to(tmp_path)) for p in files(tmp_path)} == {
        "metrics/calibration_thresholds.json", "metrics/live_calibration.json", "metrics/live_calibration_per_photo.csv",
        "metrics/live_calibration_table.md", "metrics/live.json", "metrics/live_per_photo.csv", "metrics/live_table.md",
        "figures/live_comparison.png", "figures/confusion_matrix.png"}
    assert files(ROOT / "ml" / "artifacts") == before and eval_live.NOTES.read_bytes() == notes

    report = json.loads((tmp_path / "metrics" / "live.json").read_text())
    ndcg = {name: m["ndcg3"]["mean"] for name, m in report["methods"].items()}
    assert ndcg["oracle"] == pytest.approx(1)
    assert ndcg["histogram"] > max(ndcg["random"], ndcg["lens"]) + 0.2
    assert ndcg["matcher"] == ndcg["histogram"]
    assert report["synthetic"] and report["run_number"] is None
    assert "Synthetic data" in (tmp_path / "metrics" / "live_table.md").read_text()
    assert str(Path.home()) not in (tmp_path / "metrics" / "live.json").read_text()

    with (tmp_path / "metrics" / "live_per_photo.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["method"] == "oracle"]
    assert len(rows) == report["counts"]["photos"]
    assert all(float(r["hit1"]) == 1 for r in rows if r["top3_labels"].startswith("identical"))


def test_only_labeled_candidates_with_an_image_count(workspace, tmp_path):
    labeling = tmp_path / "labeling"
    shutil.copytree(workspace, labeling)
    fields, labels = read_csv(labeling / "labels.csv")
    photos = eval_live.load_photos(labeling, "test")
    dropped = next(r for r in labels if r["photo_id"] == photos[0].row["photo_id"])
    write_csv(labeling / "labels.csv", fields, [r for r in labels if r is not dropped])

    photos = eval_live.load_photos(labeling, "test")
    assert photos[0].n_unlabeled == 1 and sum(p.n_unlabeled for p in photos) == 1
    assert dropped["candidate_pos"] not in [c["candidate_pos"] for c in photos[0].candidates]
    assert sum(p.n_no_image for p in photos) > 0
    assert all(c["local_image_path"] for p in photos for c in p.candidates)
    assert all(len(p.candidates) + p.n_no_image + p.n_unlabeled == 10 for p in photos)


@pytest.mark.parametrize("out", [[], ["--out-dir", str(ROOT / "ml" / "artifacts" / "x")]])
def test_synthetic_results_cant_go_to_the_real_folder(workspace, out, capsys):
    assert main(["--split", "calibration", "--labeling-dir", str(workspace), *METHODS, *out]) == 2
    assert "pass an --out-dir outside ml/artifacts" in capsys.readouterr().err


# --------------------------------------------------------------------------- rules for real photos

@pytest.fixture
def real(workspace, tmp_path, monkeypatch):
    """A copy of the workspace that eval_live believes is the real labeling/ folder."""
    shutil.copytree(workspace, tmp_path / "labeling")
    (tmp_path / "artifacts").mkdir()
    # A fixed placeholder, so these tests don't depend on the repo's real (tuned) cutoffs.
    (tmp_path / "artifacts" / "thresholds.json").write_text(
        json.dumps({"identical": 0.80, "similar": 0.60, "_note": "PLACEHOLDER: test fixture"}) + "\n")
    (tmp_path / "notes.md").write_text("## Log\n- 2026-12-03: something else\n")
    monkeypatch.setattr(eval_live, "REAL_LABELING", tmp_path / "labeling")
    monkeypatch.setattr(eval_live, "ARTIFACTS", tmp_path / "artifacts")
    monkeypatch.setattr(eval_live, "NOTES", tmp_path / "notes.md")
    return tmp_path


def test_every_real_test_run_is_logged(real, capsys):
    notes = real / "notes.md"
    assert main(["--split", "calibration", *METHODS]) == 0
    assert "Live test run" not in notes.read_text()
    for number, reason in enumerate(("first model", "newly frozen model"), start=1):
        assert main(["--split", "test", "--reason", reason, *METHODS]) == 0
        last = notes.read_text().splitlines()[-1]
        assert f"Live test run {number}." in last and reason in last
        assert json.loads((real / "artifacts/metrics/live.json").read_text())["run_number"] == number
    assert "the Log already has 1 live test run" in capsys.readouterr().out
    assert notes.read_text().startswith("## Log\n- 2026-12-03: something else\n")


def test_check_scores_and_writes_nothing(real, monkeypatch, capsys):
    assert main(["--split", "calibration", *METHODS]) == 0
    before = files(real)

    def no_scoring(*args):
        raise AssertionError("--check must not score anything")

    monkeypatch.setattr(eval_live, "score_photos", no_scoring)
    assert main(["--split", "test", "--check", *METHODS]) == 0
    out = capsys.readouterr().out
    assert "ready: " in out and "placeholder" in out
    assert files(real) == before


def edit(real: Path, name: str, change) -> None:
    path = real / "labeling" / name
    fields, rows = read_csv(path)
    write_csv(path, fields, change(rows))


def drop_one_test_label(real: Path) -> None:
    photo_id = eval_live.load_photos(real / "labeling", "test")[0].row["photo_id"]
    edit(real, "labels.csv", lambda rows: [r for r in rows if (r["photo_id"], r["candidate_pos"]) != (photo_id, "0")])


def drop_one_test_image(real: Path) -> None:
    labeling = real / "labeling"
    eval_live.image_file(labeling, eval_live.load_photos(labeling, "test")[0].candidates[0]).unlink()


@pytest.mark.parametrize("breaks, options, message", [
    (None, [], "needs --reason"),
    (None, ["--reason", "x", "--out-dir", "elsewhere"], "every test run must be logged"),
    (None, ["--reason", "x", "--matcher-backend", "siglip"], "belong to another matcher"),
    (None, ["--reason", "x", "--matcher-weights", "nothing-here"], "isn't a folder"),
    (None, ["--reason", "x", "--methods", "siglip_zeroshot"], "no calibration cutoffs for siglip_zeroshot"),
    (None, ["--reason", "x", "--thresholds", "nothing-here.json"], "nothing-here.json is missing"),
    (drop_one_test_label, ["--reason", "x"], "1 candidates have an image but no label"),
    (drop_one_test_image, ["--reason", "x"], "1 images aren't on this machine"),
    (lambda real: edit(real, "queries/manifest.csv", lambda rows: [{**r, "query_box": ""} for r in rows]),
     ["--reason", "x"], "no query box"),
    (lambda real: edit(real, "labels.csv", lambda rows: []), ["--reason", "x"], "no labels yet"),
])
def test_stop_rules(real, breaks, options, message, capsys):
    assert main(["--split", "calibration", *METHODS]) == 0
    if breaks:
        breaks(real)
    before = files(real)
    for check in ([], ["--check"]):
        if check and message == "needs --reason":
            continue  # --check runs before there's a reason
        assert main(["--split", "test", *METHODS, *options, *check]) == 2
        assert message in capsys.readouterr().err
    assert files(real) == before


def test_new_weights_need_a_new_calibration(real, capsys):
    weights = real / "weights"
    weights.mkdir()
    (weights / "head.bin").write_bytes(b"1")
    run = [*METHODS, "--matcher-weights", str(weights)]
    assert main(["--split", "calibration", *run]) == 0
    assert main(["--split", "test", "--check", *run]) == 0
    (weights / "head.bin").write_bytes(b"2")
    assert main(["--split", "test", "--check", *run]) == 2
    assert "belong to another matcher" in capsys.readouterr().err


# --------------------------------------------------------------------------- real models, only if already downloaded

@pytest.mark.parametrize("method", ["resnet50", "siglip_zeroshot"])
def test_model_scores(method, monkeypatch):
    torch = pytest.importorskip("torch", reason="torch is only installed in .venv-models")
    if method == "resnet50":
        from torchvision.models import ResNet50_Weights

        name = ResNet50_Weights.IMAGENET1K_V2.url.rsplit("/", 1)[1]
        downloaded = (Path(torch.hub.get_dir()) / "checkpoints" / name).is_file()
    else:
        import huggingface_hub.constants

        monkeypatch.setattr(huggingface_hub.constants, "HF_HUB_OFFLINE", True)
        found = huggingface_hub.try_to_load_from_cache("google/siglip2-base-patch16-224", "model.safetensors")
        downloaded = isinstance(found, str)
    if not downloaded:
        pytest.skip(f"the {method} checkpoint isn't downloaded")

    images = [Image.new("RGB", (64, 64), color) for color in ("red", "red", "blue")]
    scores = eval_live.SCORERS[method](None)(images[0], images[1:], [{}, {}])
    assert len(scores) == 2 and all(0 <= s <= 1 for s in scores)
    assert scores[0] == pytest.approx(1, abs=1e-4) and scores[1] < scores[0]
