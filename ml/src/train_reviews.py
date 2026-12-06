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
    Fine-tunes `distilbert-base-uncased` on the train split and keeps the checkpoint with the best validation
    PR-AUC. Needs torch and transformers (`.venv-models`, not the torch-free `.venv`).

    * About 10% of train products (`in_stack_set`) are held out from fine-tuning AND from checkpoint selection, so
      a combiner of the model's score and the review length can later be fit on reviews the model never saw.
    * Validation runs `--evals-per-epoch` times per epoch, the last one at the end of the epoch.
    * `--benchmark-steps N` only times N training steps and one validation pass, and prints which run size fits in
      60 minutes (`choose_run_size`). `--resume` continues from the last evaluation, with the same flags.

    Inputs:  {data-dir}/train.parquet and {data-dir}/val.parquet. The held-out split is never opened.
    Outputs: {out-dir}/{best,last}/, {out-dir}/{val,stack}_preds.parquet (gitignored) and
             ml/artifacts/metrics/reviews_distilbert_val.json (committed). The last line printed is `DONE ...` or
             `FAILED ...`.

    Example:
        .venv-models/bin/python ml/src/train_reviews.py distilbert --epochs 1

select (Stage 4d, validation only)
    Adds the last two candidates (`length_lr`, `distilbert_len`) and applies the ship rule that was written down before
    any DistilBERT result (docs/notes/stream-b.md, Log, 2026-12-02). The held-out split is never opened.

    Outputs: ml/artifacts/metrics/reviews_selection.json and ml/inference/reviews_model.json (both committed).

    Example:
        .venv-models/bin/python ml/src/train_reviews.py select

test (Stage 4e, runs ONCE)
    Scores the held-out test split with every candidate, at the thresholds chosen on validation. Refuses to run before
    `select`, if a frozen model file changed since, or if the test results already exist. There is no override.

    Outputs: ml/artifacts/metrics/reviews.json, ml/artifacts/figures/reviews_pr_curves.png (committed) and
             ml/artifacts/models/reviews_test_preds.parquet (gitignored).

    Example:
        .venv-models/bin/python ml/src/train_reviews.py test --trust-k 3

replot (no scoring)
    Redraws the PR-curve figure from the saved test predictions, with the shipped model marked in the legend. It
    reads only the predictions parquet and the two metrics files: never test.parquet, a model or a tokenizer. It stops
    if the PR-AUC values it computes differ from reviews.json.

    Example:
        python ml/src/train_reviews.py replot

pandas, scikit-learn, joblib, torch, transformers and matplotlib are imported lazily, so importing this module does no heavy work.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
C_GRID = (0.1, 0.3, 1, 3, 10)  # ascending: on a PR-AUC tie the smaller C wins
TFIDF_PARAMS = {"ngram_range": (1, 2), "min_df": 3, "max_features": 200_000, "sublinear_tf": True,
                "strip_accents": "unicode"}
LR_PARAMS = {"class_weight": "balanced", "max_iter": 2000, "solver": "liblinear"}
TOP_FEATURES = 20

# distilbert (Stage 4c)
WEIGHT_DECAY = 0.01
WARMUP_FRACTION = 0.06
EVAL_BATCH_SIZE = 64
BUCKET_BATCHES = 100          # batches per length-sorted chunk
PAD_MULTIPLE = 16             # few distinct batch widths: MPS compiles a new graph for each one
BENCHMARK_WARMUP_STEPS = 5
BUDGET_MIN = 60
MIN_FINETUNE = 15_000

# select / test (Stages 4d, 4e)
TEXT_MODELS = ("tfidf_lr", "distilbert", "distilbert_len")  # simplest first: ties go to the simpler model
CANDIDATES = ("length_lr", *TEXT_MODELS)
N_RESAMPLES = 1000
SHIP_RULE = ("Highest val PR-AUC wins, but a text model ships only if the paired bootstrap 95% interval of "
             "[its PR-AUC - length_lr PR-AUC] is above 0; otherwise length_lr ships. If the interval between two "
             "qualifying text models includes 0, the simpler one ships (tfidf_lr < distilbert < distilbert_len).")
K_GRID = (0.5, 1, 2, 3)
N_REVIEWS_GRID = (3, 5, 10, 20)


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


def evaluate(y, scores, categories, threshold: float | None = None) -> dict:
    """PR-AUC (primary), ROC-AUC and macro-F1, pooled and per category.

    Without a `threshold`, macro-F1 uses the cutoff that maximizes it (validation only).
    """
    import numpy as np
    from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score, precision_score, recall_score,
                                 roc_auc_score)

    y, scores, categories = np.asarray(y), np.asarray(scores, dtype=float), np.asarray(categories)
    threshold = best_macro_f1_threshold(y, scores) if threshold is None else threshold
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


