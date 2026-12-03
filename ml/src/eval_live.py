"""eval_live.py

Owner: Stream B · Roadmap: Stage 6e
Purpose: the pre-registered evaluation on real photos (docs/decisions.md, "Real-photo (live) evaluation"). Every method
ranks the same labeled Lens candidates for the same query crop.

    1. `--split calibration` tunes the label cutoffs on the calibration photos and writes calibration_thresholds.json.
    2. `--split test --check` only checks that everything is ready. It scores and writes nothing.
    3. `--split test --reason "..."` scores the test photos and adds a line to the Log in docs/notes/stream-b.md.

A second test run is allowed only for a newly frozen model, never to try other settings because of test numbers.

Ties: candidates with the same score share the average of their values. For NDCG@3 this is what sklearn's ndcg_score does.
Cutoffs: both from 0 to 1 in steps of 0.005, similar <= identical, highest 3-class macro-F1 over all candidates. If several
pairs are equally good, the one closest (Euclidean) to the mean of those pairs wins.
Bootstrap: 1,000 resamples of objects. A resample in which no photo has a defined metric is skipped and counted.

Inputs:  labeling/ (see labeling/SCHEMA.md), ml/artifacts/thresholds.json
Outputs: in {out-dir}/metrics and {out-dir}/figures. live.json, live_per_photo.csv, live_table.md, live_comparison.png and
         confusion_matrix.png for test; calibration_thresholds.json and live_calibration* for calibration.

Run: .venv-models/bin/python ml/src/eval_live.py --split calibration --matcher-weights DIR
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.services import detect, images  # noqa: E402
from labeling.agreement import write_json  # noqa: E402
from labeling.assignments import now  # noqa: E402
from labeling.collect_candidates import image_file, parse_box  # noqa: E402
from labeling.prepare_queries import read_csv, write_csv  # noqa: E402

REAL_LABELING = ROOT / "labeling"
ARTIFACTS = ROOT / "ml" / "artifacts"
NOTES = ROOT / "docs" / "notes" / "stream-b.md"

LABELS = ("none", "similar", "identical")  # the index is the gain
METRICS = ("ndcg3", "hit1", "p3_identical")
TUNED = ("matcher", "siglip_zeroshot")  # methods in the classification view
PRIMARY = (("matcher", "lens"), ("matcher", "siglip_zeroshot"))  # pre-registered comparisons
GRID = np.round(np.arange(201) * 0.005, 3)
N_RESAMPLES = 1000
NAMES = {"lens": "Lens order", "resnet50": "ResNet-50", "siglip_zeroshot": "SigLIP 2, zero-shot", "matcher": "Our matcher",
         "histogram": "Color histogram", "oracle": "Oracle (sanity check)", "random": "Random (sanity check)"}

Scorer = Callable[[Image.Image, list[Image.Image], list[dict]], list[float]]


class EvalError(Exception):
    """The evaluation can't run."""


def short(path: str | Path) -> str:
    """Path from the repo root, or only the name if it's outside. Results are public, so no home folders in them."""
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name


# --------------------------------------------------------------------------- methods

def _embedding_scorer(backbone: str, rescale: bool) -> Scorer:
    from ml.src.embed import embed_images

    def score(query, candidates, rows):
        embeddings = embed_images([query, *candidates], backbone)
        cosine = embeddings[1:] @ embeddings[0]
        return ((cosine + 1) / 2 if rescale else cosine).clip(0.0, 1.0).tolist()

    return score


def _matcher_scorer(args: argparse.Namespace, backend: str, weights_dir: str | None) -> Scorer:
    from ml.inference.matcher import Matcher

    matcher = Matcher.load(weights_dir=weights_dir, thresholds_path=args.thresholds, backend=backend)
    return lambda query, candidates, rows: matcher.score(query, candidates)


def _random_scorer() -> Scorer:
    rng = np.random.default_rng(0)
    return lambda query, candidates, rows: rng.random(len(rows)).tolist()


