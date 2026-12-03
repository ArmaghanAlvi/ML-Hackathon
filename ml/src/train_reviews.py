"""train_reviews.py

Owner: Stream B · Roadmap: Stage 7b / 7c (team roadmap) · Stream B plan: `baselines` = Stage 4b, `distilbert` = Stage 4c
Purpose: train and compare the review-helpfulness models. Run `reviews_prepare.py prepare` first.

baselines (Stage 4b, validation only)
    Scores three baselines on the validation split:

    * `length_raw`: the review's word count.
    * `length_stub`: `length_score` from the C3 module (`ml/inference/reviews.py`), exactly the shipped stub.
    * `tfidf_lr`: TF-IDF (fit on TRAIN only) + logistic regression, with C picked by validation PR-AUC.

    Inputs:  {data-dir}/train.parquet and {data-dir}/val.parquet. The held-out split is never opened.
    Outputs: ml/artifacts/metrics/reviews_val.json (committed) and ml/artifacts/models/reviews_tfidf_lr.joblib
             (gitignored).

    Example:
        python ml/src/train_reviews.py baselines

distilbert (Stage 4c)
    STUB: not implemented yet. Will fine-tune DistilBERT (1-2 epochs, Colab) and push it to the HF Hub.

pandas, scikit-learn and joblib are imported lazily, so importing this module does no heavy work.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
C_GRID = (0.1, 0.3, 1, 3, 10)  # ascending: on a PR-AUC tie the smaller C wins
TFIDF_PARAMS = {"ngram_range": (1, 2), "min_df": 3, "max_features": 200_000, "sublinear_tf": True,
                "strip_accents": "unicode"}
LR_PARAMS = {"class_weight": "balanced", "max_iter": 2000, "solver": "liblinear"}
TOP_FEATURES = 20


def best_macro_f1_threshold(y, scores) -> float:
    """The score cutoff (predict helpful when score >= cutoff) with the highest macro-F1. Ties: the higher cutoff."""
    import numpy as np

    y, scores = np.asarray(y), np.asarray(scores, dtype=float)
    order = np.argsort(-scores, kind="stable")
    ranked = scores[order]
    last_of_tie = np.append(ranked[1:] != ranked[:-1], True)  # equal scores can't be separated by a cutoff
    tp = np.cumsum(y[order])[last_of_tie]
    predicted_pos = np.arange(1, len(y) + 1)[last_of_tie]
    n, n_pos = len(y), y.sum()
    tn = (n - n_pos) - (predicted_pos - tp)
    f1_pos = 2 * tp / (predicted_pos + n_pos)
    f1_neg = 2 * tn / np.maximum((n - predicted_pos) + (n - n_pos), 1)
    return float(ranked[last_of_tie][np.argmax(f1_pos + f1_neg)])


def evaluate(y, scores, categories) -> dict:
    """PR-AUC (primary), ROC-AUC, and macro-F1 at the cutoff that maximizes it, pooled and per category."""
    import numpy as np
    from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score, precision_score, recall_score,
                                 roc_auc_score)

    y, scores, categories = np.asarray(y), np.asarray(scores, dtype=float), np.asarray(categories)
    threshold = best_macro_f1_threshold(y, scores)
    pred = (scores >= threshold).astype(int)

    def core(mask) -> dict:
        return {
            "n": int(mask.sum()),
            "prevalence": float(y[mask].mean()),
            "pr_auc": float(average_precision_score(y[mask], scores[mask])),
            "roc_auc": float(roc_auc_score(y[mask], scores[mask])),
            "macro_f1": float(f1_score(y[mask], pred[mask], average="macro")),
        }

    return {
        **core(np.ones(len(y), dtype=bool)),
        "threshold": threshold,
        "precision_helpful": float(precision_score(y, pred, zero_division=0)),
        "recall_helpful": float(recall_score(y, pred, zero_division=0)),
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
        # macro_f1 here uses the pooled cutoff above, not one tuned per category.
        "per_category": {str(c): core(categories == c) for c in sorted(set(categories))},
    }


def fit_tfidf_lr(train, val):
    """Fit on train for every C, pick C by val PR-AUC. Returns (pipeline, best C, grid table)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score, roc_auc_score
    from sklearn.pipeline import Pipeline

    vectorizer = TfidfVectorizer(**TFIDF_PARAMS)
    x_train = vectorizer.fit_transform(train["text"])  # train texts only
    x_val = vectorizer.transform(val["text"])
    best, grid = None, []
    for c in C_GRID:
        model = LogisticRegression(C=c, **LR_PARAMS).fit(x_train, train["label"])
        scores = model.predict_proba(x_val)[:, 1]
        pr_auc = float(average_precision_score(val["label"], scores))
        grid.append({"C": c, "pr_auc": pr_auc, "roc_auc": float(roc_auc_score(val["label"], scores))})
        if best is None or pr_auc > best[0]:
            best = (pr_auc, c, model)
    _, best_c, model = best
    return Pipeline([("tfidf", vectorizer), ("lr", model)]), best_c, grid


