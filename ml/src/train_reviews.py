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

pandas, scikit-learn, joblib, torch and transformers are imported lazily, so importing this module does no heavy work.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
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
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