# name -> function that loads the scorer. Scorers get (query crop, candidate images, candidate rows).
SCORERS: dict[str, Callable[[argparse.Namespace], Scorer]] = {
    "lens": lambda args: lambda query, candidates, rows: [-float(r["candidate_pos"]) for r in rows],
    "resnet50": lambda args: _embedding_scorer("resnet50", rescale=False),
    "siglip_zeroshot": lambda args: _embedding_scorer("siglip2", rescale=True),
    "matcher": lambda args: _matcher_scorer(args, args.matcher_backend, args.matcher_weights),
    "histogram": lambda args: _matcher_scorer(args, "histogram", None),
    "oracle": lambda args: lambda query, candidates, rows: [float(r["gain"]) for r in rows],
    "random": lambda args: _random_scorer(),
}


# --------------------------------------------------------------------------- photos and checks

@dataclass
class Photo:
    row: dict               # manifest.csv
    condition: str
    candidates: list[dict]  # evaluated pool: labeled, with an image. `gain` is added to each row.
    n_no_image: int         # download failed, so excluded for every method
    n_unlabeled: int

    @property
    def gains(self) -> np.ndarray:
        return np.array([c["gain"] for c in self.candidates], dtype=int)


def load_photos(labeling: Path, split: str) -> list[Photo]:
    labels = {(r["photo_id"], r["candidate_pos"]): r["label"] for r in read_csv(labeling / "labels.csv")[1]}
    conditions = {r["photo_id"]: r["condition"] for r in read_csv(labeling / "queries" / "photo_meta.csv")[1]}
    by_photo: dict[str, list[dict]] = {}
    for r in read_csv(labeling / "candidates.csv")[1]:
        by_photo.setdefault(r["photo_id"], []).append(r)
    photos = []
    for row in read_csv(labeling / "queries" / "manifest.csv")[1]:
        if row["split"] != split:
            continue
        rows = by_photo.get(row["photo_id"], [])
        with_image = [r for r in rows if r["local_image_path"]]
        pool = [{**r, "gain": LABELS.index(labels[key])} for r in with_image
                if (key := (r["photo_id"], r["candidate_pos"])) in labels]
        photos.append(Photo(row, conditions[row["photo_id"]], pool, len(rows) - len(with_image), len(with_image) - len(pool)))
    return photos


def matcher_version(args: argparse.Namespace) -> dict:
    """Identifies the frozen matcher, so cutoffs tuned for one model are never used for another."""
    digest = None
    if args.matcher_weights:
        folder, sha = Path(args.matcher_weights), hashlib.sha256()
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            sha.update(str(path.relative_to(folder)).encode() + path.read_bytes())
        digest = sha.hexdigest()
    return {"backend": args.matcher_backend, "weights_sha256": digest}


def past_test_runs() -> int:
    return len(re.findall(r"^- .*: Live test run \d+\.", NOTES.read_text(encoding="utf-8"), re.MULTILINE))


