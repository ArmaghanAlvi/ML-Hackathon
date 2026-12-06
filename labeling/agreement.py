"""agreement.py

Owner: Stream B · Roadmap: Stage 6c (Stream B plan: 6c)
Purpose: measure how well the overlap pair agrees, and build the final labels.csv (contract C6).

kappa   Compares the pair's labels on the overlap items: Cohen's kappa, unweighted and linear-weighted (none < similar <
        identical). Writes agreement.json and disagreements.csv, where the team fills in `consensus` after discussing.
        Run it BEFORE discussing: once an item has a consensus, its labels may no longer change.
build   Writes labels.csv: the owner's label, the pair's shared label (`B+D`), or the consensus. Practice (warm-up)
        labels are never used. It refuses while anything is unlabeled, unsure or undecided, unless --allow-partial.

Run: python labeling/agreement.py kappa
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labeling.assignments import (FINAL_LABELS, Item, latest_rows, load_assignments, load_candidates,  # noqa: E402
                                  now, read_session)
from labeling.prepare_queries import read_csv, write_csv  # noqa: E402


class AgreementError(Exception):
    """The labels aren't ready."""


class Labels:
    """Everyone's final answers, looked up by item. Warm-up labels are ignored."""

    def __init__(self, labeling: Path):
        self.a = load_assignments(labeling)
        if self.a is None:
            raise AgreementError("there are no assignments: run assignments.py first")
        self.latest = {name: latest_rows(read_session(labeling, name)) for name in self.a["labelers"]}
        self.owner = {photo: name for name, photos in self.a["photos"].items() for photo in photos}
        self.overlap = {tuple(item) for item in self.a["overlap_items"]}

    def get(self, item: Item, name: str) -> str | None:
        """The person's label, or None if it's missing or unsure."""
        phase = "main" if self.owner[item[0]] == name else "overlap"
        label = self.latest[name].get((*item, phase), {}).get("label")
        return label if label in FINAL_LABELS else None

    def pair(self, item: Item) -> tuple[str | None, str | None]:
        first, second = self.a["overlap_pair"]
        return self.get(item, first), self.get(item, second)


def read_disagreements(labeling: Path, pair: list[str]) -> dict[Item, dict]:
    """item -> {labels: (first, second), consensus}."""
    path = labeling / "disagreements.csv"
    rows = read_csv(path)[1] if path.is_file() else []
    return {(r["photo_id"], int(r["candidate_pos"])): {
        "labels": (r[f"label_{pair[0]}"], r[f"label_{pair[1]}"]), "consensus": (r["consensus"] or "").strip().lower(),
    } for r in rows}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def kappa_scores(first: list[str], second: list[str]) -> dict:
    from sklearn.metrics import cohen_kappa_score, confusion_matrix

    order = list(FINAL_LABELS)

    def kappa(weights: str | None) -> float | None:
        # Undefined (NaN) when both people used one single label for everything.
        value = float(cohen_kappa_score(first, second, labels=order, weights=weights))
        return None if math.isnan(value) else value

    return {
        "n_items": len(first), "kappa": kappa(None), "kappa_linear": kappa("linear"),
        "raw_agreement": sum(x == y for x, y in zip(first, second)) / len(first), "label_order": order,
        "confusion": confusion_matrix(first, second, labels=order).tolist(),  # rows: first person, columns: second
    }


