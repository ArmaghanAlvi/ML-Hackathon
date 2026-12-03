"""Tests for the C3 review scorer, `ml/inference/reviews.py` (Stream B). No network; torch only where stated."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ml.inference import reviews
from ml.inference.reviews import active_tier, length_score, score_reviews

ROOT = Path(__file__).resolve().parents[2]
TEXTS = ["", "short", "word " * 50, "word " * 500]

NO_TORCH = """
import sys
attempts = []
class NoTorch:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("torch", "transformers"):
            attempts.append(name)
            raise ImportError(name)
sys.meta_path.insert(0, NoTorch())
from ml.inference.reviews import active_tier, score_reviews
assert len(score_reviews(["a b c", ""])) == 2
assert active_tier() == "length_lr"
assert "torch" not in sys.modules
print(len(attempts))
"""


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Every test chooses the scorer again, whatever the developer's environment says."""
    monkeypatch.delenv("REVIEWS_BACKEND", raising=False)
    monkeypatch.delenv("REVIEWS_MODEL_DIR", raising=False)
    reviews._load.cache_clear()
    yield
    reviews._load.cache_clear()


def test_length_and_range() -> None:
    out = score_reviews(TEXTS)
    assert len(out) == len(TEXTS)
    assert all(isinstance(v, float) and 0.0 <= v <= 1.0 for v in out)
    assert out == sorted(out) and len(set(out)) == len(out)  # longer reviews score higher, in the order given


def test_empty_input() -> None:
    assert score_reviews([]) == []


def test_empty_reviews_score_like_zero_words() -> None:
    assert len(set(score_reviews(["", " \n", None]))) == 1


def test_length_score_values() -> None:
    assert length_score(["", "one two three", " ".join(["w"] * 150)]) == [0.0, 0.03, 1.0]


@pytest.mark.parametrize("asked_for_distilbert", [False, True])
def test_without_torch_it_uses_length_lr(asked_for_distilbert) -> None:
    """In a new process where torch can't be imported. By default, nothing even tries to import it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("REVIEWS_")}
    env["PYTHONPATH"] = str(ROOT)
    if asked_for_distilbert:
        env.update(REVIEWS_BACKEND="distilbert", REVIEWS_MODEL_DIR="ml")  # any folder that exists
    result = subprocess.run([sys.executable, "-c", NO_TORCH], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (int(result.stdout) > 0) == asked_for_distilbert


def test_missing_weights_fall_back(monkeypatch, tmp_path, caplog) -> None:
    default = score_reviews(TEXTS)
    reviews._load.cache_clear()
    monkeypatch.setenv("REVIEWS_BACKEND", "distilbert")
    monkeypatch.setenv("REVIEWS_MODEL_DIR", str(tmp_path / "nothing"))
    assert score_reviews(TEXTS) == default and active_tier() == "length_lr"
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1  # not one per call


@pytest.mark.parametrize("content", [None, "{not json", "{}", '{"length_lr": {"intercept": "x", "coef": 1}}'])
def test_bad_config_falls_back_to_the_stub(monkeypatch, tmp_path, content) -> None:
    path = tmp_path / "reviews_model.json"
    if content is not None:
        path.write_text(content)
    monkeypatch.setattr(reviews, "CONFIG_PATH", path)
    texts = [*TEXTS, None]
    assert score_reviews(texts) == length_score(texts)
    assert active_tier() == "stub"


def test_default_folder_is_relative_to_the_repo(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError) as error:
        reviews._distilbert({"distilbert_dir_default": "ml/no-such-model"}, length_score)
    assert error.value.args[0] == ROOT / "ml" / "no-such-model"


def test_length_lr_matches_sklearn() -> None:
    np = pytest.importorskip("numpy")
    linear_model = pytest.importorskip("sklearn.linear_model")
    config = json.loads(reviews.CONFIG_PATH.read_text())["length_lr"]
    model = linear_model.LogisticRegression()
    model.classes_ = np.array([0, 1])
    model.intercept_, model.coef_ = np.array([config["intercept"]]), np.array([[config["coef"]]])
    words = [0, 1, 7, 40, 300, 5000]
    expected = model.predict_proba(np.log1p(np.array(words, dtype=float)).reshape(-1, 1))[:, 1]
    assert score_reviews(["w " * n for n in words]) == pytest.approx(expected.tolist(), abs=1e-9)


def test_word_count_matches_the_training_data() -> None:
    from ml.src.reviews_prepare import clean_text

    texts = ["", "one", "Great product!!", "well-made, sturdy; 5/5", "  spaces   and\ttabs\nand lines ", "a 12oz mug",
             "très bon café", "とても良い 製品", "love it 😍 😍", "non breaking space"]
    assert [reviews._word_count(t) for t in texts] == [len(clean_text(t).split()) for t in texts]


def test_distilbert_is_used_when_asked_for(monkeypatch, tmp_path) -> None:
    pytest.importorskip("torch", reason="torch is only installed in .venv-models")
    from transformers import BertTokenizer, DistilBertConfig, DistilBertForSequenceClassification

    tokens = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", "word", "short"]
    BertTokenizer(vocab={t: i for i, t in enumerate(tokens)}).save_pretrained(tmp_path)
    DistilBertForSequenceClassification(DistilBertConfig(
        vocab_size=len(tokens), dim=16, hidden_dim=32, n_layers=1, n_heads=2, max_position_embeddings=256,
    )).save_pretrained(tmp_path)
    monkeypatch.setenv("REVIEWS_MODEL_DIR", str(tmp_path))
    default = score_reviews(TEXTS)
    assert active_tier() == "length_lr"  # torch is installed, but nobody asked for DistilBERT

    reviews._load.cache_clear()
    monkeypatch.setenv("REVIEWS_BACKEND", "distilbert")
    out = score_reviews(TEXTS * 10)  # more than one batch
    assert active_tier() == "shipped"
    assert all(0.0 <= v <= 1.0 for v in out)
    assert out[0] == default[0] and out[1] != default[1]  # empty reviews keep the length score
    assert out[:4] == pytest.approx(out[-4:], abs=1e-5)