def check(args: argparse.Namespace, photos: list[Photo], real: bool, metrics_dir: Path) -> tuple[list[str], list[str]]:
    """Every stop rule. Returns (errors, warnings)."""
    labeling, errors, warnings = Path(args.labeling_dir), [], []

    # Where results may go.
    if real and args.split == "test" and args.out_dir:
        errors.append("real test photos can't be evaluated with --out-dir: every test run must be logged")
    if real and args.split == "test" and not args.reason and not args.check:
        errors.append("a real test run needs --reason (it goes in the Log)")
    if not real and (not args.out_dir or Path(args.out_dir).resolve().is_relative_to(ARTIFACTS.resolve())):
        errors.append("this isn't the real labeling/ folder: pass an --out-dir outside ml/artifacts")

    if args.split == "test" and importlib.util.find_spec("matplotlib") is None:
        errors.append("matplotlib isn't installed, so the figures can't be drawn")

    # Photos, boxes, images, labels.
    if not photos:
        errors.append(f"no {args.split} photos in manifest.csv")
    no_box = [p.row["photo_id"] for p in photos if not p.row["query_box"]]
    if no_box:
        errors.append(f"no query box: {', '.join(no_box)}")
    files = [labeling / "queries" / p.row["filename"] for p in photos]
    files += [image_file(labeling, c) for p in photos for c in p.candidates]
    missing = sum(not f.is_file() for f in files)
    if missing:
        errors.append(f"{missing} images aren't on this machine: unzip the shared images at the repo root")
    unlabeled = sum(p.n_unlabeled for p in photos)
    if unlabeled:
        strict = real and args.split == "test"
        (errors if strict else warnings).append(
            f"{unlabeled} candidates have an image but no label" + ("" if strict else ": they're left out"))

    # Matcher and cutoffs.
    if args.matcher_weights and not Path(args.matcher_weights).is_dir():
        errors.append(f"--matcher-weights {args.matcher_weights} isn't a folder")
    elif args.split == "test":
        path = metrics_dir / "calibration_thresholds.json"
        if not path.is_file():
            errors.append(f"{short(path)} is missing: run --split calibration first")
        else:
            calibration = json.loads(path.read_text(encoding="utf-8"))
            untuned = [m for m in TUNED if m in args.methods and m not in calibration["cutoffs"]]
            if untuned:
                errors.append(f"no calibration cutoffs for {', '.join(untuned)}: run --split calibration again")
            if "matcher" in args.methods and calibration["matcher"] != matcher_version(args):
                errors.append(f"the calibration cutoffs belong to another matcher ({calibration['matcher']}): run "
                              "--split calibration again")
    if not Path(args.thresholds).is_file():
        errors.append(f"{short(args.thresholds)} is missing")
    elif "PLACEHOLDER" in json.loads(Path(args.thresholds).read_text(encoding="utf-8")).get("_note", ""):
        warnings.append(f"{short(args.thresholds)} is still a placeholder, so results at the validation cutoffs mean nothing")
    if real and args.split == "test" and past_test_runs():
        warnings.append(f"the Log already has {past_test_runs()} live test run(s): another one is only allowed for a newly "
                        "frozen model")
    return errors, warnings


# --------------------------------------------------------------------------- ranking metrics

def ranked(values: np.ndarray, scores: np.ndarray) -> np.ndarray:
    """Values from the best to the worst score. Tied candidates share their average."""
    _, group, size = np.unique(-scores, return_inverse=True, return_counts=True)
    return np.repeat(np.bincount(group, values) / size, size)


def photo_metrics(gains: np.ndarray, scores: np.ndarray) -> list[float]:
    """NDCG@3, Hit@1 and P@3 (identical). NaN if no candidate is identical or similar."""
    if not gains.any():
        return [np.nan] * len(METRICS)
    discount = 1 / np.log2(np.arange(2, 5))
    top, ideal, identical = ranked(gains, scores)[:3], np.sort(gains)[::-1][:3], ranked(gains == 2, scores)
    return [top @ discount[:len(top)] / (ideal @ discount[:len(ideal)]), identical[0], identical[:3].sum() / 3]


def resample_objects(objects: list[str]) -> np.ndarray:
    """(resamples, photos): how often each photo counts. All photos of an object move together."""
    _, index = np.unique(objects, return_inverse=True)
    n, rng = index.max() + 1, np.random.default_rng(0)
    return np.stack([np.bincount(rng.integers(0, n, n), minlength=n)[index] for _ in range(N_RESAMPLES)])