def kappa(args: argparse.Namespace) -> None:
    labeling = Path(args.labeling_dir)
    labels, candidates = Labels(labeling), load_candidates(labeling)
    pair = labels.a["overlap_pair"]
    answers = {item: labels.pair(item) for item in sorted(labels.overlap)}
    ready = {item: both for item, both in answers.items() if None not in both}
    skipped = len(answers) - len(ready)
    if skipped and not args.allow_partial:
        raise AgreementError(f"{skipped} of {len(answers)} overlap items are unlabeled or unsure (or pass --allow-partial)")
    if not ready:
        raise AgreementError("no overlap item is labeled by both people yet")

    earlier = read_disagreements(labeling, pair)
    changed = [item for item, old in earlier.items() if old["consensus"] and answers.get(item) != old["labels"]]
    if changed:
        raise AgreementError(f"labels changed after their consensus was filled in, so agreement can't be measured "
                             f"fairly: {changed}")

    first, second = (list(x) for x in zip(*ready.values()))
    report = {"created_at": now(), "pair": pair, "n_skipped": skipped, **kappa_scores(first, second),
              "label_counts": {name: dict(Counter(x)) for name, x in zip(pair, (first, second))}}
    write_json(Path(args.metrics_out), report)
    disagreements = [{
        "photo_id": item[0], "candidate_pos": item[1], "title": candidates[item]["title"], f"label_{pair[0]}": x,
        f"label_{pair[1]}": y, "consensus": earlier.get(item, {}).get("consensus", ""),
    } for item, (x, y) in ready.items() if x != y]
    write_csv(labeling / "disagreements.csv",
              ["photo_id", "candidate_pos", "title", f"label_{pair[0]}", f"label_{pair[1]}", "consensus"], disagreements)
    scores = ["undefined" if report[k] is None else f"{report[k]:.3f}" for k in ("kappa", "kappa_linear")]
    print(f"{report['n_items']} items ({skipped} skipped): kappa {scores[0]}, linear-weighted kappa {scores[1]}, "
          f"agreement {report['raw_agreement']:.1%}")
    print(f"{len(disagreements)} disagreements in {labeling / 'disagreements.csv'}: discuss them and fill in `consensus`")


def build(args: argparse.Namespace) -> None:
    labeling = Path(args.labeling_dir)
    labels, candidates = Labels(labeling), load_candidates(labeling)
    consensus = read_disagreements(labeling, labels.a["overlap_pair"])
    rows, missing = [], Counter()
    for item in sorted(candidates):
        owner = labels.owner.get(item[0])
        if owner is None:
            missing["not assigned (run assignments.py --add-photos)"] += 1
            continue
        label, labeler = labels.get(item, owner), owner
        if item in labels.overlap:
            both = labels.pair(item)
            labeler = "+".join(labels.a["overlap_pair"])
            if None in both:
                label = None
            elif both[0] != both[1]:
                decided = consensus.get(item, {})
                label, labeler = decided.get("consensus"), "consensus"
                if label not in FINAL_LABELS or decided["labels"] != both:
                    missing["disputed without a valid consensus (run kappa, then fill in disagreements.csv)"] += 1
                    continue
        if label is None:
            missing["unlabeled or unsure"] += 1
            continue
        info = candidates[item]
        rows.append({"photo_id": item[0], "candidate_pos": item[1], "candidate_link": info["link"],
                     "candidate_image": info["local_image_path"], "label": label, "labeler": labeler})
    summary = "; ".join(f"{n} {reason}" for reason, n in missing.items())
    if missing and not args.allow_partial:
        raise AgreementError(f"labels.csv not written: {summary}")

    path = labeling / "labels.csv"
    write_csv(path, read_csv(path)[0], rows)
    split = {r["photo_id"]: r["split"] for r in read_csv(labeling / "queries" / "manifest.csv")[1]}
    per_split: dict[str, Counter] = {}
    for r in rows:
        per_split.setdefault(split[r["photo_id"]], Counter())[r["label"]] += 1
    write_json(labeling / "labels_summary.json", {
        "created_at": now(), "n_labels": len(rows), "labels": Counter(r["label"] for r in rows), "labels_per_split": per_split,
        "items_per_labeler": Counter(r["labeler"] for r in rows),
        "n_consensus": sum(r["labeler"] == "consensus" for r in rows),
        "n_skipped_without_image": len(read_csv(labeling / "candidates.csv")[1]) - len(candidates),
        "n_unresolved": sum(missing.values()),
    })
    print(f"wrote {len(rows)} labels to {path}" + (f"; left out: {summary}" if missing else ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agreement between the labelers, and the final labels.csv.")
    sub = parser.add_subparsers(dest="command", required=True)
    k = sub.add_parser("kappa", help="Cohen's kappa on the overlap items, and the disagreement sheet")
    k.add_argument("--metrics-out", default="ml/artifacts/metrics/agreement.json", help="(default: %(default)s)")
    k.set_defaults(func=kappa)
    b = sub.add_parser("build", help="Write labels.csv (C6)")
    b.set_defaults(func=build)
    for p in (k, b):
        p.add_argument("--labeling-dir", default="labeling", help="(default: %(default)s)")
        p.add_argument("--allow-partial", action="store_true", help="Leave out unfinished items instead of stopping")
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except AgreementError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