# --------------------------------------------------------------------------- distilbert

def in_stack_set(parent_asin: str) -> bool:
    """About 10% of products, independent of the train/val/test hash in reviews_prepare.py."""
    return int(hashlib.sha256(("stack:" + parent_asin).encode()).hexdigest(), 16) % 10 == 0


def split_stack(train):
    """Split the train rows by product into (fine-tuning pool, stack set)."""
    import numpy as np

    stack = np.array([in_stack_set(p) for p in train["parent_asin"]], dtype=bool)
    return train[~stack].reset_index(drop=True), train[stack].reset_index(drop=True)


def stratified_subset(df, n: int, seed: int = 0):
    """`n` rows with the same category x label mix as `df` (within one row per cell)."""
    import pandas as pd

    if n >= len(df):
        return df
    cells = [g for _, g in df.groupby(["category", "label"], sort=True)]
    exact = [len(g) * n / len(df) for g in cells]
    take = [int(x) for x in exact]
    by_remainder = sorted(range(len(cells)), key=lambda i: take[i] - exact[i])  # largest remainder first
    for i in by_remainder[:n - sum(take)]:
        take[i] += 1
    return pd.concat([g.sample(n=k, random_state=seed) for g, k in zip(cells, take)]).reset_index(drop=True)


def choose_run_size(samples_per_sec: float, val_pass_min: float, n_pool: int, evals_per_epoch: int = 4) -> dict:
    """The largest run that fits in BUDGET_MIN: 2 epochs on the full pool, else 1 epoch, else 1 epoch on a subset."""
    for epochs in (2, 1):
        minutes = epochs * (n_pool / samples_per_sec / 60 + evals_per_epoch * val_pass_min)
        if minutes <= BUDGET_MIN:
            return {"epochs": epochs, "n_finetune": n_pool}
    n = int((BUDGET_MIN - evals_per_epoch * val_pass_min) * 60 * samples_per_sec // 1000) * 1000
    if n < MIN_FINETUNE:
        raise ValueError(f"only {n:,} rows fit in {BUDGET_MIN} min (minimum {MIN_FINETUNE:,}): stop and report")
    return {"epochs": 1, "n_finetune": n}


def make_batches(lengths: list[int], batch_size: int, seed: int) -> list[list[int]]:
    """Shuffled batches of row indices with similar lengths, so there is little padding."""
    rng = random.Random(seed)
    rows = list(range(len(lengths)))
    rng.shuffle(rows)
    batches = []
    for start in range(0, len(rows), BUCKET_BATCHES * batch_size):
        chunk = sorted(rows[start:start + BUCKET_BATCHES * batch_size], key=lengths.__getitem__)
        batches += [chunk[i:i + batch_size] for i in range(0, len(chunk), batch_size)]
    rng.shuffle(batches)
    return batches


def tokenize(tokenizer, texts, max_length: int) -> tuple[list[list[int]], float]:
    """Token ids per text, keeping the first `max_length` tokens, and the share of texts that were cut."""
    ids = tokenizer(list(texts), add_special_tokens=False, verbose=False)["input_ids"]
    room = max_length - 2  # [CLS] and [SEP]
    cut = sum(len(x) > room for x in ids) / len(ids)
    return [[tokenizer.cls_token_id, *x[:room], tokenizer.sep_token_id] for x in ids], cut


def _collate(ids: list[list[int]], pad_id: int, device: str) -> dict:
    import torch

    width = -(-max(map(len, ids)) // PAD_MULTIPLE) * PAD_MULTIPLE
    input_ids = torch.tensor([x + [pad_id] * (width - len(x)) for x in ids])
    mask = torch.tensor([[1] * len(x) + [0] * (width - len(x)) for x in ids])
    return {"input_ids": input_ids.to(device), "attention_mask": mask.to(device)}


def predict_logits(model, ids: list[list[int]], pad_id: int, device: str):
    """Logit of P(helpful) per text, in the order of `ids`."""
    import numpy as np
    import torch

    model.eval()
    out = np.empty(len(ids), dtype="float64")
    order = sorted(range(len(ids)), key=lambda i: len(ids[i]))
    with torch.no_grad():
        for start in range(0, len(order), EVAL_BATCH_SIZE):
            rows = order[start:start + EVAL_BATCH_SIZE]
            logits = model(**_collate([ids[i] for i in rows], pad_id, device)).logits.cpu()
            out[rows] = (logits[:, 1] - logits[:, 0]).numpy()
    if not np.isfinite(out).all():
        raise FloatingPointError("the model produced NaN or infinite scores")
    return out


def _save_checkpoint(folder: Path, model, tokenizer, state: dict | None = None) -> None:
    """Write to a temp folder first, so a crash while saving can't leave a half-written checkpoint."""
    import torch

    tmp = folder.with_name(folder.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    model.save_pretrained(tmp)
    tokenizer.save_pretrained(tmp)
    if state is not None:
        torch.save(state, tmp / "state.pt")
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)


def distilbert(args: argparse.Namespace) -> int:
    try:
        _distilbert(args)
    except Exception as exc:
        traceback.print_exc()
        print(f"FAILED {type(exc).__name__}: {exc}", flush=True)
        return 1
    return 0


def _distilbert(args: argparse.Namespace) -> None:
    import numpy as np
    import pandas as pd
    import torch
    import transformers
    from sklearn.metrics import average_precision_score, roc_auc_score
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

    out_dir, device = Path(args.out_dir), args.device
    best_dir, last_dir = out_dir / "best", out_dir / "last"
    if args.resume and not last_dir.is_dir():
        raise FileNotFoundError(f"nothing to resume in {last_dir}: run again without --resume")
    if not args.resume and not args.benchmark_steps and last_dir.is_dir():
        raise FileExistsError(f"{last_dir} already holds a run: pass --resume, or delete {out_dir} to start over")

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    # Data. Stack rows are never trained on and never used to pick a checkpoint.
    data_dir = Path(args.data_dir)
    train, val = (pd.read_parquet(data_dir / f"{split}.parquet") for split in ("train", "val"))
    pool, stack = split_stack(train)
    finetune = stratified_subset(pool, args.n_finetune or len(pool))

    source = str(last_dir) if args.resume else args.model_name
    tokenizer = AutoTokenizer.from_pretrained(source)
    model = AutoModelForSequenceClassification.from_pretrained(source, num_labels=2, dtype=torch.float32).to(device)
    pad_id = tokenizer.pad_token_id
    train_ids, _ = tokenize(tokenizer, finetune["text"], args.max_length)
    val_ids, val_cut = tokenize(tokenizer, val["text"], args.max_length)
    lengths = [len(x) for x in train_ids]
    labels = torch.tensor(finetune["label"].to_numpy(), dtype=torch.long)

    steps_per_epoch = len(make_batches(lengths, args.batch_size, args.seed))
    total_steps = steps_per_epoch * args.epochs
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=WEIGHT_DECAY)
    scheduler = get_linear_schedule_with_warmup(optimizer, round(WARMUP_FRACTION * total_steps), total_steps)

    def train_step(rows: list[int]):
        model.train()
        batch = _collate([train_ids[i] for i in rows], pad_id, device)
        loss = torch.nn.functional.cross_entropy(model(**batch).logits, labels[rows].to(device))
        loss.backward()
        optimizer.step()
        scheduler.step()
        optimizer.zero_grad()
        return loss.item()  # also waits for the GPU, so timings are real

    if args.benchmark_steps:
        _benchmark(args, train_step, make_batches(lengths, args.batch_size, args.seed), len(pool),
                   lambda: predict_logits(model, val_ids, pad_id, device))
        return

    config = {k: v for k, v in vars(args).items() if k not in ("func", "command", "resume", "benchmark_steps")}
    config.update(n_finetune=len(finetune), n_stack=len(stack), steps_per_epoch=steps_per_epoch,
                  total_steps=total_steps, weight_decay=WEIGHT_DECAY, warmup_fraction=WARMUP_FRACTION,
                  eval_batch_size=EVAL_BATCH_SIZE, optimizer="AdamW", loss="cross_entropy", precision="fp32")
    step, history, best, minutes_before = 0, [], {"step": None, "val_pr_auc": -1.0}, 0.0
    if args.resume:
        state = torch.load(last_dir / "state.pt", map_location="cpu", weights_only=True)
        changed = sorted(k for k in config if config[k] != state["config"].get(k))
        if changed:
            raise ValueError(f"--resume needs the same flags as the first run; these changed: {changed}")
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        step, history, best, minutes_before = (state[k] for k in ("step", "history", "best", "elapsed_min"))
        torch.set_rng_state(state["rng_cpu"])
        if device == "mps":
            torch.mps.set_rng_state(state["rng_mps"])
    start = time.monotonic()

    def elapsed() -> float:
        return minutes_before + (time.monotonic() - start) / 60

    print(f"fine-tuning on {len(finetune):,} rows, stack set {len(stack):,}, val {len(val):,}; "
          f"{args.epochs} epoch(s), {total_steps:,} steps, device {device}, starting at step {step}", flush=True)
    eval_steps = {round(steps_per_epoch * (e + k / args.evals_per_epoch))
                  for e in range(args.epochs) for k in range(1, args.evals_per_epoch + 1)}
    losses: list[float] = []
    for epoch in range(step // steps_per_epoch, args.epochs):
        batches = make_batches(lengths, args.batch_size, args.seed + epoch)
        for rows in batches[step - epoch * steps_per_epoch:]:
            losses.append(train_step(rows))
            step += 1
            if step % 100 == 0:
                print(f"  step {step}/{total_steps} loss={np.mean(losses[-100:]):.4f} elapsed_min={elapsed():.1f}",
                      flush=True)
            if step not in eval_steps:
                continue
            logits = predict_logits(model, val_ids, pad_id, device)
            row = {"step": step, "epoch": round(step / steps_per_epoch, 3), "train_loss": float(np.mean(losses)),
                   "val_pr_auc": float(average_precision_score(val["label"], logits)),
                   "val_roc_auc": float(roc_auc_score(val["label"], logits)), "elapsed_min": round(elapsed(), 2)}
            history.append(row)
            losses.clear()
            print("EVAL " + " ".join(f"{k}={v:.4f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()),
                  flush=True)
            if row["val_pr_auc"] > best["val_pr_auc"]:
                best = {"step": step, "val_pr_auc": row["val_pr_auc"]}
                _save_checkpoint(best_dir, model, tokenizer)
            _save_checkpoint(last_dir, model, tokenizer, {
                "config": config, "step": step, "history": history, "best": best, "elapsed_min": elapsed(),
                "optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
                "rng_cpu": torch.get_rng_state(), "rng_mps": torch.mps.get_rng_state() if device == "mps" else None,
            })

    # Final predictions, from the best checkpoint.
    model = AutoModelForSequenceClassification.from_pretrained(best_dir, dtype=torch.float32).to(device)
    stack_ids, _ = tokenize(tokenizer, stack["text"], args.max_length)
    preds = {}
    for name, df, ids in (("val", val, val_ids), ("stack", stack, stack_ids)):
        logit = predict_logits(model, ids, pad_id, device)
        preds[name] = df[["parent_asin", "category", "label", "word_count"]].assign(
            logit=logit, prob=1 / (1 + np.exp(-logit)))
        preds[name].to_parquet(out_dir / f"{name}_preds.parquet", index=False)
    final = evaluate(val["label"], preds["val"]["prob"], val["category"])
    _, train_cut = tokenize(tokenizer, train["text"], args.max_length)
    report = {
        "split": "val",
        "test_used": False,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": config,
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
        "minutes": round(elapsed(), 1),
        "truncated_share": {"train": train_cut, "val": val_cut},
        "history": history,
        "best_step": best["step"],
        "val": final,
    }
    metrics_out = Path(args.metrics_out)
    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = metrics_out.with_name(metrics_out.name + ".tmp")
    tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, metrics_out)
    print(f"DONE best_step={best['step']} best_val_pr_auc={final['pr_auc']:.4f}", flush=True)


def _benchmark(args: argparse.Namespace, train_step, batches: list[list[int]], n_pool: int, val_pass) -> None:
    for rows in batches[:BENCHMARK_WARMUP_STEPS]:
        train_step(rows)
    timed = batches[BENCHMARK_WARMUP_STEPS:BENCHMARK_WARMUP_STEPS + args.benchmark_steps]
    start = time.monotonic()
    for rows in timed:
        train_step(rows)
    samples_per_sec = sum(map(len, timed)) / (time.monotonic() - start)
    start = time.monotonic()
    val_pass()
    val_min = (time.monotonic() - start) / 60
    epoch_min = n_pool / samples_per_sec / 60
    print(f"samples_per_sec={samples_per_sec:.1f} pool={n_pool:,} train_min_1_epoch={epoch_min:.1f} "
          f"train_min_2_epochs={2 * epoch_min:.1f} val_pass_min={val_min:.2f}")
    print(f"run size: {choose_run_size(samples_per_sec, val_min, n_pool, args.evals_per_epoch)}", flush=True)


# --------------------------------------------------------------------------- select and test

def _sigmoid(x):
    import numpy as np

    return 1 / (1 + np.exp(-x))


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _stamp() -> dict:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": head}


def frozen_hashes(args: argparse.Namespace) -> dict[str, str]:
    """SHA-256 of the saved models, so `test` can prove they are the ones `select` judged."""
    files = {"tfidf_lr": Path(args.tfidf_model), "distilbert": Path(args.distilbert_dir) / "best" / "model.safetensors"}
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}


def fit_length_lr(train) -> dict:
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    model = LogisticRegression(C=1.0).fit(np.log1p(train[["word_count"]].to_numpy()), train["label"])
    return {"intercept": float(model.intercept_[0]), "coef": float(model.coef_[0, 0])}


def fit_combiner(stack) -> dict:
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    x = np.column_stack([stack["logit"], np.log1p(stack["word_count"])])
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=1.0).fit(scaler.transform(x), stack["label"])
    return {"intercept": float(model.intercept_[0]), "coefs": model.coef_[0].tolist(),
            "scaler_mean": scaler.mean_.tolist(), "scaler_scale": scaler.scale_.tolist()}