def top_features(pipeline) -> dict:
    """The TF-IDF features that push the score most towards helpful (positive) and not helpful (negative)."""
    names = pipeline.named_steps["tfidf"].get_feature_names_out()
    coef = pipeline.named_steps["lr"].coef_[0]
    order = coef.argsort()

    def rows(indices) -> list[dict]:
        return [{"feature": str(names[i]), "coef": float(coef[i])} for i in indices]

    return {"positive": rows(order[::-1][:TOP_FEATURES]), "negative": rows(order[:TOP_FEATURES])}


def baselines(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    paths = {split: data_dir / f"{split}.parquet" for split in ("train", "val")}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        print("ERROR: missing file(s), run `reviews_prepare.py prepare` first: " + ", ".join(missing), file=sys.stderr)
        return 2

    import joblib
    import pandas as pd
    import sklearn

    if str(ROOT) not in sys.path:  # so `python ml/src/train_reviews.py` finds the `ml` package
        sys.path.insert(0, str(ROOT))
    from ml.inference.reviews import length_score

    train, val = pd.read_parquet(paths["train"]), pd.read_parquet(paths["val"])
    pipeline, best_c, grid = fit_tfidf_lr(train, val)
    scores = {
        "length_raw": val["word_count"],
        "length_stub": length_score(val["text"].tolist()),
        "tfidf_lr": pipeline.predict_proba(val["text"])[:, 1],
    }
    models = {name: evaluate(val["label"], s, val["category"]) for name, s in scores.items()}
    models["tfidf_lr"].update(best_C=best_c, c_grid=grid, n_features=len(pipeline.named_steps["tfidf"].vocabulary_),
                              top_features=top_features(pipeline))

    report = {
        "split": "val",
        "test_used": False,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": {
            **{k: v for k, v in vars(args).items() if k not in ("func", "command")},
            "tfidf": TFIDF_PARAMS, "logistic_regression": LR_PARAMS, "c_grid": C_GRID,
            "sklearn_version": sklearn.__version__,  # the joblib file should be loaded with the same version
        },
        "n_train": len(train),
        "n_val": len(val),
        "val_prevalence": float(val["label"].mean()),
        "models": models,
    }
    model_out, metrics_out = Path(args.model_out), Path(args.metrics_out)
    model_out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, model_out)
    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = metrics_out.with_name(metrics_out.name + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, metrics_out)
    _print_report(report)
    return 0


def _print_report(report: dict) -> None:
    print(f"validation: n={report['n_val']:,}, prevalence={report['val_prevalence']:.2%} "
          f"(a random model's PR-AUC); macro-F1 uses each model's best pooled cutoff")
    print(f"{'model':<12} {'category':<28} {'PR-AUC':>7} {'ROC-AUC':>8} {'macro-F1':>9}")
    for name, m in report["models"].items():
        for category, row in {"pooled": m, **m["per_category"]}.items():
            print(f"{name:<12} {category:<28} {row['pr_auc']:>7.4f} {row['roc_auc']:>8.4f} {row['macro_f1']:>9.4f}")
    tfidf = report["models"]["tfidf_lr"]
    print("C grid (val PR-AUC): " + ", ".join(f"{g['C']}: {g['pr_auc']:.4f}" for g in tfidf["c_grid"])
          + f" -> C={tfidf['best_C']}")


def distilbert(args: argparse.Namespace) -> int:
    raise NotImplementedError("TODO: Stage 4c")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="train_reviews.py", description="Train the review-helpfulness models.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("baselines", help="Length and TF-IDF baselines, scored on validation only (Stage 4b).")
    b.add_argument("--data-dir", default="ml/data/reviews", help="Folder with the split files (default: %(default)s)")
    b.add_argument("--metrics-out", default="ml/artifacts/metrics/reviews_val.json", help="(default: %(default)s)")
    b.add_argument("--model-out", default="ml/artifacts/models/reviews_tfidf_lr.joblib", help="(default: %(default)s)")
    b.set_defaults(func=baselines)

    d = sub.add_parser("distilbert", help="STUB: fine-tune DistilBERT (Stage 4c).")
    d.add_argument("--epochs", type=int, default=1, help="Epochs (default: %(default)s)")
    d.set_defaults(func=distilbert)
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
