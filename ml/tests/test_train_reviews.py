"""Stream B: offline tests for `train_reviews.py` (TICKET-B11). Tiny synthetic splits in tmp_path."""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyarrow")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")
joblib = pytest.importorskip("joblib")

from ml.src import train_reviews as tr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FILLER = "this product arrived on time and it works fine for my kitchen desk phone bag".split()


def make_split(n: int, seed: int):
    """Half the rows are helpful and contain "durability"; the length is random, so it carries no signal."""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        label = i % 2
        words = [rng.choice(FILLER) for _ in range(rng.randint(5, 30))]
        words[rng.randrange(len(words))] = "durability" if label else "okay"
        rows.append({"text": " ".join(words), "label": label, "parent_asin": f"P{seed}-{i}",
                     "category": "CatA" if i % 4 < 2 else "CatB", "rating": 4.0, "word_count": len(words),
                     "timestamp_ms": 0, "helpful_vote": 3 * label})
    return pd.DataFrame(rows)


@pytest.fixture
def result(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    make_split(200, seed=1).to_parquet(data / "train.parquet", index=False)
    make_split(80, seed=2).to_parquet(data / "val.parquet", index=False)
    (data / "test.parquet").write_bytes(b"not a parquet file")  # reading it would crash
    metrics, model = tmp_path / "metrics" / "val.json", tmp_path / "models" / "m.joblib"
    code = tr.main(["baselines", "--data-dir", str(data), "--metrics-out", str(metrics), "--model-out", str(model)])
    assert code == 0
    return json.loads(metrics.read_text()), model


def test_baselines_report(result):
    report, _ = result
    assert report["split"] == "val" and report["test_used"] is False
    models = report["models"]
    assert set(models) == {"length_raw", "length_stub", "tfidf_lr"}
    assert models["tfidf_lr"]["pr_auc"] > models["length_raw"]["pr_auc"]
    assert [g["C"] for g in models["tfidf_lr"]["c_grid"]] == list(tr.C_GRID)
    grid = {g["C"]: g["pr_auc"] for g in models["tfidf_lr"]["c_grid"]}
    assert models["tfidf_lr"]["best_C"] == min(c for c in grid if grid[c] == max(grid.values()))  # ties: smaller C
    assert models["tfidf_lr"]["top_features"]["positive"][0]["feature"] == "durability"
    assert models["tfidf_lr"]["top_features"]["negative"][0]["feature"] == "okay"
    for m in models.values():
        assert set(m["per_category"]) == {"CatA", "CatB"}
        assert sum(map(sum, m["confusion_matrix"])) == 80


def test_saved_model_loads_and_predicts(result):
    _, path = result
    scores = joblib.load(path).predict_proba(["great durability", "okay"])[:, 1]
    assert scores[0] > scores[1]


def test_threshold_matches_brute_force():
    from sklearn.metrics import f1_score

    rng = random.Random(0)
    for _ in range(20):
        y = [1, 0] + [int(rng.random() < 0.3) for _ in range(40)]
        scores = [rng.randint(0, 8) / 8 + 0.3 * label for label in y]  # many ties
        f1 = {t: f1_score(y, [int(s >= t) for s in scores], average="macro") for t in set(scores)}
        assert f1[tr.best_macro_f1_threshold(y, scores)] == pytest.approx(max(f1.values()))


def test_missing_data_fails_clearly(tmp_path, capsys):
    assert tr.main(["baselines", "--data-dir", str(tmp_path)]) == 2
    assert "train.parquet" in capsys.readouterr().err


def test_distilbert_is_still_a_stub():
    with pytest.raises(NotImplementedError, match="TODO: Stage 4c"):
        tr.main(["distilbert"])


def test_import_is_light():
    code = ("import sys, ml.src.train_reviews\n"
            "heavy = [m for m in ('pandas', 'sklearn', 'joblib', 'numpy', 'torch') if m in sys.modules]\n"
            "assert not heavy, heavy\n")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