def candidate_scores(df, distilbert_logit, tfidf, coefs: dict) -> dict:
    """P(helpful) per row for every candidate."""
    import numpy as np

    log_words, logit = np.log1p(df["word_count"].to_numpy()), np.asarray(distilbert_logit)
    length, combiner = coefs["length_lr"], coefs["distilbert_len"]
    z = (np.column_stack([logit, log_words]) - combiner["scaler_mean"]) / combiner["scaler_scale"]
    return {
        "length_lr": _sigmoid(length["intercept"] + length["coef"] * log_words),
        "tfidf_lr": tfidf.predict_proba(df["text"])[:, 1],
        "distilbert": _sigmoid(logit),
        "distilbert_len": _sigmoid(combiner["intercept"] + z @ np.array(combiner["coefs"])),
    }


def bootstrap_pr_auc(products, y, scores: dict, n: int = N_RESAMPLES) -> dict:
    """PR-AUC of each model on `n` resamples of products. Every model sees the same resamples, so they can be paired."""
    import numpy as np
    from sklearn.metrics import average_precision_score

    _, product = np.unique(np.asarray(products), return_inverse=True)
    n_products, y = product.max() + 1, np.asarray(y)
    rng = np.random.default_rng(0)
    out = {name: np.empty(n) for name in scores}
    for i in range(n):
        times_drawn = np.bincount(rng.integers(0, n_products, n_products), minlength=n_products)
        weight = times_drawn[product]
        for name, s in scores.items():
            out[name][i] = average_precision_score(y, s, sample_weight=weight)
    return out


