"""Stream B: tests for `ml/src/live_examples.py` (TICKET-B18).

Torch-free and no network. Everything is written to temp folders: a synthetic workspace, evaluated by eval_live.py.
"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from labeling import synthetic
from labeling.prepare_queries import read_csv, write_csv
from ml.src import eval_live, live_examples
from ml.src.live_examples import ZERO_SHOT, main, verdict

ROOT = Path(__file__).resolve().parents[2]
METHODS = ["--methods", "lens,histogram,oracle,random"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture(scope="module")
def ws(tmp_path_factory) -> dict:
    """A synthetic workspace, evaluated. Two test photos are relabeled so the pool has nothing relevant (`none_photo`)
    or nothing identical (`similar_photo`)."""
    pytest.importorskip("matplotlib", reason="eval_live.py and the sheets need it")
    root = tmp_path_factory.mktemp("ws")
    assert synthetic.main(["--out", str(root), "--objects", "12", "--candidates", "10", "--for-eval"]) == 0
    labeling, out = root / "labeling", root / "out"
    test_photos = sorted(r["photo_id"] for r in read_csv(labeling / "queries" / "manifest.csv")[1] if r["split"] == "test")
    none_photo, similar_photo = test_photos[:2]
    fields, labels = read_csv(labeling / "labels.csv")
    for r in labels:
        if r["photo_id"] == none_photo:
            r["label"] = "none"
        elif r["photo_id"] == similar_photo and r["label"] == "identical":
            r["label"] = "similar"
    write_csv(labeling / "labels.csv", fields, labels)
    for split in ("calibration", "test"):
        assert eval_live.main(["--split", split, "--labeling-dir", str(labeling), "--out-dir", str(out), *METHODS]) == 0
    return {"labeling": labeling, "out": out, "none_photo": none_photo, "similar_photo": similar_photo}


def run(ws: dict, *args: str, run_dir: Path | None = None, labeling: Path | None = None) -> int:
    command, *rest = args
    return main([command, *rest, "--labeling-dir", str(labeling or ws["labeling"]), "--run-dir", str(run_dir or ws["out"])])


def per_photo(ws: dict, method: str) -> dict[str, dict]:
    return {r["photo_id"]: r for r in read_csv(ws["out"] / "metrics" / "live_per_photo.csv")[1] if r["method"] == method}


# --------------------------------------------------------------------------- sheet

def width(path: Path) -> int:
    with Image.open(path) as image:
        return image.width


def test_failure_sheet_is_wide_enough_and_in_the_ignored_folder(ws, capsys):
    assert run(ws, "sheet", "--failures", "--method", "random", "--compare", "lens") == 0
    pages = sorted((ws["out"] / "figures" / "local").glob("live_failures_random*.png"))
    assert pages and all(width(p) >= 1600 for p in pages)
    assert run(ws, "sheet", "--failures", "--method", "random") == 0  # without --compare it's still slide-wide
    assert width(pages[0]) >= 1600


def test_failure_sheets_are_gitignored_in_the_real_repo():
    if shutil.which("git") is None:
        pytest.skip("git isn't installed")
    path = live_examples.default_sheet_path(live_examples.parse_args(["sheet", "--failures"]))
    assert path.parent == ROOT / "ml" / "artifacts" / "figures" / "local"
    result = subprocess.run(["git", "check-ignore", "-q", str(path.relative_to(ROOT))], cwd=ROOT)
    assert result.returncode == 0, f"{path} isn't gitignored"


def test_talk_examples_go_to_the_committed_figure(ws, tmp_path):
    photos = sorted(per_photo(ws, "lens"))[2:4]
    out = tmp_path / "figures" / "live_examples.png"
    assert run(ws, "sheet", "--photos", *photos, "--method", "random", "--compare", "lens", "--out", str(out)) == 0
    assert width(out) >= 1600
    assert live_examples.default_sheet_path(live_examples.parse_args(["sheet", "--photos", "x"])).name == "live_examples.png"


def test_unknown_photo_fails_clearly(ws, capsys):
    assert run(ws, "sheet", "--photos", "no_such_photo_01", "--method", "lens") == 2
    assert "not test photos: no_such_photo_01" in capsys.readouterr().err


def test_more_than_8_rows_make_more_pages(ws, tmp_path):
    out = tmp_path / "all.png"
    assert run(ws, "sheet", "--all", "--method", "lens", "--out", str(out)) == 0
    assert out.is_file() and (tmp_path / "all_p2.png").is_file()  # 14 test photos


def test_missing_image_becomes_a_placeholder(ws, tmp_path, capsys):
    labeling = tmp_path / "labeling"
    shutil.copytree(ws["labeling"], labeling)
    photo = sorted(per_photo(ws, "random"))[0]
    top1 = per_photo(ws, "random")[photo]["top3_positions"].split(";")[0]
    (labeling / "lens_cache" / "images" / photo / f"{top1}.jpg").unlink()
    out = tmp_path / "sheet.png"
    assert run(ws, "sheet", "--photos", photo, "--method", "random", "--out", str(out), labeling=labeling) == 0
    assert "1 image missing" in capsys.readouterr().out

    font = live_examples.fonts()["text"]
    tile = live_examples.fit(None, 200, 200, font)
    assert tile.getpixel((5, 5)) == Image.new("RGB", (1, 1), live_examples.PLACEHOLDER).getpixel((0, 0))
    assert len(tile.getcolors(maxcolors=1 << 16)) > 1  # the "no image" text is drawn
    # In the sheet, the top-1 tile of the method is the placeholder.
    with Image.open(out) as sheet:
        assert sheet.convert("RGB").getpixel((32 + 320 + 48 + 30, 150 + 30)) == tile.getpixel((5, 5))


def test_oracle_fails_only_where_nothing_identical_was_found(ws):
    args = live_examples.parse_args(["sheet", "--failures", "--method", "oracle", "--labeling-dir", str(ws["labeling"]),
                                     "--run-dir", str(ws["out"])])
    _, rows = live_examples.read_results(ws["out"], "test")
    chosen = live_examples.pick_photos(args, eval_live.load_photos(ws["labeling"], "test"), rows)
    assert {p.row["photo_id"] for p in chosen} == {ws["none_photo"], ws["similar_photo"]}
    assert all(not (p.gains == 2).any() for p in chosen)


# --------------------------------------------------------------------------- errors

def read_errors(path: Path) -> dict[str, dict]:
    return {r["photo_id"]: r for r in read_csv(path)[1]}


def test_errors_failure_kinds(ws, tmp_path, capsys):
    oracle, random = tmp_path / "oracle.csv", tmp_path / "random.csv"
    assert run(ws, "errors", "--method", "oracle", "--out", str(oracle)) == 0
    rows = read_errors(oracle)
    assert read_csv(oracle)[0] == live_examples.ERROR_FIELDS
    # Hand check: one photo was relabeled to all "none", the other to "similar" instead of "identical".
    assert {pid: r["failure_kind"] for pid, r in rows.items()} == {
        ws["none_photo"]: "ceiling_none", ws["similar_photo"]: "ceiling_no_identical"}
    assert rows[ws["none_photo"]]["method_ndcg3"] == ""
    assert rows[ws["similar_photo"]]["method_top1_label"] == "similar"
    assert "lighting, clutter, angle" in capsys.readouterr().out

    assert run(ws, "errors", "--method", "random", "--out", str(random)) == 0
    rows = read_errors(random)
    ranking = [pid for pid, r in rows.items() if r["failure_kind"] == "ranking"]
    assert ranking
    for pid in ranking:  # an identical candidate was there, but random's top result wasn't identical
        labels = {(r["photo_id"], r["candidate_pos"]): r["label"] for r in read_csv(ws["labeling"] / "labels.csv")[1]}
        assert "identical" in {label for (p, _), label in labels.items() if p == pid}
        assert per_photo(ws, "random")[pid]["hit1"] == "0.0"
        assert rows[pid]["method_top1_label"] != "identical"
        assert rows[pid]["compare_top1_label"] == per_photo(ws, "lens")[pid]["top3_labels"].split(";")[0]


def test_errors_keep_human_columns(ws, tmp_path, capsys):
    path = tmp_path / "error_analysis.csv"
    assert run(ws, "errors", "--method", "random", "--out", str(path)) == 0
    fields, rows = read_csv(path)
    oracle_failures = {ws["none_photo"], ws["similar_photo"]}
    kept_photo, vanishing_photo = [r["photo_id"] for r in rows if r["photo_id"] not in oracle_failures][:2]
    for r in rows:
        if r["photo_id"] == kept_photo:
            r.update(category_human="lighting", note="dark kitchen")
    write_csv(path, fields, rows)

    assert run(ws, "errors", "--method", "random", "--out", str(path)) == 0
    again = read_errors(path)
    assert again[kept_photo]["category_human"] == "lighting" and again[kept_photo]["note"] == "dark kitchen"
    assert again[kept_photo]["stale"] == ""

    # Pretend the second row no longer fails (e.g. after a new run): its human text must survive.
    fields, rows = read_csv(path)
    for r in rows:
        if r["photo_id"] == vanishing_photo:
            r["note"] = "keep me"
    write_csv(path, fields, rows)
    capsys.readouterr()
    assert run(ws, "errors", "--method", "oracle", "--out", str(path)) == 0
    final = read_errors(path)
    assert final[vanishing_photo]["note"] == "keep me" and final[vanishing_photo]["stale"] == "true"
    assert final[kept_photo]["category_human"] == "lighting" and final[kept_photo]["stale"] == "true"
    assert "WARNING: kept 2 row(s)" in capsys.readouterr().out
    assert set(final) == oracle_failures | {kept_photo, vanishing_photo}  # rows without human text are gone


# --------------------------------------------------------------------------- guard

def test_real_repo_without_live_results_writes_nothing(capsys):
    if (ROOT / "ml" / "artifacts" / "metrics" / "live_per_photo.csv").exists():
        pytest.skip("the real live results exist")
    before = {p for p in (ROOT / "ml" / "artifacts").rglob("*")}
    assert main(["sheet", "--failures"]) == 2
    assert main(["errors"]) == 2
    assert capsys.readouterr().err.count("run eval_live.py first") == 2
    assert {p for p in (ROOT / "ml" / "artifacts").rglob("*")} == before


# --------------------------------------------------------------------------- pack

@pytest.mark.parametrize("interval, words", [
    ([0.01, 0.05], "A is better than B"),
    ([-0.02, 0.03], "no clear difference between A and B"),
    ([-0.06, -0.01], "A is worse than B"),
])
def test_wording_follows_the_interval(interval, words):
    assert verdict("A", "B", interval) == words


def handmade(ws: dict, tmp_path: Path) -> Path:
    """A run folder with a handmade zero-shot live.json and reviews.json."""
    run_dir = tmp_path / "run"
    shutil.copytree(ws["out"], run_dir)
    live = json.loads((run_dir / "metrics" / "live.json").read_text())
    live["config"]["matcher"] = {"backend": "siglip", "weights_sha256": None, "weights_dir": None}
    live["comparisons"] = [
        {"method": "matcher", "baseline": "lens", "primary": True,
         "ndcg3": {"difference": 0.03, "ci": [0.01, 0.05]}, "hit1": {"difference": 0.005, "ci": [-0.02, 0.03]}},
        {"method": "matcher", "baseline": "siglip_zeroshot", "primary": True,
         "ndcg3": {"difference": -0.035, "ci": [-0.06, -0.01]}, "hit1": {"difference": 0.0, "ci": [0.0, 0.0]}},
    ]
    (run_dir / "metrics" / "live.json").write_text(json.dumps(live))
    reviews = {"shipped_model": "distilbert", "test_runs": 1, "created_at": "2026-12-03T22:19:46+00:00", "n_test": 100,
               "n_products": 80, "test_prevalence": 0.06,
               "test": {"length_lr": {"pr_auc": 0.29, "pr_auc_ci": [0.26, 0.32]},
                        "distilbert": {"pr_auc": 0.31, "pr_auc_ci": [0.28, 0.34], "pr_auc_minus_length_lr": 0.02,
                                       "pr_auc_minus_length_lr_ci": [0.01, 0.05]},
                        "tfidf_lr": {"pr_auc": 0.28, "pr_auc_ci": [0.25, 0.31], "pr_auc_minus_length_lr": -0.035,
                                     "pr_auc_minus_length_lr_ci": [-0.06, -0.01]}}}
    (run_dir / "metrics" / "reviews.json").write_text(json.dumps(reviews))
    return run_dir


def test_pack_wording_and_zero_shot_name(ws, tmp_path):
    run_dir = handmade(ws, tmp_path)
    assert run(ws, "pack", run_dir=run_dir) == 0
    text = (run_dir / "metrics" / "key_numbers.md").read_text()
    assert f"NDCG@3: {ZERO_SHOT} is better than Lens order, difference +0.030 [+0.010, +0.050]" in text
    assert f"Hit@1: no clear difference between {ZERO_SHOT} and Lens order, difference +0.005 [−0.020, +0.030]" in text
    assert f"NDCG@3: {ZERO_SHOT} is worse than SigLIP 2, zero-shot, difference −0.035 [−0.060, −0.010]" in text
    assert "Test PR-AUC: DistilBERT (shipped) is better than Review length only, difference +0.020 [+0.010, +0.050]" in text
    assert "Test PR-AUC: TF-IDF + logistic regression is worse than Review length only" in text
    for banned in ("slightly", "trend", "almost"):
        assert banned not in text.lower()
    live = text.split("## 3.")[1].split("## 4.")[0]
    assert "Retrieval ceiling:" in live and "NDCG@3" in live  # ceiling next to the ranking numbers
    assert "SYNTHETIC DATA" in live


def test_pack_names_a_trained_matcher_differently(ws, tmp_path):
    report = json.loads((ws["out"] / "metrics" / "live.json").read_text())
    report["config"]["matcher"] = {"backend": "siglip", "weights_sha256": "abc", "weights_dir": "weights"}
    assert live_examples.ours(report) == "ours (trained matcher)"
    report["warnings"] = ["`matcher` gives the same scores as `siglip_zeroshot`, so comparing them means nothing"]
    assert live_examples.ours(report) == ZERO_SHOT


def test_pack_with_nothing_yet(tmp_path):
    labeling, run_dir = tmp_path / "labeling", tmp_path / "run"
    (labeling / "queries").mkdir(parents=True)
    (labeling / "queries" / "manifest.csv").write_text("photo_id,object_id,split,is_demo_object\n")
    assert main(["pack", "--labeling-dir", str(labeling), "--run-dir", str(run_dir)]) == 0
    text = (run_dir / "metrics" / "key_numbers.md").read_text()
    assert text.count("not available yet") == 6  # reviews, photos, labels, kappa, live ranking, labeling view


def test_pack_kappa_line(ws, tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "metrics").mkdir(parents=True)
    (run_dir / "metrics" / "agreement.json").write_text(json.dumps(
        {"n_items": 100, "kappa": 0.6123, "kappa_linear": 0.7456, "raw_agreement": 0.82}))
    assert run(ws, "pack", run_dir=run_dir) == 0
    text = (run_dir / "metrics" / "key_numbers.md").read_text()
    assert "on 100 overlap items: Cohen's kappa 0.612 unweighted and 0.746 linear-weighted" in text


def test_pack_real_review_numbers(tmp_path):
    """The real reviews.json gives the numbers in docs/evaluation.md. Only reads it."""
    if not (ROOT / "ml" / "artifacts" / "metrics" / "reviews.json").is_file():
        pytest.skip("no review results")
    out = tmp_path / "key_numbers.md"
    assert main(["pack", "--out", str(out)]) == 0
    text = out.read_text()
    assert "DistilBERT (shipped): test PR-AUC 0.314 [0.284, 0.342]" in text
    assert "Review length only: test PR-AUC 0.291" in text
    assert "DistilBERT (shipped) is better than Review length only, difference +0.022 [+0.009, +0.036]" in text
    assert "random order would score PR-AUC 0.062" in text


def test_zip_refuses_the_repo_and_skips_local_sheets(ws, tmp_path, capsys):
    run_dir = handmade(ws, tmp_path)
    (run_dir / "figures" / "local").mkdir(parents=True, exist_ok=True)
    (run_dir / "figures" / "local" / "live_failures_random.png").write_bytes(b"real photo crops")
    inside = ROOT / "snapshop_evidence_test.zip"
    out = tmp_path / "never.md"
    assert run(ws, "pack", "--zip", str(inside), "--out", str(out), run_dir=run_dir) == 2
    assert not inside.exists() and not out.exists()
    assert "~/Desktop/snapshop_evidence.zip" in capsys.readouterr().err

    target = tmp_path / "evidence" / "snapshop_evidence.zip"
    assert run(ws, "pack", "--zip", str(target), run_dir=run_dir) == 0
    with zipfile.ZipFile(target) as z:
        names = z.namelist()
    assert names[0] == "key_numbers.md" and "live_comparison.png" in names
    assert not any("local" in n or "failures" in n for n in names)
