"""Stream B: offline tests for `train_reviews.py` (TICKET-B11, B12). Tiny synthetic splits in tmp_path.

The DistilBERT training tests need torch (`.venv-models`). They are skipped in `.venv` and CI, which are torch-free.
"""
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


def test_import_is_light():
    code = ("import sys, ml.src.train_reviews\n"
            "heavy = [m for m in ('pandas', 'sklearn', 'joblib', 'numpy', 'torch', 'transformers') if m in sys.modules]\n"
            "assert not heavy, heavy\n")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# distilbert: data selection and run size (no torch needed) ------------------------------------------------------------

def test_stack_set_is_about_a_tenth_of_products_and_disjoint():
    products = [f"B{i:06d}" for i in range(20_000)]
    df = pd.DataFrame({"parent_asin": products * 2})  # two reviews per product
    pool, stack = tr.split_stack(df)
    assert 0.09 < stack["parent_asin"].nunique() / len(products) < 0.11
    assert not set(pool["parent_asin"]) & set(stack["parent_asin"])
    assert len(pool) + len(stack) == len(df)
    assert stack.equals(tr.split_stack(df)[1])


def test_stratified_subset_keeps_the_mix():
    df = pd.DataFrame([{"category": c, "label": int(i % 4 == 0)} for c in "ABCD" for i in range(1000)])
    for n in (1000, 1003, 2222):
        sub = tr.stratified_subset(df, n)
        assert len(sub) == n
        for (_, label), size in sub.groupby(["category", "label"]).size().items():
            assert abs(size - n / 4 * (0.25 if label else 0.75)) <= 1
    assert len(tr.stratified_subset(df, 10_000)) == len(df)


def test_run_size_rule():
    pool = 54_000
    assert tr.choose_run_size(100, 1, pool) == {"epochs": 2, "n_finetune": pool}   # 2 x (9 + 4) min
    assert tr.choose_run_size(20, 1, pool) == {"epochs": 1, "n_finetune": pool}    # 45 + 4 min; 2 epochs don't fit
    assert tr.choose_run_size(10, 1, pool) == {"epochs": 1, "n_finetune": 33_000}  # 56 min x 600 rows/min = 33,600
    with pytest.raises(ValueError, match="stop and report"):
        tr.choose_run_size(4, 1, pool)                                             # 13,440 rows


def test_batches_cover_every_row_once():
    lengths = [random.Random(i).randint(3, 50) for i in range(1003)]
    batches = tr.make_batches(lengths, 4, seed=0)
    assert sorted(i for b in batches for i in b) == list(range(1003))
    assert len(batches) == 251 and batches == tr.make_batches(lengths, 4, seed=0)


# select and test ------------------------------------------------------------------------------------------------------

@pytest.fixture
def workspace(tmp_path):
    """Returns build(signal) -> run(command, *flags). `signal` is the only thing that tells helpful reviews apart."""
    import numpy as np

    def build(signal: str):
        rng = np.random.default_rng(0)
        data, bert_dir = tmp_path / "data", tmp_path / "bert"
        data.mkdir()
        (bert_dir / "best").mkdir(parents=True)
        (bert_dir / "best" / "model.safetensors").write_bytes(b"weights")
        (data / "test.parquet").write_bytes(b"not a parquet file")  # reading it would crash
        splits = {}
        for name, seed in (("train", 1), ("val", 2)):
            df = make_split(600, seed)
            if signal != "text":
                df["text"] = [" ".join(rng.choice(FILLER, 10)) for _ in range(len(df))]
            if signal == "length":
                df["word_count"] = 10 + 50 * df["label"]
            splits[name] = df
            df.to_parquet(data / f"{name}.parquet", index=False)
        for name, df in (("val", splits["val"]), ("stack", tr.split_stack(splits["train"])[1])):
            logit = rng.normal(size=len(df)) + (2 * df["label"] if signal == "distilbert" else 0)
            df[["parent_asin", "category", "label", "word_count"]].assign(logit=logit).to_parquet(
                bert_dir / f"{name}_preds.parquet", index=False)
        joblib.dump(tr.fit_tfidf_lr(splits["train"], splits["val"])[0], tmp_path / "tfidf.joblib")

        def run(command: str, *flags: str) -> int:
            paths = {"--data-dir": data, "--selection": tmp_path / "selection.json", "--distilbert-dir": bert_dir,
                     "--tfidf-model": tmp_path / "tfidf.joblib"}
            paths |= ({"--config-out": tmp_path / "config.json", "--test-metrics": tmp_path / "test.json"}
                      if command == "select" else
                      {"--metrics-out": tmp_path / "test.json", "--figure-out": tmp_path / "pr.png",
                       "--preds-out": tmp_path / "preds.parquet"})
            return tr.main([command, *(str(x) for pair in paths.items() for x in pair), *flags])

        return run

    return build