def interval(values) -> list[float]:
    import numpy as np

    return np.percentile(values, [2.5, 97.5]).tolist()


def choose_model(pr_auc: dict[str, float], boot: dict) -> tuple[str, list[str]]:
    """Apply SHIP_RULE. Returns (model to ship, the decision step by step)."""
    steps, qualified = [], []
    for name in TEXT_MODELS:
        low, high = interval(boot[name] - boot["length_lr"])
        if low > 0:
            qualified.append(name)
        steps.append(f"{name} vs length_lr: [{low:+.4f}, {high:+.4f}] -> "
                     f"{'qualifies' if low > 0 else 'does not qualify'}")
    if not qualified:
        return "length_lr", [*steps, "no text model qualifies -> length_lr ships"]
    best = max(qualified, key=pr_auc.__getitem__)
    steps.append(f"highest val PR-AUC among qualifiers: {best}")
    for name in qualified[:qualified.index(best)]:  # simpler than the best one, simplest first
        low, high = interval(boot[best] - boot[name])
        steps.append(f"{best} vs simpler {name}: [{low:+.4f}, {high:+.4f}] -> {'tie' if low <= 0 else 'better'}")
        if low <= 0 <= high:
            return name, [*steps, f"{name} ships (tied with {best}, and simpler)"]
    return best, [*steps, f"{best} ships"]