def resampled_means(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Mean over the photos where the metric is defined, per resample. NaN if there are none."""
    defined = ~np.isnan(values)
    with np.errstate(invalid="ignore"):
        return (weights[:, defined] @ values[defined]) / weights[:, defined].sum(axis=1)


def interval(values: np.ndarray) -> list[float]:
    return np.nanpercentile(values, [2.5, 97.5]).tolist()


# --------------------------------------------------------------------------- classification

def macro_f1(confusion: np.ndarray) -> np.ndarray:
    """For (..., true, predicted) counts. A class that never occurs scores 0, like in sklearn."""
    total = confusion.sum(axis=-1) + confusion.sum(axis=-2)
    hits = np.diagonal(confusion, axis1=-2, axis2=-1)
    return (2 * hits / np.maximum(total, 1)).mean(axis=-1)


def classify(gains: np.ndarray, scores: np.ndarray, similar: float, identical: float) -> dict:
    """Same rule as Matcher.label."""
    predicted = (scores >= similar).astype(int) + (scores >= identical)
    confusion = np.bincount(3 * gains + predicted, minlength=9).reshape(3, 3)
    hits = int(confusion[2, 2])
    return {"similar": similar, "identical": identical, "macro_f1": float(macro_f1(confusion)),
            "identical_precision": hits / max(int(confusion[:, 2].sum()), 1),
            "identical_recall": hits / max(int(confusion[2].sum()), 1),
            "confusion": confusion.tolist()}  # rows: true label, columns: predicted, both in the order of LABELS


def tune_cutoffs(gains: np.ndarray, scores: np.ndarray) -> tuple[float, float]:
    """(similar, identical) with the highest macro-F1. Among equally good pairs: the closest to their mean."""
    low, high = np.triu_indices(len(GRID))
    above = np.stack([(scores[gains == g][:, None] >= GRID).sum(axis=0) for g in range(3)])
    n = np.bincount(gains, minlength=3)[:, None]
    confusion = np.stack([n - above[:, low], above[:, low] - above[:, high], above[:, high]], axis=-1)  # true, pair, predicted
    f1 = macro_f1(confusion.transpose(1, 0, 2))
    best = np.column_stack([GRID[low], GRID[high]])[f1 >= f1.max() - 1e-12]
    similar, identical = best[np.linalg.norm(best - best.mean(axis=0), axis=1).argmin()]
    return float(similar), float(identical)


# --------------------------------------------------------------------------- run

def score_photos(args: argparse.Namespace, photos: list[Photo]) -> tuple[dict[str, list[np.ndarray]], dict[str, float]]:
    """Scores per method and photo, and the seconds each method took. The query is the app's own crop."""
    labeling, scorers = Path(args.labeling_dir), {}
    scores: dict[str, list[np.ndarray]] = {name: [] for name in args.methods}
    seconds = Counter()
    for photo in photos:
        raw = images.load_image((labeling / "queries" / photo.row["filename"]).read_bytes())
        query = detect.crop_to_box(raw, parse_box(photo.row["query_box"]))
        candidates = [images.load_image(image_file(labeling, c).read_bytes()) for c in photo.candidates]
        for name in args.methods:
            start = time.perf_counter()
            if name not in scorers:
                scorers[name] = SCORERS[name](args)
            values = scorers[name](query, candidates, photo.candidates) if candidates else []
            seconds[name] += time.perf_counter() - start
            if len(values) != len(candidates) or not np.isfinite(values).all():
                raise EvalError(f"{name} returned bad scores for {photo.row['photo_id']}")
            scores[name].append(np.round(np.array(values, dtype=float), 6))  # the same image twice is a tie
    return scores, {name: round(s, 1) for name, s in seconds.items()}


def ranking_report(photos: list[Photo], scores: dict[str, list[np.ndarray]]) -> tuple[dict, dict[str, np.ndarray]]:
    """The ranking section of live.json, and the metrics per method as (photos, metrics) arrays."""
    weights = resample_objects([p.row["object_id"] for p in photos])
    per_photo = {name: np.array([photo_metrics(p.gains, s) for p, s in zip(photos, values)])
                 for name, values in scores.items()}
    boot = {name: np.column_stack([resampled_means(v, weights) for v in m.T]) for name, m in per_photo.items()}
    defined = np.array([p.gains.any() for p in photos])
    if not defined.any():
        raise EvalError("no photo has an identical or similar candidate, so there's nothing to rank")

    methods = {name: {metric: {"mean": float(np.nanmean(m[:, k])), "ci": interval(boot[name][:, k])}
                      for k, metric in enumerate(METRICS)} for name, m in per_photo.items()}
    comparisons = []
    for method, baseline in dict.fromkeys([*PRIMARY, *((m, "lens") for m in scores if m != "lens")]):
        if method not in scores or baseline not in scores:
            continue
        row = {"method": method, "baseline": baseline, "primary": (method, baseline) in PRIMARY}
        for k, metric in enumerate(METRICS):
            low, high = interval(boot[method][:, k] - boot[baseline][:, k])
            row[metric] = {"difference": methods[method][metric]["mean"] - methods[baseline][metric]["mean"], "ci": [low, high],
                           "verdict": "better" if low > 0 else "worse" if high < 0 else "no clear difference"}
        comparisons.append(row)

    identical = np.array([(p.gains == 2).any() for p in photos], dtype=float)
    ceiling = {name: {"share": float(v.mean()), "ci": interval(resampled_means(v, weights))}
               for name, v in (("identical", identical), ("identical_or_similar", defined.astype(float)))}
    masks = {
        "demo objects": [p.row["is_demo_object"] == "true" for p in photos],
        "other objects": [p.row["is_demo_object"] != "true" for p in photos],
        "clean photos": [p.condition == "clean" for p in photos],
        "hard photos": [p.condition != "clean" for p in photos],
        **{c: [p.row["category"] == c for p in photos] for c in sorted({p.row["category"] for p in photos})},
    }
    subgroups = {}
    for group, mask in masks.items():
        mask = np.array(mask) & defined
        subgroups[group] = {"n_photos": int(mask.sum()), **{
            name: {"ndcg3": float(m[mask, 0].mean()), "hit1": float(m[mask, 1].mean())}
            for name, m in per_photo.items() if mask.any()}}
    report = {
        "n_ranked_photos": int(defined.sum()), "n_photos_nothing_relevant": int((~defined).sum()),
        "bootstrap": {"unit": "object_id", "resamples": N_RESAMPLES, "seed": 0, "interval": "95% percentile",
                      "skipped_resamples": int((weights[:, defined].sum(axis=1) == 0).sum())},
        "methods": methods, "comparisons": comparisons, "retrieval_ceiling": ceiling,
        "best_possible_hit1": float(identical[defined].mean()), "subgroups": subgroups,
    }
    return report, per_photo


def run(args: argparse.Namespace) -> None:
    labeling = Path(args.labeling_dir)
    real = labeling.resolve() == REAL_LABELING.resolve()
    if not read_csv(labeling / "labels.csv")[1]:
        raise EvalError(f"{labeling / 'labels.csv'} has no labels yet, so there's nothing to evaluate")
    out = Path(args.out_dir or ARTIFACTS)
    metrics_dir, calibration_path = out / "metrics", out / "metrics" / "calibration_thresholds.json"
    photos = load_photos(labeling, args.split)
    errors, warnings = check(args, photos, real, metrics_dir)
    for text in warnings:
        print(f"WARNING: {text}")
    if errors:
        raise EvalError("\n       ".join(errors))
    if args.check:
        print(f"ready: {len(photos)} {args.split} photos, {sum(len(p.candidates) for p in photos)} labeled candidates")
        return

    scores, seconds = score_photos(args, photos)
    ranking, per_photo = ranking_report(photos, scores)
    if {"matcher", "siglip_zeroshot"} <= scores.keys() and all(
            np.allclose(a, b, atol=1e-4) for a, b in zip(scores["matcher"], scores["siglip_zeroshot"])):
        warnings.append("`matcher` gives the same scores as `siglip_zeroshot`, so comparing them means nothing")
        print(f"WARNING: {warnings[-1]}")

    gains = np.concatenate([p.gains for p in photos])
    pooled = {name: np.concatenate(scores[name]) for name in TUNED if name in scores}
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    stamp = {"created_at": now(), "git_head": head}
    counts = {"photos": len(photos), "objects": len({p.row["object_id"] for p in photos}), "candidates": len(gains),
              "candidates_without_image": sum(p.n_no_image for p in photos),
              "candidates_without_label": sum(p.n_unlabeled for p in photos)}
    thresholds = json.loads(Path(args.thresholds).read_text(encoding="utf-8"))
    version = matcher_version(args)

    if args.split == "calibration":
        cutoffs = {name: classify(gains, s, *tune_cutoffs(gains, s)) for name, s in pooled.items()}
        calibration = {
            **stamp, "split": "calibration", "matcher": version, "cutoffs": cutoffs, "counts": counts,
            "grid": "similar <= identical, both 0 to 1 in steps of 0.005; highest 3-class macro-F1 over all candidates",
            "tie_rule": "the best pair closest (Euclidean) to the mean of all best pairs",
        }
        classification = {f"{name}, calibration cutoffs": c for name, c in cutoffs.items()}
    else:
        calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
        classification = {}
        for name, s in pooled.items():
            if name == "matcher":
                classification["matcher, validation cutoffs"] = classify(gains, s, thresholds["similar"],
                                                                         thresholds["identical"])
            tuned = calibration["cutoffs"][name]
            classification[f"{name}, calibration cutoffs"] = classify(gains, s, tuned["similar"], tuned["identical"])

    logged = real and args.split == "test"
    report = {
        "split": args.split, "test_run": args.split == "test", "run_number": past_test_runs() + 1 if logged else None,
        "synthetic": not real, **stamp, "reason": args.reason, "warnings": warnings, "counts": counts,
        "config": {"methods": args.methods,
                   "matcher": {**version, "weights_dir": args.matcher_weights and short(args.matcher_weights)},
                   "crop_padding": get_settings().CROP_PADDING, "thresholds_path": short(args.thresholds),
                   "thresholds": thresholds, "calibration_cutoffs": calibration["cutoffs"]},
        **ranking, "classification": classification, "seconds": seconds,
    }
    if logged:  # before any result is written or shown
        log_test_run(report, args)
    if args.split == "calibration":
        write_json(calibration_path, calibration)
    stem = "live" if args.split == "test" else "live_calibration"
    write_json(metrics_dir / f"{stem}.json", report)
    write_per_photo(metrics_dir / f"{stem}_per_photo.csv", photos, scores, per_photo)
    table = markdown(report)
    (metrics_dir / f"{stem}_table.md").write_text(table, encoding="utf-8")
    print(table)
    if args.split == "test":
        plot_comparison(report, out / "figures" / "live_comparison.png")
        if "matcher" in scores:
            plot_confusion(report, out / "figures" / "confusion_matrix.png")


def log_test_run(report: dict, args: argparse.Namespace) -> None:
    version = report["config"]["matcher"]
    sha = hashlib.sha256(Path(args.thresholds).read_bytes()).hexdigest()[:8]
    weights = f"{short(args.matcher_weights)} ({version['weights_sha256'][:8]})" if args.matcher_weights else "none"
    line = (f"- {datetime.now().astimezone():%Y-%m-%d %H:%M %Z}: Live test run {report['run_number']}. Methods: "
            f"{', '.join(args.methods)}. Matcher backend {version['backend']}, weights {weights}; thresholds.json {sha}; code "
            f"{report['git_head'][:7]}. Reason: {args.reason}\n")
    text = NOTES.read_text(encoding="utf-8")
    NOTES.write_text(text + ("" if text.endswith("\n") else "\n") + line, encoding="utf-8")


# --------------------------------------------------------------------------- outputs

def write_per_photo(path: Path, photos: list[Photo], scores: dict, per_photo: dict) -> None:
    rows = []
    for name, values in scores.items():
        for photo, s, metrics in zip(photos, values, per_photo[name]):
            top = [photo.candidates[i] for i in np.argsort(-s, kind="stable")[:3]]  # ties: Lens order
            rows.append({
                "photo_id": photo.row["photo_id"], "object_id": photo.row["object_id"], "method": name,
                **{metric: "" if np.isnan(v) else round(float(v), 4) for metric, v in zip(METRICS, metrics)},
                "top3_positions": ";".join(c["candidate_pos"] for c in top),
                "top3_labels": ";".join(LABELS[c["gain"]] for c in top),
            })
    write_csv(path, list(rows[0]), rows)


def _ci(values: list[float], sign: str = "") -> str:
    return "[" + ", ".join(f"{v:{sign}.3f}" for v in values) + "]"


def markdown(report: dict) -> str:
    c, ceiling = report["counts"], report["retrieval_ceiling"]
    lines = []
    if report["synthetic"]:
        lines += ["**Synthetic data: this only checks that the code works. It says nothing about real accuracy.**", ""]
    lines += [f"> Warning: {w}" for w in report["warnings"]] + [""] * bool(report["warnings"])
    lines += [
        f"{c['photos']} {report['split']} photos of {c['objects']} objects, {c['candidates']} labeled candidates "
        f"({c['candidates_without_image']} without an image and {c['candidates_without_label']} without a label left out). "
        f"{report['n_photos_nothing_relevant']} photos have no identical or similar candidate, so they can't be ranked.", "",
        "| Method | NDCG@3 [95%] | Hit@1 [95%] | P@3 identical [95%] |", "|---|---|---|---|"]
    for name, m in report["methods"].items():
        lines.append(f"| {NAMES[name]} | " + " | ".join(f"{m[k]['mean']:.3f} {_ci(m[k]['ci'])}" for k in METRICS) + " |")
    lines += ["", f"**Retrieval ceiling:** {ceiling['identical']['share']:.0%} of photos have an identical candidate "
              f"{_ci(ceiling['identical']['ci'])}; {ceiling['identical_or_similar']['share']:.0%} have an identical or similar "
              f"one {_ci(ceiling['identical_or_similar']['ci'])}.", "",
              "| Comparison | NDCG@3 difference [95%] | Result |", "|---|---|---|"]
    for row in report["comparisons"]:
        d = row["ndcg3"]
        lines.append(f"| {NAMES[row['method']]} vs. {NAMES[row['baseline']]}{'' if row['primary'] else ' (secondary)'} | "
                     f"{d['difference']:+.3f} {_ci(d['ci'], '+')} | {d['verdict']} |")
    if report["classification"]:
        lines += ["", "| Labels from | similar / identical from | Macro-F1 | Identical: precision | Identical: recall |",
                  "|---|---|---|---|---|"]
        for name, m in report["classification"].items():
            lines.append(f"| {name} | {m['similar']:.3f} / {m['identical']:.3f} | {m['macro_f1']:.3f} | "
                         f"{m['identical_precision']:.3f} | {m['identical_recall']:.3f} |")
    lines += ["", "| Group (descriptive only) | Photos | " + " | ".join(f"{NAMES[m]}: NDCG@3 / Hit@1" for m in report["methods"])
              + " |", "|---" * (2 + len(report["methods"])) + "|"]
    for group, g in report["subgroups"].items():
        cells = [f"{g[m]['ndcg3']:.3f} / {g[m]['hit1']:.3f}" if m in g else "–" for m in report["methods"]]
        lines.append(f"| {group.replace('_', ' ')} | {g['n_photos']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


INK, MUTED, GRID_LINE = "#191919", "#666666", "#e6e6e6"


def _save(fig, path: Path) -> None:
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def plot_comparison(report: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = list(report["methods"])[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(14, 2.2 + 0.85 * len(names)), dpi=160, sharey=True)
    for ax, metric, title in zip(axes, METRICS, ("NDCG@3 (quality of the top 3)", "Hit@1 (top result is identical)")):
        for y, name in enumerate(names):
            m = report["methods"][name][metric]
            color = "#257de0" if name == "matcher" else MUTED
            ax.plot(m["ci"], [y, y], color=color, linewidth=3, solid_capstyle="round")
            ax.plot(m["mean"], y, "o", color=color, markersize=13, markeredgecolor="white", markeredgewidth=2)
            ax.text(m["mean"], y + 0.22, f"{m['mean']:.2f}", ha="center", va="bottom", fontsize=16, color=INK,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5})
        ax.set(xlim=(-0.03, 1.03), ylim=(-0.6, len(names) - 0.25))
        ax.set_title(title, fontsize=19, color=INK, loc="left", pad=30)
        ax.set_yticks(range(len(names)), [NAMES[n] for n in names])
        ax.tick_params(labelsize=16, colors=MUTED, length=0, pad=8)
        ax.tick_params(axis="y", labelcolor=INK)
        ax.grid(axis="x", color=GRID_LINE)
        ax.set_axisbelow(True)
        ax.spines[:].set_visible(False)
    best = report["best_possible_hit1"]
    axes[1].axvline(best, color=INK, linestyle="--", linewidth=1.5, zorder=1)
    axes[1].text(best, len(names) - 0.2, f"best possible: {best:.2f}", ha="right" if best > 0.5 else "left", va="bottom",
                 fontsize=15, color=INK)
    ceiling = report["retrieval_ceiling"]["identical"]["share"]
    synthetic = "SYNTHETIC DATA. " if report["synthetic"] else ""
    fig.tight_layout(w_pad=3)
    fig.text(0.01, -0.02, f"{synthetic}{report['n_ranked_photos']} photos with a relevant candidate; lines are 95% intervals. "
             f"Retrieval ceiling: {ceiling:.0%} of all {report['counts']['photos']} photos have an identical candidate.",
             fontsize=15, color=MUTED, va="top")
    _save(fig, path)


def plot_confusion(report: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    blues = LinearSegmentedColormap.from_list("blues", ["#ffffff", "#cce3fd", "#338ced", "#0e3d7e"])
    fig, axes = plt.subplots(1, 2, figsize=(14, 7), dpi=160, sharey=True)
    for ax, kind in zip(axes, ("validation", "calibration")):
        m = report["classification"][f"matcher, {kind} cutoffs"]
        counts = np.array(m["confusion"])
        share = counts / np.maximum(counts.sum(axis=1, keepdims=True), 1)
        ax.imshow(share, cmap=blues, vmin=0, vmax=1)
        for (i, j), n in np.ndenumerate(counts):
            ax.text(j, i, f"{n}\n{share[i, j]:.0%}", ha="center", va="center", fontsize=20,
                    color="white" if share[i, j] > 0.5 else INK)
        ax.set_title(f"{kind.capitalize()} cutoffs: macro-F1 {m['macro_f1']:.2f}", fontsize=19, color=INK, loc="left", pad=14)
        ax.set_xticks(range(3), LABELS)
        ax.set_yticks(range(3), LABELS)
        ax.tick_params(labelsize=17, colors=INK, length=0)
        ax.set_xticks([0.5, 1.5], minor=True)
        ax.set_yticks([0.5, 1.5], minor=True)
        ax.grid(which="minor", color="white", linewidth=5)
        ax.tick_params(which="minor", length=0)
        ax.set_xlabel("Our matcher says", fontsize=17, color=MUTED, labelpad=10)
        ax.spines[:].set_visible(False)
    axes[0].set_ylabel("People say", fontsize=17, color=MUTED, labelpad=10)
    fig.tight_layout(w_pad=3)
    if report["synthetic"]:
        fig.text(0.01, -0.02, "SYNTHETIC DATA", fontsize=15, color=MUTED, va="top")
    _save(fig, path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    def methods(text: str) -> list[str]:
        names = text.split(",")
        unknown = [n for n in names if n not in SCORERS]
        if unknown:
            raise argparse.ArgumentTypeError(f"unknown: {', '.join(unknown)} (choose from {', '.join(SCORERS)})")
        return list(dict.fromkeys(names))

    parser = argparse.ArgumentParser(description="Live evaluation on real photos.")
    parser.add_argument("--split", choices=["calibration", "test"], required=True, help="Run calibration first")
    parser.add_argument("--check", action="store_true", help="Only check that everything is ready: no scoring, no files, no Log line")
    parser.add_argument("--reason", help="Why this test run happens (required for real test runs; goes in the Log)")
    parser.add_argument("--methods", type=methods, default="lens,resnet50,siglip_zeroshot,matcher",
                        help=f"Comma-separated, from: {', '.join(SCORERS)} (default: %(default)s)")
    parser.add_argument("--matcher-weights", help="Folder with the trained matcher's weights (passed to Matcher.load)")
    parser.add_argument("--matcher-backend", default="siglip", help="Passed to Matcher.load (default: %(default)s)")
    parser.add_argument("--thresholds", default=str(ARTIFACTS / "thresholds.json"), help="Stream A's cutoffs (default: %(default)s)")
    parser.add_argument("--labeling-dir", default=str(REAL_LABELING), help="(default: %(default)s)")
    parser.add_argument("--out-dir", help="Required for synthetic data. Gets metrics/ and figures/ (default: ml/artifacts)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        run(parse_args(argv))
    except EvalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