@pytest.mark.parametrize("signal, shipped", [
    ("length", "length_lr"),        # no text model beats length
    ("text", "tfidf_lr"),           # only TF-IDF does
    ("distilbert", "distilbert"),   # distilbert and distilbert_len tie: the simpler one ships
])
def test_select_applies_the_ship_rule(workspace, tmp_path, signal, shipped):
    assert workspace(signal)("select") == 0
    report = json.loads((tmp_path / "selection.json").read_text())
    config = json.loads((tmp_path / "config.json").read_text())
    assert report["shipped_model"] == config["shipped_model"] == shipped
    assert report["test_used"] is False and set(report["models"]) == set(tr.CANDIDATES)
    assert set(config["length_lr"]) == {"intercept", "coef"}
    if signal == "distilbert":
        assert all("qualifies" in step for step in report["decision"][1:3])
        low, high = report["between_text_models"]["distilbert_len - distilbert"]
        assert low <= 0 <= high


def test_bootstrap_resamples_whole_products():
    import numpy as np
    from sklearn.metrics import average_precision_score

    rng = np.random.default_rng(5)
    products, y, score = rng.integers(0, 20, 100), rng.integers(0, 2, 100), rng.random(100)
    got = tr.bootstrap_pr_auc(products, y, {"a": score, "b": score}, n=3)
    assert (got["a"] == got["b"]).all()  # paired: both models see the same resamples
    draws = np.random.default_rng(0)
    for value in got["a"]:
        rows = np.concatenate([np.flatnonzero(products == p) for p in draws.integers(0, 20, 20)])
        assert value == pytest.approx(average_precision_score(y[rows], score[rows]))


def test_test_command_needs_a_selection_and_runs_once(workspace, tmp_path, capsys):
    run = workspace("text")
    assert run("test", "--trust-k", "3") == 2
    assert "run `select` first" in capsys.readouterr().err
    assert run("select") == 0
    (tmp_path / "bert" / "best" / "model.safetensors").write_bytes(b"other weights")
    assert run("test", "--trust-k", "3") == 2
    assert "changed since" in capsys.readouterr().err
    (tmp_path / "test.json").write_text("{}")
    assert run("test", "--trust-k", "3") == 2
    assert "used only once" in capsys.readouterr().err
    assert run("select") == 2  # and the choice can't be redone afterwards


# replot: the PR-curve figure, from saved predictions ------------------------------------------------------------------

@pytest.fixture
def saved(tmp_path):
    """Fake saved test predictions, the selection and test results they belong to, and replot's flags."""
    import numpy as np
    from sklearn.metrics import average_precision_score

    pytest.importorskip("matplotlib")
    rng = np.random.default_rng(0)
    label = rng.integers(0, 2, 200)
    preds = pd.DataFrame({"label": label, **{name: label * k + rng.random(200)
                                            for k, name in enumerate(tr.PR_CURVES, start=1)}})
    preds.to_parquet(tmp_path / "preds.parquet", index=False)
    (tmp_path / "selection.json").write_text(json.dumps({"shipped_model": "distilbert"}))
    test = {name: {"pr_auc": average_precision_score(label, preds[name])} for name in tr.PR_CURVES}
    (tmp_path / "reviews.json").write_text(json.dumps({"test": test}))
    return preds, ["--preds", str(tmp_path / "preds.parquet"), "--selection", str(tmp_path / "selection.json"),
                   "--metrics", str(tmp_path / "reviews.json"), "--figure-out", str(tmp_path / "pr.png")]


def test_legend_marks_the_shipped_model(saved, tmp_path):
    labels = tr.plot_pr_curves(saved[0], tmp_path / "pr.png", "distilbert")
    assert [label.split(":")[0] for label in labels] == [
        "DistilBERT + length", "DistilBERT (shipped)", "TF-IDF + logistic regression", "Review length only", "Random order"]
    assert not any("shipped" in label for label in tr.plot_pr_curves(saved[0], tmp_path / "pr.png"))


def test_replot_only_redraws(saved, tmp_path, monkeypatch, capsys):
    def no_scoring(*args, **kwargs):
        raise AssertionError("replot must not score anything")

    for name in ("tokenize", "predict_logits", "candidate_scores", "score_table", "frozen_hashes"):
        monkeypatch.setattr(tr, name, no_scoring)
    read = []
    monkeypatch.setattr(pd, "read_parquet", lambda path, *a, **k: read.append(Path(path)) or saved[0])
    assert tr.main(["replot", *saved[1]]) == 0
    assert read == [tmp_path / "preds.parquet"]
    assert "redrawn from saved predictions; no scoring" in capsys.readouterr().out
    assert (tmp_path / "pr.png").stat().st_size > 0