def prior_shares(mean_score: float) -> dict:
    """How much of trust_rating is the prior (k) instead of the reviews, for N reviews with this mean score."""
    return {
        "mean_score": mean_score,
        "prior_share": {f"k={k}": {f"N={n}": k / (n * mean_score + k) for n in N_REVIEWS_GRID} for k in K_GRID},
        "k_for_half_at_5_reviews": 5 * mean_score,
    }


def score_table(df, scores: dict, thresholds: dict | None = None) -> dict:
    """Every metric per model, with paired product-level intervals."""
    boot = bootstrap_pr_auc(df["parent_asin"], df["label"], scores)
    table = {}
    for name, s in scores.items():
        table[name] = {**evaluate(df["label"], s, df["category"], thresholds and thresholds[name]),
                       "pr_auc_ci": interval(boot[name])}
        if name != "length_lr":
            table[name]["pr_auc_minus_length_lr"] = table[name]["pr_auc"] - table["length_lr"]["pr_auc"]
            table[name]["pr_auc_minus_length_lr_ci"] = interval(boot[name] - boot["length_lr"])
    return {"models": table, "boot": boot}


def _print_table(title: str, models: dict) -> None:
    print(title)
    print(f"{'model':<15} {'PR-AUC [95% CI]':<24} {'minus length_lr [95% CI]':<27} {'ROC-AUC':>7} {'macro-F1':>9}")
    for name, m in models.items():
        low, high = m["pr_auc_ci"]
        diff = ""
        if name != "length_lr":
            d_low, d_high = m["pr_auc_minus_length_lr_ci"]
            diff = f"{m['pr_auc_minus_length_lr']:+.4f} [{d_low:+.4f}, {d_high:+.4f}]"
        print(f"{name:<15} {m['pr_auc']:.4f} [{low:.4f}, {high:.4f}]  {diff:<27} {m['roc_auc']:>7.4f} "
              f"{m['macro_f1']:>9.4f}")


