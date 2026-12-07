"""live_by_labeler.py

Owner: Stream B · Roadmap: Stage 6 (sensitivity check, pre-registered in docs/notes/stream-b.md on 2026-12-06)
Purpose: split eval_live's per-photo results by who labeled each photo (B or A), because A's single labels were looser
on identical vs similar (kappa 0.377). If "ours vs Lens" points the same way on both halves, the conclusion doesn't
depend on one labeler's threshold.

Labeler of a photo: the labeler with the most single-labeled rows for that photo in labels.csv (overlap rows "B+A" and
"consensus" don't count). Bootstrap: 1,000 resamples of objects within each half, seed 0, 95% percentile, like eval_live.
It changes no score, cutoff or label; it only re-groups numbers eval_live already wrote.

Inputs:  labeling/labels.csv, ml/artifacts/metrics/{live|live_calibration}_per_photo.csv
Outputs: ml/artifacts/metrics/{stem}_by_labeler.json and .md

Run: .venv-models/bin/python ml/src/live_by_labeler.py --split calibration   (dry run, before the test run)
     .venv-models/bin/python ml/src/live_by_labeler.py --split test          (after the one logged test run)
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
METRICS = ("ndcg3", "hit1")
N_RESAMPLES = 1000


def photo_labelers(labels_path: Path) -> dict[str, str]:
    counts: dict[str, Counter] = defaultdict(Counter)
    with labels_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["labeler"] in ("A", "B"):
                counts[row["photo_id"]][row["labeler"]] += 1
    return {photo: c.most_common(1)[0][0] for photo, c in counts.items()}


def read_per_photo(path: Path) -> dict[str, dict[str, dict]]:
    """method -> photo_id -> {"object_id", "ndcg3", "hit1"} (NaN where eval_live left the metric empty)."""
    out: dict[str, dict[str, dict]] = defaultdict(dict)
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["method"]][row["photo_id"]] = {
                "object_id": row["object_id"],
                **{m: float(row[m]) if row[m] != "" else np.nan for m in METRICS},
            }
    return out


def boot_weights(objects: list[str]) -> np.ndarray:
    _, index = np.unique(objects, return_inverse=True)
    n, rng = index.max() + 1, np.random.default_rng(0)
    return np.stack([np.bincount(rng.integers(0, n, n), minlength=n)[index] for _ in range(N_RESAMPLES)])


def means(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    defined = ~np.isnan(values)
    with np.errstate(invalid="ignore"):
        return (weights[:, defined] @ values[defined]) / weights[:, defined].sum(axis=1)


def ci(values: np.ndarray) -> list[float]:
    return [round(float(v), 4) for v in np.nanpercentile(values, [2.5, 97.5])]


def summarize(per_photo: dict, photos: list[str], baseline: str) -> dict:
    objects = [per_photo[baseline][p]["object_id"] for p in photos]
    weights = boot_weights(objects)
    result = {"n_photos": len(photos), "n_objects": len(set(objects)), "methods": {}, "vs_" + baseline: {}}
    boots = {}
    for method, rows in per_photo.items():
        result["methods"][method] = {}
        for metric in METRICS:
            v = np.array([rows[p][metric] for p in photos])
            boots[method, metric] = means(v, weights)
            result["methods"][method][metric] = {"mean": round(float(np.nanmean(v)), 4), "ci": ci(boots[method, metric])}
    for method in per_photo:
        if method == baseline:
            continue
        result["vs_" + baseline][method] = {}
        for metric in METRICS:
            diff = boots[method, metric] - boots[baseline, metric]
            low, high = ci(diff)
            result["vs_" + baseline][method][metric] = {
                "difference": round(result["methods"][method][metric]["mean"]
                                    - result["methods"][baseline][metric]["mean"], 4),
                "ci": [low, high],
                "verdict": "better" if low > 0 else "worse" if high < 0 else "no clear difference",
            }
    return result


def fmt(interval: list[float], sign: str = "") -> str:
    return "[" + ", ".join(f"{v:{sign}.3f}" for v in interval) + "]"


def markdown(report: dict, baseline: str) -> str:
    intro = (f"Per-labeler sensitivity check ({report['split']}), pre-registered 2026-12-06. "
             "Labeler of a photo = who labeled most of its candidates.")
    lines = [intro, ""]
    for group, r in report["groups"].items():
        lines += [f"**{group}** ({r['n_photos']} photos, {r['n_objects']} objects)", "",
                  f"| Method | NDCG@3 [95%] | Hit@1 [95%] | NDCG@3 vs {baseline} | Hit@1 vs {baseline} |",
                  "|---|---|---|---|---|"]
        for method, m in r["methods"].items():
            d = r["vs_" + baseline].get(method)
            cells = [f"{m[k]['mean']:.3f} {fmt(m[k]['ci'])}" for k in METRICS]
            cells += ["(baseline)"] * 2 if d is None else [
                f"{d[k]['difference']:+.3f} {fmt(d[k]['ci'], '+')} {d[k]['verdict']}" for k in METRICS]
            lines.append(f"| {method} | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["calibration", "test"], required=True)
    parser.add_argument("--labels", default=str(ROOT / "labeling" / "labels.csv"))
    parser.add_argument("--metrics-dir", default=str(ROOT / "ml" / "artifacts" / "metrics"))
    parser.add_argument("--baseline", default="lens")
    args = parser.parse_args(argv)

    stem = "live" if args.split == "test" else "live_calibration"
    metrics_dir = Path(args.metrics_dir)
    source = metrics_dir / f"{stem}_per_photo.csv"
    if not source.is_file():
        raise SystemExit(f"{source} is missing: run eval_live.py --split {args.split} first")
    per_photo = read_per_photo(source)
    if args.baseline not in per_photo:
        raise SystemExit(f"no '{args.baseline}' rows in {source}")
    labelers = photo_labelers(Path(args.labels))
    photos = sorted(per_photo[args.baseline])
    unknown = [p for p in photos if p not in labelers]
    if unknown:
        raise SystemExit(f"no single-labeled rows for: {', '.join(unknown)}")

    report = {"split": args.split, "source": source.name, "baseline": args.baseline, "groups": {}}
    for group in ("B", "A"):
        members = [p for p in photos if labelers[p] == group]
        if members:
            report["groups"][f"labeled by {group}"] = summarize(per_photo, members, args.baseline)
    (metrics_dir / f"{stem}_by_labeler.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    table = markdown(report, args.baseline)
    (metrics_dir / f"{stem}_by_labeler.md").write_text(table + "\n", encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