@pytest.mark.parametrize("breaks", ["numbers", "parquet"])
def test_replot_stops_when_it_cant_match_the_results(saved, tmp_path, breaks, capsys):
    if breaks == "numbers":
        report = json.loads((tmp_path / "reviews.json").read_text())
        report["test"]["tfidf_lr"]["pr_auc"] += 0.01
        (tmp_path / "reviews.json").write_text(json.dumps(report))
    else:
        (tmp_path / "preds.parquet").unlink()
    assert tr.main(["replot", *saved[1]]) == 2
    assert ("don't match the test results" if breaks == "numbers" else "preds.parquet is missing") in capsys.readouterr().err
    assert not (tmp_path / "pr.png").exists()


# distilbert: training (torch only) ------------------------------------------------------------------------------------

@pytest.fixture
def bert(tmp_path):
    """Returns run(out, *flags) -> exit code. The model is a tiny random DistilBERT built here, not downloaded."""
    pytest.importorskip("torch", reason="torch is only installed in .venv-models")
    from transformers import BertTokenizer, DistilBertConfig, DistilBertForSequenceClassification

    tokens = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *dict.fromkeys(FILLER), "durability", "okay"]
    BertTokenizer(vocab={t: i for i, t in enumerate(tokens)}).save_pretrained(tmp_path / "tiny")
    DistilBertForSequenceClassification(DistilBertConfig(
        vocab_size=len(tokens), dim=16, hidden_dim=32, n_layers=1, n_heads=2, max_position_embeddings=32,
    )).save_pretrained(tmp_path / "tiny")
    data = tmp_path / "data"
    data.mkdir()
    make_split(40, seed=1).to_parquet(data / "train.parquet", index=False)
    make_split(40, seed=2).to_parquet(data / "val.parquet", index=False)
    (data / "test.parquet").write_bytes(b"not a parquet file")  # reading it would crash

    def run(out: str, *flags: str) -> int:
        return tr.main(["distilbert", "--data-dir", str(data), "--out-dir", str(tmp_path / out), "--metrics-out",
                        str(tmp_path / f"{out}.json"), "--model-name", str(tmp_path / "tiny"), "--max-length", "16",
                        "--batch-size", "8", "--n-finetune", "16", "--evals-per-epoch", "2", "--device", "cpu", *flags])

    return run


def test_distilbert_trains_and_writes_outputs(bert, tmp_path, capsys):
    assert bert("run") == 0
    assert capsys.readouterr().out.strip().splitlines()[-1].startswith("DONE best_step=")
    out = tmp_path / "run"
    assert (out / "best" / "config.json").is_file() and (out / "last" / "state.pt").is_file()
    train = pd.read_parquet(tmp_path / "data" / "train.parquet")
    stack = pd.read_parquet(out / "stack_preds.parquet")
    assert 0 < len(stack) == sum(map(tr.in_stack_set, train["parent_asin"]))
    for preds, n in ((stack, len(stack)), (pd.read_parquet(out / "val_preds.parquet"), 40)):
        assert list(preds.columns) == ["parent_asin", "category", "label", "word_count", "logit", "prob"]
        assert len(preds) == n and preds["prob"].between(0, 1).all()
    report = json.loads((tmp_path / "run.json").read_text())
    assert report["test_used"] is False
    assert [h["step"] for h in report["history"]] == [1, 2]
    assert report["val"]["pr_auc"] == pytest.approx(max(h["val_pr_auc"] for h in report["history"]))
    assert bert("run") == 1  # a finished run isn't silently overwritten


def test_resumed_run_matches_an_uninterrupted_one(bert, tmp_path, monkeypatch, capsys):
    assert bert("full") == 0
    save = tr._save_checkpoint

    def save_then_crash(folder, *args):
        save(folder, *args)
        if folder.name == "last":
            raise RuntimeError("power cut")

    monkeypatch.setattr(tr, "_save_checkpoint", save_then_crash)
    assert bert("cut") == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == "FAILED RuntimeError: power cut"
    monkeypatch.setattr(tr, "_save_checkpoint", save)
    assert bert("cut", "--resume", "--lr", "0.1") == 1  # different flags are refused
    assert bert("cut", "--resume") == 0

    full, cut = (json.loads((tmp_path / f"{name}.json").read_text()) for name in ("full", "cut"))
    assert [h["step"] for h in cut["history"]] == [1, 2]
    assert [h["train_loss"] for h in cut["history"]] == pytest.approx([h["train_loss"] for h in full["history"]])
    a, b = (pd.read_parquet(tmp_path / name / "val_preds.parquet")["logit"] for name in ("full", "cut"))
    assert a.tolist() == pytest.approx(b.tolist(), abs=1e-5)


def test_benchmark_saves_nothing(bert, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tr, "BENCHMARK_WARMUP_STEPS", 1)
    assert bert("bench", "--benchmark-steps", "1") == 0
    assert "samples_per_sec=" in capsys.readouterr().out
    assert not (tmp_path / "bench").exists() and not (tmp_path / "bench.json").exists()