def _predictions(path: Path, df):
    """Saved DistilBERT predictions, checked row by row against the reviews they belong to."""
    import pandas as pd

    preds, columns = pd.read_parquet(path), ["parent_asin", "category", "label", "word_count"]
    if len(preds) != len(df) or not (preds[columns].to_numpy() == df[columns].to_numpy()).all():
        raise ValueError(f"{path} doesn't match the reviews it should belong to")
    return preds


def select(args: argparse.Namespace) -> int:
    import joblib
    import pandas as pd

    if Path(args.test_metrics).exists():
        print(f"ERROR: {args.test_metrics} exists, so the test set was already opened", file=sys.stderr)
        return 2
    train, val = (pd.read_parquet(Path(args.data_dir) / f"{split}.parquet") for split in ("train", "val"))
    stack = split_stack(train)[1]
    val_preds = _predictions(Path(args.distilbert_dir) / "val_preds.parquet", val)
    stack_preds = _predictions(Path(args.distilbert_dir) / "stack_preds.parquet", stack)
    tfidf = joblib.load(args.tfidf_model)

    coefs = {"length_lr": fit_length_lr(train), "distilbert_len": fit_combiner(stack_preds)}
    scores = candidate_scores(val, val_preds["logit"], tfidf, coefs)
    result = score_table(val, scores)
    models, boot = result["models"], result["boot"]
    shipped, steps = choose_model({name: m["pr_auc"] for name, m in models.items()}, boot)

    # trust_rating's k is on the same scale as the scores. length_lr is included because it's what runs without torch.
    stack_scores = candidate_scores(stack, stack_preds["logit"], tfidf, coefs)
    trust = {name: {**prior_shares(float(scores[name].mean())), "median_score": float(pd.Series(scores[name]).median()),
                    "stack_mean_score": float(stack_scores[name].mean()),
                    "stack_median_score": float(pd.Series(stack_scores[name]).median())}
             for name in dict.fromkeys((shipped, "length_lr"))}

    report = {
        "split": "val", "test_used": False, **_stamp(), "n_val": len(val), "n_products": int(val["parent_asin"].nunique()),
        "n_stack": len(stack), "val_prevalence": float(val["label"].mean()), "rule": SHIP_RULE,
        "bootstrap": {"unit": "parent_asin", "resamples": N_RESAMPLES, "seed": 0, "interval": "95% percentile"},
        "models": models,
        "between_text_models": {f"{b} - {a}": interval(boot[b] - boot[a])
                                for i, a in enumerate(TEXT_MODELS) for b in TEXT_MODELS[i + 1:]},
        "decision": steps, "shipped_model": shipped, "trust_rating": trust, "coefficients": coefs,
        "model_sha256": frozen_hashes(args),
    }
    config = {"shipped_model": shipped, "length_lr": coefs["length_lr"]}
    if shipped == "distilbert_len":
        config["distilbert_len"] = coefs["distilbert_len"]
    if shipped.startswith("distilbert"):
        config.update(distilbert_dir_default="ml/artifacts/models/reviews_distilbert/best", max_length=256)
    if shipped == "tfidf_lr":
        config["tfidf_path_default"] = "ml/artifacts/models/reviews_tfidf_lr.joblib"
    config.update(trained_at_positive_rate=0.25, source="TICKET-B15, reviews_selection.json")
    _write_json(Path(args.selection), report)
    _write_json(Path(args.config_out), config)

    _print_table(f"validation: n={len(val):,}, prevalence {report['val_prevalence']:.4f}", models)
    print("\n".join(["", *steps]))
    for name, t in trust.items():
        print(f"\ntrust_rating with {name} scores: val mean {t['mean_score']:.3f}, median {t['median_score']:.3f}; "
              f"stack set (25% helpful) mean {t['stack_mean_score']:.3f}, median {t['stack_median_score']:.3f}; "
              f"prior share is 50% for 5 reviews at k={t['k_for_half_at_5_reviews']:.2f}")
        for k, row in t["prior_share"].items():
            print(f"  {k:<6}" + "  ".join(f"{n}: {share:.0%}" for n, share in row.items()))
    return 0


def test(args: argparse.Namespace) -> int:
    selection_path, metrics_out = Path(args.selection), Path(args.metrics_out)
    if not selection_path.is_file():
        print(f"ERROR: {selection_path} is missing: run `select` first", file=sys.stderr)
        return 2
    if metrics_out.exists():
        print(f"ERROR: {metrics_out} exists: the test set was already used, and it is used only once", file=sys.stderr)
        return 2
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    hashes = frozen_hashes(args)
    if hashes != selection["model_sha256"]:
        print("ERROR: a saved model changed since `select`", file=sys.stderr)
        return 2

    import joblib
    import pandas as pd
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    best = Path(args.distilbert_dir) / "best"
    tokenizer = AutoTokenizer.from_pretrained(best, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(best, dtype=torch.float32, local_files_only=True)
    tfidf = joblib.load(args.tfidf_model)

    df = pd.read_parquet(Path(args.data_dir) / "test.parquet")
    ids, _ = tokenize(tokenizer, df["text"], args.max_length)
    logit = predict_logits(model.to(args.device), ids, tokenizer.pad_token_id, args.device)
    scores = candidate_scores(df, logit, tfidf, selection["coefficients"])
    preds = df[["parent_asin", "category", "label", "word_count"]].assign(**scores)
    Path(args.preds_out).parent.mkdir(parents=True, exist_ok=True)
    preds.to_parquet(args.preds_out, index=False)

    val = selection["models"]
    models = score_table(df, scores, {name: m["threshold"] for name, m in val.items()})["models"]
    _write_json(metrics_out, {
        "split": "test", "test_used": True, "test_runs": 1, **_stamp(), "shipped_model": selection["shipped_model"],
        "selected_at": selection["created_at"], "trust_rating_k": args.trust_k, "n_test": len(df),
        "n_products": int(df["parent_asin"].nunique()), "test_prevalence": float(df["label"].mean()),
        "thresholds": "macro-F1 and the confusion matrices use each model's validation threshold",
        "bootstrap": selection["bootstrap"], "model_sha256": hashes, "test": models, "val": val,
    })
    _print_table(f"test: n={len(df):,}, prevalence {df['label'].mean():.4f}", models)
    # After the results are safe: `replot` can redraw it from the predictions.
    plot_pr_curves(preds, Path(args.figure_out), selection["shipped_model"])
    return 0


def replot(args: argparse.Namespace) -> int:
    """Redraws the PR-curve figure from the saved test predictions. Nothing is scored."""
    import pandas as pd
    from sklearn.metrics import average_precision_score

    for path in (args.preds, args.selection, args.metrics):
        if not Path(path).is_file():
            print(f"ERROR: {path} is missing, so the figure can't be redrawn", file=sys.stderr)
            return 2
    preds = pd.read_parquet(args.preds)
    shipped = json.loads(Path(args.selection).read_text(encoding="utf-8"))["shipped_model"]
    saved = json.loads(Path(args.metrics).read_text(encoding="utf-8"))["test"]
    differ = [f"{name}: {average_precision_score(preds['label'], preds[name]):.3f} here, {saved[name]['pr_auc']:.3f} in "
              f"{args.metrics}" for name in PR_CURVES
              if round(average_precision_score(preds["label"], preds[name]), 3) != round(saved[name]["pr_auc"], 3)]
    if differ:
        print("ERROR: the saved predictions don't match the test results:\n  " + "\n  ".join(differ), file=sys.stderr)
        return 2
    plot_pr_curves(preds, Path(args.figure_out), shipped)
    print(f"{args.figure_out}: redrawn from saved predictions; no scoring ({shipped} marked as shipped)")
    return 0


PR_CURVES = {"distilbert_len": ("DistilBERT + length", "#257de0"), "distilbert": ("DistilBERT", "#f47230"),
             "tfidf_lr": ("TF-IDF + logistic regression", "#00b894"), "length_lr": ("Review length only", "#191919")}


def plot_pr_curves(preds, path: Path, shipped: str | None = None) -> list[str]:
    """Draws the figure and returns its legend labels. The shipped model gets " (shipped)" in its label."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import average_precision_score, precision_recall_curve

    ink, muted = "#191919", "#666666"
    fig, ax = plt.subplots(figsize=(11, 7), dpi=180)
    for name, (label, color) in PR_CURVES.items():
        precision, recall, _ = precision_recall_curve(preds["label"], preds[name])
        ax.plot(recall, precision, color=color, linewidth=2.2, label=f"{label}{' (shipped)' * (name == shipped)}: "
                                                                     f"{average_precision_score(preds['label'], preds[name]):.3f}")
    prevalence = preds["label"].mean()
    ax.axhline(prevalence, color=muted, linestyle="--", linewidth=1.5, label=f"Random order: {prevalence:.3f}")
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.set_xlabel("Recall (share of helpful reviews found)", fontsize=17, color=ink)
    ax.set_ylabel("Precision (share of picks that are helpful)", fontsize=17, color=ink)
    ax.set_title("Finding helpful reviews, test set", fontsize=21, color=ink, loc="left", pad=14)
    ax.tick_params(labelsize=15, colors=muted, length=0, pad=8)
    ax.grid(color="#e6e6e6", linewidth=0.8)
    ax.spines[:].set_visible(False)
    legend = ax.legend(title="PR-AUC", fontsize=16, title_fontsize=16, labelcolor=ink, framealpha=1, edgecolor="white")
    legend._legend_box.align = "left"
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return [text.get_text() for text in legend.get_texts()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="train_reviews.py", description="Train the review-helpfulness models.")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("baselines", help="Length and TF-IDF baselines, scored on validation only (Stage 4b).")
    b.add_argument("--data-dir", default="ml/data/reviews", help="Folder with the split files (default: %(default)s)")
    b.add_argument("--metrics-out", default="ml/artifacts/metrics/reviews_val.json", help="(default: %(default)s)")
    b.add_argument("--model-out", default="ml/artifacts/models/reviews_tfidf_lr.joblib", help="(default: %(default)s)")
    b.set_defaults(func=baselines)

    d = sub.add_parser("distilbert", help="Fine-tune DistilBERT, checked on validation only (Stage 4c).")
    d.add_argument("--data-dir", default="ml/data/reviews", help="Folder with the split files (default: %(default)s)")
    d.add_argument("--out-dir", default="ml/artifacts/models/reviews_distilbert", help="(default: %(default)s)")
    d.add_argument("--metrics-out", default="ml/artifacts/metrics/reviews_distilbert_val.json",
                   help="(default: %(default)s)")
    d.add_argument("--model-name", default="distilbert-base-uncased", help="(default: %(default)s)")
    d.add_argument("--max-length", type=int, default=256, help="Tokens kept per review (default: %(default)s)")
    d.add_argument("--batch-size", type=int, default=32, help="(default: %(default)s)")
    d.add_argument("--lr", type=float, default=3e-5, help="(default: %(default)s)")
    d.add_argument("--epochs", type=int, default=1, help="(default: %(default)s)")
    d.add_argument("--n-finetune", type=int, default=None, help="Fine-tuning rows (default: the full pool)")
    d.add_argument("--evals-per-epoch", type=int, default=4, help="(default: %(default)s)")
    d.add_argument("--device", default="mps", help="mps or cpu (default: %(default)s)")
    d.add_argument("--seed", type=int, default=0, help="(default: %(default)s)")
    d.add_argument("--resume", action="store_true", help="Continue from {out-dir}/last (same flags)")
    d.add_argument("--benchmark-steps", type=int, default=0, help="Only time N training steps; saves nothing")
    d.set_defaults(func=distilbert)

    s = sub.add_parser("select", help="Apply the ship rule on validation (Stage 4d).")
    s.add_argument("--config-out", default="ml/inference/reviews_model.json", help="(default: %(default)s)")
    s.add_argument("--test-metrics", default="ml/artifacts/metrics/reviews.json",
                   help="Refuses to run if this exists (default: %(default)s)")
    s.set_defaults(func=select)

    t = sub.add_parser("test", help="Score the test split ONCE, after `select` (Stage 4e).")
    t.add_argument("--trust-k", type=float, required=True, help="The confirmed k of trust_rating (only recorded)")
    t.add_argument("--metrics-out", default="ml/artifacts/metrics/reviews.json", help="(default: %(default)s)")
    t.add_argument("--figure-out", default="ml/artifacts/figures/reviews_pr_curves.png", help="(default: %(default)s)")
    t.add_argument("--preds-out", default="ml/artifacts/models/reviews_test_preds.parquet", help="(default: %(default)s)")
    t.add_argument("--max-length", type=int, default=256, help="Same as in training (default: %(default)s)")
    t.add_argument("--device", default="mps", help="mps or cpu (default: %(default)s)")
    t.set_defaults(func=test)
    r = sub.add_parser("replot", help="Redraw the PR-curve figure from the saved test predictions. No scoring.")
    r.add_argument("--preds", default="ml/artifacts/models/reviews_test_preds.parquet", help="(default: %(default)s)")
    r.add_argument("--selection", default="ml/artifacts/metrics/reviews_selection.json", help="(default: %(default)s)")
    r.add_argument("--metrics", default="ml/artifacts/metrics/reviews.json",
                   help="Test results the predictions must match (default: %(default)s)")
    r.add_argument("--figure-out", default="ml/artifacts/figures/reviews_pr_curves.png", help="(default: %(default)s)")
    r.set_defaults(func=replot)

    for p in (s, t):
        p.add_argument("--data-dir", default="ml/data/reviews", help="(default: %(default)s)")
        p.add_argument("--selection", default="ml/artifacts/metrics/reviews_selection.json", help="(default: %(default)s)")
        p.add_argument("--distilbert-dir", default="ml/artifacts/models/reviews_distilbert", help="(default: %(default)s)")
        p.add_argument("--tfidf-model", default="ml/artifacts/models/reviews_tfidf_lr.joblib",
                       help="(default: %(default)s)")
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
